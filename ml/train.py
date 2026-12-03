"""Étape train : entraîne deux modèles sur les ventes DVF 2025 et les évalue sur des ventes jamais vues.

  A. Régression      : estimer le prix de vente d'un bien (€).
  B. Classification  : ranger un bien dans un niveau de prix au m² (abordable / moyen / cher).

Pour chacun, un modèle simple de référence est comparé à un modèle plus puissant, réglé sur un jeu de
validation prélevé dans l'entraînement. Une variable spatiale (prix des ventes voisines, sans fuite de la
cible) est ajoutée ; les résultats sont donnés avec les coordonnées exactes du bien ET avec le bien placé au
centre de sa commune, qui est le cas d'usage de l'agent.
Le découpage train/test se fait AVANT tout calcul appris (seuils des niveaux compris).

Chaque exécution est un run MLflow (paramètres, métriques, fichiers, modèles) ; les modèles produits sont des
CANDIDATS (ml/models/candidat/) : seule l'étape promote les met en service.

Lancement : python ml/train.py   — ou   dvc repro train
Entrée : data/ml/ventes.parquet (étape prepare) ; paramètres : params.yaml (sections graine, train, mlflow)
"""
import json
import time
from collections.abc import Callable
from datetime import date
from typing import Any

from config import (
    CANDIDAT,
    DONNEES,
    FICHIER_CLASSIFICATION,
    FICHIER_METRIQUES,
    FICHIER_REGRESSION,
    FICHIER_RUN,
    charger_params,
    preparer_mlflow,
)

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer, TransformedTargetRegressor
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    median_absolute_error,
    r2_score,
    root_mean_squared_error,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler

from app.agent.voisins import COLONNES as VOISINS
from app.agent.voisins import PrixParM2, VoisinsPrix

CATEGORIES = ["type_local", "dep"]
NUMERIQUES = ["surface", "pieces", "terrain", "lat", "lon", "mois", "lots", *VOISINS]
COLS = CATEGORIES + NUMERIQUES
NIVEAUX = ["abordable", "moyen", "cher"]
REFERENCE_REG = "reference (prix médian)"
REFERENCE_CLA = "référence (classe majoritaire)"
RETENU = "HistGradientBoosting (réglé)"


def _arbres(modele):
    """Modèles à base d'arbres : catégories codées en entiers, reconnues comme telles."""
    enc = OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1)
    pre = ColumnTransformer([("cat", enc, CATEGORIES)], remainder="passthrough", verbose_feature_names_out=False)
    return Pipeline([("pre", pre), ("modele", modele)])


def _lineaire(modele):
    pre = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORIES),
                             ("num", StandardScaler(), NUMERIQUES)])
    return Pipeline([("pre", pre), ("modele", modele)])


def _dummy(modele):
    pre = ColumnTransformer([("num", "passthrough", ["surface"])])
    return Pipeline([("pre", pre), ("modele", modele)])


def _regression(modele):
    return TransformedTargetRegressor(regressor=modele, func=np.log, inverse_func=np.exp)


def _metriques_reg(y, pred) -> dict[str, Any]:
    return {"MAE_eur": round(mean_absolute_error(y, pred)), "RMSE_eur": round(root_mean_squared_error(y, pred)),
            "erreur_mediane_eur": round(median_absolute_error(y, pred)),
            "erreur_mediane_pct": round(float(np.median(np.abs(pred - y) / y)) * 100, 1),
            "R2": round(r2_score(y, pred), 3)}


def _metriques_cla(y, pred) -> dict[str, Any]:
    return {"exactitude": round(accuracy_score(y, pred), 3), "F1_macro": round(f1_score(y, pred, average="macro"), 3),
            "matrice_confusion": confusion_matrix(y, pred, labels=NIVEAUX).tolist()}


