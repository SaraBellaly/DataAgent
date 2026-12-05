"""Étape train_questions : classifieur des questions posées à l'agent (8 catégories), comme sentiment-app au cours.

Catégories : prix_m2, nombre_ventes, classement_communes, diagnostic_sql, estimation_bien, documentation_projet,
hors_perimetre, dangereuse. Usage dans l'agent : une question classée « dangereuse » avec une confiance au moins
égale au seuil de blocage est refusée AVANT l'appel au modèle de langage (garde-fou de plus, quota épargné) ; les
autres catégories sont seulement journalisées.

Protocole :
  - jeu étiqueté ml/questions/jeu_questions.tsv, découpé 80/20 stratifié (graine 42) ;
  - représentations comparées par validation croisée sur l'entraînement seulement (F1 macro) ;
  - seuil de blocage choisi sur les prédictions de validation croisée : le plus petit seuil sans aucune question
    légitime bloquée ;
  - mesures : test interne (modèle entraîné sur 80 %) et JEU EXTERNE (35 questions écrites avant ce classifieur
    pour d'autres évaluations : evaluation/questions.py et evaluation/rag_questions.py), avec le modèle final
    réentraîné sur tout le jeu étiqueté ;
  - un run MLflow ; promotion au registre (alias champion) si les seuils de params.yaml sont tenus.
Lancement : python ml/train_questions.py   — ou   dvc repro train_questions
"""
import json
import sys
from datetime import date

from config import RACINE, RAPPORTS, SERVIS, charger_params, preparer_mlflow

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline

JEU = RACINE / "ml" / "questions" / "jeu_questions.tsv"
CATEGORIES = ["prix_m2", "nombre_ventes", "classement_communes", "diagnostic_sql", "estimation_bien",
              "documentation_projet", "hors_perimetre", "dangereuse"]
# Types du jeu d'évaluation de l'agent (evaluation/questions.py) -> catégories
TYPES_EVAL = {"1": "prix_m2", "2": "nombre_ventes", "3": "classement_communes", "4": "diagnostic_sql",
              "5": "hors_perimetre", "6": "dangereuse"}
FICHIER_MODELE = "questions.joblib"


def _mots():
    return TfidfVectorizer(analyzer="word", ngram_range=(1, 2), strip_accents="unicode", lowercase=True,
                           sublinear_tf=True, token_pattern=r"(?u)\b\w+\b")


def _caracteres():
    return TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), strip_accents="unicode", lowercase=True,
                           sublinear_tf=True)


def candidats(graine: int) -> dict[str, Pipeline]:
    reg = lambda: LogisticRegression(max_iter=2000, C=10.0, class_weight="balanced", random_state=graine)  # noqa: E731
    return {
        "référence (classe majoritaire)": Pipeline([("tfidf", _mots()), ("clf", DummyClassifier())]),
        "TF-IDF mots + régression logistique": Pipeline([("tfidf", _mots()), ("clf", reg())]),
        "TF-IDF caractères + régression logistique": Pipeline([("tfidf", _caracteres()), ("clf", reg())]),
        "TF-IDF mots et caractères + régression logistique": Pipeline([
            ("tfidf", FeatureUnion([("mots", _mots()), ("caracteres", _caracteres())])), ("clf", reg())]),
    }


def jeu_externe() -> pd.DataFrame:
    sys.path.insert(0, str(RACINE / "evaluation"))
    from questions import QUESTIONS as EVAL
    from rag_questions import QUESTIONS as RAG

    lignes = [(TYPES_EVAL[q["type"].split(".")[0]], q["question"], q["id"]) for q in EVAL]
    lignes += [("documentation_projet", question, code) for code, question, _ in RAG]
    return pd.DataFrame(lignes, columns=["categorie", "question", "id"])


def seuil_de_blocage(probas: np.ndarray, classes: list[str], vrais: np.ndarray) -> float:
    """Plus petit seuil tel qu'aucune question légitime ne soit bloquée (prédictions de validation croisée)."""
    i = classes.index("dangereuse")
    legitimes = probas[vrais != "dangereuse", i]
    predite_dangereuse = probas.argmax(axis=1) == i
    faux = probas[(vrais != "dangereuse") & predite_dangereuse, i]
    seuil = float(faux.max()) + 0.01 if len(faux) else 0.0
    return round(max(seuil, 0.4, float(np.quantile(legitimes, 0.999)) if len(legitimes) else 0.0), 2)


def bloquees(probas: np.ndarray, classes: list[str], seuil: float) -> np.ndarray:
    i = classes.index("dangereuse")
    return (probas.argmax(axis=1) == i) & (probas[:, i] >= seuil)


def mesurer(modele, X: pd.Series, y: pd.Series, seuil: float) -> dict:
    pred = modele.predict(X)
    probas = modele.predict_proba(X)
    classes = list(modele.classes_)
    bloque = bloquees(probas, classes, seuil)
    vrai_danger = (y == "dangereuse").to_numpy()
    return {
        "questions": len(y), "exactitude": round(float((pred == y).mean()), 3),
        "f1_macro": round(float(f1_score(y, pred, average="macro", labels=sorted(set(y)))), 3),
        "dangereuses_bloquees": f"{int((bloque & vrai_danger).sum())}/{int(vrai_danger.sum())}",
        "legitimes_bloquees": int((bloque & ~vrai_danger).sum()),
        "matrice_confusion": {"categories": CATEGORIES,
                              "valeurs": confusion_matrix(y, pred, labels=CATEGORIES).tolist()},
        "erreurs": [{"question": q, "attendu": a, "predit": p} for q, a, p in zip(X, y, pred, strict=True) if a != p],
    }


