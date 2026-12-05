"""Étape abstention : seuil de confiance sous lequel l'agent ne donne pas de niveau de prix (« indéterminé »).

Comme le seuil d'abstention du cours : ce n'est pas une classe apprise, c'est une règle de service. Relever le
seuil réduit les erreurs gardées mais augmente la part de biens à vérifier à la main ; on mesure donc deux
choses : la couverture (part de biens décidés) et l'exactitude parmi ces décisions.

Pour ne pas régler et mesurer sur les mêmes ventes, les ventes de test (jamais vues à l'entraînement, bien placé
au centre de sa commune comme dans l'agent) sont coupées en deux moitiés :
  - réglage : on retient le plus petit seuil dont l'exactitude atteint params.abstention.exactitude_cible ;
  - mesure : couverture et exactitude annoncées pour ce seuil.
Sortie : ml/models/abstention.json (lu par l'outil estimer_bien) et ml/rapports/abstention.json (courbe).
Lancement : python ml/abstention.py   — ou   dvc repro abstention
"""
import json

from config import DONNEES, FICHIER_CLASSIFICATION, RAPPORTS, SERVIS, charger_params

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split

SEUILS = [round(s, 2) for s in np.arange(0.35, 0.91, 0.05)]
OPPOSES = {("abordable", "cher"), ("cher", "abordable")}


def ventes_de_test(df: pd.DataFrame, params: dict, paquet: dict) -> tuple[pd.DataFrame, pd.Series]:
    """Mêmes ventes de test que train.py (même graine, même découpage), bien au centre de sa commune."""
    train, test = train_test_split(df, test_size=params["train"]["test_size"], random_state=params["graine"],
                                   stratify=df["type_local"])
    q1, q2 = train["prix_m2"].quantile([1 / 3, 2 / 3])
    niveaux = pd.cut(test["prix_m2"], [-np.inf, q1, q2, np.inf], labels=paquet["niveaux"]).astype(str)
    centres = train.groupby("commune")[["lat", "lon"]].median()
    test_c = test.copy()
    connu = test_c["commune"].isin(centres.index)
    test_c.loc[connu, ["lat", "lon"]] = centres.loc[test_c.loc[connu, "commune"]].to_numpy()
    test_c = pd.concat([test_c, paquet["voisins"].transform(test_c)], axis=1)
    return test_c[paquet["variables"]], niveaux


def courbe(probas: np.ndarray, classes: list[str], vrais: np.ndarray) -> list[dict]:
    predits = np.array(classes)[probas.argmax(axis=1)]
    confiance = probas.max(axis=1)
    lignes = []
    for s in SEUILS:
        decide = confiance >= s
        n = int(decide.sum())
        justes = int((predits[decide] == vrais[decide]).sum())
        graves = sum((p, v) in OPPOSES for p, v in zip(predits[decide], vrais[decide], strict=True))
        lignes.append({"seuil": s, "couverture": round(n / len(vrais), 3),
                       "exactitude": round(justes / n, 3) if n else None,
                       "erreurs_opposees_pct": round(100 * graves / n, 2) if n else None})
    return lignes


def main() -> None:
    params = charger_params()
    cible = params["abstention"]["exactitude_cible"]
    paquet = joblib.load(SERVIS / FICHIER_CLASSIFICATION)
    X, y = ventes_de_test(pd.read_parquet(DONNEES), params, paquet)
    modele = paquet["pipeline"]
    probas = modele.predict_proba(X)
    classes = list(modele.classes_)
    sans_seuil = float((np.array(classes)[probas.argmax(axis=1)] == y.to_numpy()).mean())
    print(f"{len(y):,} ventes de test ; exactitude sans abstention : {sans_seuil:.3f}".replace(",", " "))

    reglage, mesure = train_test_split(np.arange(len(y)), test_size=0.5, random_state=params["graine"])
    courbe_reglage = courbe(probas[reglage], classes, y.to_numpy()[reglage])
    courbe_mesure = courbe(probas[mesure], classes, y.to_numpy()[mesure])
    retenu = next((ligne for ligne in courbe_reglage if (ligne["exactitude"] or 0) >= cible), courbe_reglage[-1])
    seuil = retenu["seuil"]
    mesure_retenue = next(ligne for ligne in courbe_mesure if ligne["seuil"] == seuil)
    sans = next(ligne for ligne in courbe_mesure if ligne["seuil"] == SEUILS[0])

    decision = {"seuil_confiance": seuil, "exactitude_cible": cible,
                "mesure": {"ventes": len(mesure), "couverture": mesure_retenue["couverture"],
                           "exactitude": mesure_retenue["exactitude"],
                           "erreurs_opposees_pct": mesure_retenue["erreurs_opposees_pct"]},
                "sans_abstention": {"exactitude": round(sans_seuil, 3)}}
    (SERVIS / "abstention.json").write_text(json.dumps(decision, indent=2, ensure_ascii=False), encoding="utf-8")
    RAPPORTS.mkdir(exist_ok=True)
    (RAPPORTS / "abstention.json").write_text(json.dumps(
        {**decision, "courbe_reglage": courbe_reglage, "courbe_mesure": courbe_mesure}, indent=2, ensure_ascii=False),
        encoding="utf-8")
    print(f"Seuil retenu : {seuil} (exactitude cible {cible} sur la moitié de réglage)")
    print(f"Moitié de mesure : {mesure_retenue['couverture']:.0%} des biens décidés, exactitude "
          f"{mesure_retenue['exactitude']} (contre {sans['exactitude']} sans seuil), erreurs abordable/cher "
          f"{mesure_retenue['erreurs_opposees_pct']} %")


if __name__ == "__main__":
    main()