class Entrainement:
    """Les deux entraînements, avec les paramètres de params.yaml (graine, grille, tailles des découpages)."""

    def __init__(self, params: dict[str, Any], log: Callable[[str], None] = print):
        self.graine = params["graine"]
        self.p = params["train"]
        self.log = log

    def _hgb(self, classe, reglage):
        return _arbres(classe(categorical_features=[0, 1], max_iter=self.p["max_iter"], early_stopping=True,
                              validation_fraction=0.1, n_iter_no_change=25, random_state=self.graine, **reglage))

    def regression(self, sets):
        """sets : 'fit', 'valid' (dans l'entraînement), 'train', 'test' (coordonnées exactes), 'test_commune'."""
        y = lambda nom: sets[nom]["valeur"]  # noqa: E731
        resultats = {}
        self.log("  - modèles de comparaison (entraînés sur tout l'entraînement)")
        for nom, m in {REFERENCE_REG: _regression(_dummy(DummyRegressor(strategy="median"))),
                       "Ridge (linéaire)": _regression(_lineaire(Ridge(alpha=1.0)))}.items():
            m.fit(sets["train"][COLS], y("train"))
            resultats[nom] = _metriques_reg(y("test"), m.predict(sets["test"][COLS]))
            self.log(f"    {nom:30} erreur médiane {resultats[nom]['erreur_mediane_pct']:>5} %  R² {resultats[nom]['R2']}")
        self.log("  - réglage de HistGradientBoosting sur la validation")
        meilleur_p, meilleur_mae = None, None
        for reglage in self.p["grille"]:
            t0 = time.time()
            m = _regression(self._hgb(HistGradientBoostingRegressor, reglage)).fit(sets["fit"][COLS], y("fit"))
            mae = mean_absolute_error(y("valid"), m.predict(sets["valid"][COLS]))
            self.log(f"    {reglage}  MAE validation {mae:,.0f} €  ({time.time() - t0:.0f} s)".replace(",", " "))
            if meilleur_mae is None or mae < meilleur_mae:
                meilleur_p, meilleur_mae = reglage, mae
        # Variante : prédire le prix au m² puis multiplier par la surface
        m2 = PrixParM2(self._hgb(HistGradientBoostingRegressor, meilleur_p)).fit(sets["fit"][COLS], y("fit"))
        mae_m2 = mean_absolute_error(y("valid"), m2.predict(sets["valid"][COLS]))
        self.log(f"    variante « prix au m² × surface » : MAE validation {mae_m2:,.0f} € "
                 f"(contre {meilleur_mae:,.0f} €)".replace(",", " "))
        fabrique = PrixParM2 if mae_m2 < meilleur_mae else _regression
        final = fabrique(self._hgb(HistGradientBoostingRegressor, meilleur_p)).fit(sets["train"][COLS], y("train"))
        resultats[RETENU] = _metriques_reg(y("test"), final.predict(sets["test"][COLS]))
        resultats[RETENU]["reglage"] = meilleur_p
        resultats[RETENU]["variante_prix_m2"] = fabrique is PrixParM2
        resultats[RETENU]["centre_commune"] = _metriques_reg(y("test_commune"),
                                                             final.predict(sets["test_commune"][COLS]))
        r = resultats[RETENU]
        self.log(f"    {RETENU:30} erreur médiane {r['erreur_mediane_pct']:>5} %  R² {r['R2']}  | centre de commune : "
                 f"{r['centre_commune']['erreur_mediane_pct']} %, R² {r['centre_commune']['R2']}")
        return resultats, final

    def classification(self, sets, niveau):
        y = lambda nom: niveau(sets[nom]["prix_m2"])  # noqa: E731
        resultats = {}
        self.log("  - modèles de comparaison")
        for nom, m in {REFERENCE_CLA: _dummy(DummyClassifier(strategy="most_frequent")),
                       "Régression logistique": _lineaire(LogisticRegression(max_iter=1000,
                                                                             random_state=self.graine))}.items():
            m.fit(sets["train"][COLS], y("train"))
            resultats[nom] = _metriques_cla(y("test"), m.predict(sets["test"][COLS]))
            self.log(f"    {nom:32} exactitude {resultats[nom]['exactitude']}  F1 macro {resultats[nom]['F1_macro']}")
        self.log("  - réglage de HistGradientBoosting sur la validation")
        meilleur_p, meilleur_f1 = None, None
        for reglage in self.p["grille"]:
            t0 = time.time()
            m = self._hgb(HistGradientBoostingClassifier, reglage).fit(sets["fit"][COLS], y("fit"))
            f1 = f1_score(y("valid"), m.predict(sets["valid"][COLS]), average="macro")
            self.log(f"    {reglage}  F1 macro validation {f1:.3f}  ({time.time() - t0:.0f} s)")
            if meilleur_f1 is None or f1 > meilleur_f1:
                meilleur_p, meilleur_f1 = reglage, f1
        final = self._hgb(HistGradientBoostingClassifier, meilleur_p).fit(sets["train"][COLS], y("train"))
        resultats[RETENU] = _metriques_cla(y("test"), final.predict(sets["test"][COLS]))
        resultats[RETENU]["reglage"] = meilleur_p
        resultats[RETENU]["centre_commune"] = _metriques_cla(y("test_commune"), final.predict(sets["test_commune"][COLS]))
        r = resultats[RETENU]
        self.log(f"    {RETENU:32} exactitude {r['exactitude']}  F1 macro {r['F1_macro']}  | centre de commune : "
                 f"{r['centre_commune']['exactitude']}, F1 {r['centre_commune']['F1_macro']}")
        return resultats, final

    def executer(self, df: pd.DataFrame) -> tuple[dict, dict, dict]:
        """Renvoie (paquet régression, paquet classification, métriques) prêts à être sauvegardés."""
        self.log(f"{len(df):,} ventes ({(df.type_local == 'Appartement').sum():,} appartements, "
                 f"{(df.type_local == 'Maison').sum():,} maisons)".replace(",", " "))
        # Découpage AVANT toute transformation apprise, stratifié par type de bien
        train, test = train_test_split(df, test_size=self.p["test_size"], random_state=self.graine,
                                       stratify=df["type_local"])
        self.log(f"entraînement : {len(train):,}  |  test : {len(test):,}".replace(",", " "))
        # Seuils des niveaux : terciles du prix au m² de l'entraînement seulement
        q1, q2 = train["prix_m2"].quantile([1 / 3, 2 / 3])
        niveau = lambda p: pd.cut(p, [-np.inf, q1, q2, np.inf], labels=NIVEAUX).astype(str)  # noqa: E731

        # Variable spatiale : les voisins viennent de l'entraînement ; chaque vente d'entraînement s'en exclut
        voisins = VoisinsPrix().fit(train)
        avec = lambda d, entr: pd.concat([d, voisins.transform(d, entrainement=entr)], axis=1)  # noqa: E731
        train_f, test_f = avec(train, True), avec(test, False)
        # Cas d'usage de l'agent : le bien est placé au centre de sa commune (médiane des ventes d'entraînement)
        centres = train.groupby("commune")[["lat", "lon"]].median()
        test_c = test.copy()
        connu = test_c["commune"].isin(centres.index)
        test_c.loc[connu, ["lat", "lon"]] = centres.loc[test_c.loc[connu, "commune"]].to_numpy()
        test_c = avec(test_c, False)
        # Validation : prélevée dans l'entraînement, pour choisir les réglages sans toucher au test
        idx_fit, idx_valid = train_test_split(train_f.index, test_size=self.p["validation_size"],
                                              random_state=self.graine)
        sets = {"train": train_f, "test": test_f, "test_commune": test_c,
                "fit": train_f.loc[idx_fit], "valid": train_f.loc[idx_valid]}

        self.log("\nA. Régression : prix de vente (€)")
        res_a, model_a = self.regression(sets)
        self.log("\nB. Classification : niveau de prix au m²")
        res_b, model_b = self.classification(sets, niveau)

        seuils = {"seuil_abordable_moyen": round(q1), "seuil_moyen_cher": round(q2)}
        meta = {"sklearn": sklearn.__version__, "variables": COLS, "voisins": voisins}
        paquet_a = {"pipeline": model_a, **meta}
        paquet_b = {"pipeline": model_b, "niveaux": NIVEAUX, "seuils_eur_m2": seuils, **meta}
        metrics = {
            "date": date.today().isoformat(), "graine": self.graine, "sklearn": sklearn.__version__,
            "donnees": {"ventes": len(df), "entrainement": len(train), "test": len(test),
                        "source": "DVF 2025, ventes d'un seul local (appartement ou maison)"},
            "regression": {"retenu": RETENU, "resultats": res_a},
            "classification": {"retenu": RETENU, "seuils_eur_m2": seuils, "resultats": res_b},
        }
        return paquet_a, paquet_b, metrics