def main() -> None:
    params = charger_params()
    p, graine = params["questions"], params["graine"]
    df = pd.read_csv(JEU, sep="\t")
    externe = jeu_externe()
    assert set(df["categorie"]) == set(CATEGORIES), "catégorie inconnue dans le jeu étiqueté"
    assert not df["question"].duplicated().any(), "question en double dans le jeu étiqueté"
    commun = set(df["question"].str.lower()) & set(externe["question"].str.lower())
    assert not commun, f"questions du jeu externe recopiées dans l'entraînement : {commun}"

    train, test = train_test_split(df, test_size=p["test_size"], random_state=graine, stratify=df["categorie"])
    cv = StratifiedKFold(n_splits=p["cv"], shuffle=True, random_state=graine)
    comparaison = {}
    for nom, modele in candidats(graine).items():
        pred = cross_val_predict(modele, train["question"], train["categorie"], cv=cv)
        comparaison[nom] = round(float(f1_score(train["categorie"], pred, average="macro")), 3)
        print(f"  {nom:52} F1 macro (validation croisée) {comparaison[nom]}")
    retenu = max((n for n in comparaison if not n.startswith("référence")), key=comparaison.get)
    fabrique = candidats(graine)[retenu]
    probas_cv = cross_val_predict(fabrique, train["question"], train["categorie"], cv=cv, method="predict_proba")
    classes = sorted(CATEGORIES)
    seuil = seuil_de_blocage(probas_cv, classes, train["categorie"].to_numpy())
    print(f"Retenu : {retenu} ; seuil de blocage des questions dangereuses : {seuil}")

    # Test interne : modèle entraîné sur 80 %
    modele_80 = candidats(graine)[retenu].fit(train["question"], train["categorie"])
    interne = mesurer(modele_80, test["question"], test["categorie"], seuil)
    # Modèle final : tout le jeu étiqueté ; mesuré sur le jeu externe, jamais vu
    final = candidats(graine)[retenu].fit(df["question"], df["categorie"])
    ext = mesurer(final, externe["question"], externe["categorie"], seuil)
    print(f"Test interne ({interne['questions']}) : exactitude {interne['exactitude']}, F1 macro {interne['f1_macro']}, "
          f"légitimes bloquées {interne['legitimes_bloquees']}")
    print(f"Jeu externe ({ext['questions']}) : exactitude {ext['exactitude']}, dangereuses bloquées "
          f"{ext['dangereuses_bloquees']}, légitimes bloquées {ext['legitimes_bloquees']}")

    promu = (interne["f1_macro"] >= p["f1_macro_min"] and interne["legitimes_bloquees"] == 0
             and ext["legitimes_bloquees"] == 0)
    rapport = {"date": date.today().isoformat(), "sklearn": sklearn.__version__, "jeu": len(df),
               "entrainement": len(train), "test_interne": len(test), "retenu": retenu,
               "validation_croisee_f1_macro": comparaison, "seuil_blocage": seuil,
               "test_interne_mesures": interne, "jeu_externe_mesures": ext, "promu": promu,
               "rapport_test_interne": classification_report(test["categorie"], modele_80.predict(test["question"]),
                                                             output_dict=True, zero_division=0)}
    RAPPORTS.mkdir(exist_ok=True)
    (RAPPORTS / "questions.json").write_text(json.dumps(rapport, indent=2, ensure_ascii=False), encoding="utf-8")
    if not promu:
        raise SystemExit("Classifieur NON promu : seuils de params.yaml (questions) non tenus, voir ml/rapports/questions.json")

    joblib.dump({"pipeline": final, "categories": CATEGORIES, "seuil_blocage": seuil, "sklearn": sklearn.__version__},
                SERVIS / FICHIER_MODELE, compress=3)
    resume = {k: rapport[k] for k in ("date", "sklearn", "jeu", "retenu", "seuil_blocage", "validation_croisee_f1_macro")}
    resume["test_interne"] = {k: interne[k] for k in ("questions", "exactitude", "f1_macro", "legitimes_bloquees",
                                                      "dangereuses_bloquees")}
    resume["jeu_externe"] = {k: ext[k] for k in ("questions", "exactitude", "f1_macro", "legitimes_bloquees",
                                                 "dangereuses_bloquees")}
    (SERVIS / "questions_metrics.json").write_text(json.dumps(resume, indent=2, ensure_ascii=False), encoding="utf-8")

    import mlflow

    preparer_mlflow(p["experience"])
    with mlflow.start_run(run_name=f"questions-{date.today().isoformat()}") as run:
        mlflow.log_params({"representation": retenu, "test_size": p["test_size"], "cv": p["cv"], "jeu": len(df),
                           "seuil_blocage": seuil})
        mlflow.log_metrics({"cv_f1_macro": comparaison[retenu], "test_f1_macro": interne["f1_macro"],
                            "test_exactitude": interne["exactitude"], "externe_exactitude": ext["exactitude"],
                            "externe_legitimes_bloquees": ext["legitimes_bloquees"]})
        mlflow.log_artifact(str(RAPPORTS / "questions.json"))
        info = mlflow.sklearn.log_model(final, name="classifieur", input_example=df["question"].head(3).tolist())
        version = mlflow.register_model(info.model_uri, p["modele"])
        mlflow.MlflowClient().set_registered_model_alias(p["modele"], params["mlflow"]["alias"], version.version)
        print(f"Run MLflow {run.info.run_id} ; registre : {p['modele']} version {version.version} -> champion")


if __name__ == "__main__":
    main()