def metriques_cles(metrics: dict) -> dict[str, float]:
    """Métriques plates du modèle retenu (journalisées dans MLflow, comparées à la promotion)."""
    reg = metrics["regression"]["resultats"][metrics["regression"]["retenu"]]
    cla = metrics["classification"]["resultats"][metrics["classification"]["retenu"]]
    return {
        "reg_MAE_eur": reg["MAE_eur"], "reg_R2": reg["R2"], "reg_erreur_mediane_pct": reg["erreur_mediane_pct"],
        "reg_commune_R2": reg["centre_commune"]["R2"],
        "reg_commune_erreur_mediane_pct": reg["centre_commune"]["erreur_mediane_pct"],
        "cla_exactitude": cla["exactitude"], "cla_f1_macro": cla["F1_macro"],
        "cla_commune_exactitude": cla["centre_commune"]["exactitude"],
        "cla_commune_f1_macro": cla["centre_commune"]["F1_macro"],
    }


def sauvegarder(dossier, paquet_a: dict, paquet_b: dict, metrics: dict) -> None:
    dossier.mkdir(parents=True, exist_ok=True)
    joblib.dump(paquet_a, dossier / FICHIER_REGRESSION, compress=3)
    joblib.dump(paquet_b, dossier / FICHIER_CLASSIFICATION, compress=3)
    (dossier / FICHIER_METRIQUES).write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")


def journaliser(params: dict, metrics: dict, dossier, exemple: pd.DataFrame) -> dict[str, str]:
    """Run MLflow : paramètres, métriques, fichiers, et les deux modèles au format MLflow (pyfunc)."""
    import mlflow
    from modele_mlflow import journaliser_modele

    preparer_mlflow(params["mlflow"]["experience"])
    with mlflow.start_run(run_name=f"hgb-{date.today().isoformat()}") as run:
        mlflow.log_params({"graine": params["graine"], "test_size": params["train"]["test_size"],
                           "validation_size": params["train"]["validation_size"],
                           "max_iter": params["train"]["max_iter"], "grille_taille": len(params["train"]["grille"]),
                           "ventes": metrics["donnees"]["ventes"], "sklearn": metrics["sklearn"]})
        for cible in ("regression", "classification"):
            reglage = metrics[cible]["resultats"][metrics[cible]["retenu"]]["reglage"]
            mlflow.log_params({f"{cible[:3]}_{k}": v for k, v in reglage.items()})
        mlflow.log_metrics(metriques_cles(metrics))
        mlflow.log_artifact(str(dossier / FICHIER_METRIQUES))
        mlflow.set_tags({"etape": "train", "statut_promotion": "candidat"})
        uri_a = journaliser_modele("prix", dossier / FICHIER_REGRESSION, exemple)
        uri_b = journaliser_modele("niveau", dossier / FICHIER_CLASSIFICATION, exemple)
        return {"run_id": run.info.run_id, "uri_regression": uri_a, "uri_classification": uri_b}


def main() -> None:
    params = charger_params()
    df = pd.read_parquet(DONNEES)
    paquet_a, paquet_b, metrics = Entrainement(params).executer(df)
    sauvegarder(CANDIDAT, paquet_a, paquet_b, metrics)
    exemple = df.drop(columns=["valeur", "prix_m2", "commune"]).head(3)
    run = journaliser(params, metrics, CANDIDAT, exemple)
    (CANDIDAT / FICHIER_RUN).write_text(json.dumps(run, indent=2), encoding="utf-8")
    print(f"\nCandidat écrit dans {CANDIDAT} ; run MLflow {run['run_id']}")


if __name__ == "__main__":
    main()
