"""Entraîne deux modèles sur les ventes DVF 2025 et les évalue sur des ventes jamais vues.

  A. Régression      : estimer le prix de vente d'un bien (€).
  B. Classification  : ranger un bien dans un niveau de prix au m² (abordable / moyen / cher).

Pour chacun, un modèle simple de référence est comparé à un modèle plus puissant, réglé sur un jeu de
validation prélevé dans l'entraînement. Une variable spatiale (prix des ventes voisines, sans fuite de la
cible) est ajoutée ; les résultats sont donnés avec les coordonnées exactes du bien ET avec le bien placé au
centre de sa commune, qui est le cas d'usage de l'agent.
Le découpage train/test se fait AVANT tout calcul appris (seuils des niveaux compris).

Lancement (depuis la racine du dépôt, base démarrée) :
    backend\\.venv\\Scripts\\python ml\\train.py
Sorties : ml/models/prix_regression.joblib, ml/models/niveau_classification.joblib, ml/models/metrics.json
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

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

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.agent.voisins import COLONNES as VOISINS
from app.agent.voisins import PrixParM2, VoisinsPrix
from data import charger

GRAINE = 42
DOSSIER = Path(__file__).resolve().parent / "models"
CATEGORIES = ["type_local", "dep"]
NUMERIQUES = ["surface", "pieces", "terrain", "lat", "lon", "mois", "lots", *VOISINS]
NIVEAUX = ["abordable", "moyen", "cher"]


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


GRILLE = [  # réglages essayés sur la validation
    dict(learning_rate=0.05, max_leaf_nodes=31, min_samples_leaf=20, l2_regularization=0.0),
    dict(learning_rate=0.05, max_leaf_nodes=63, min_samples_leaf=40, l2_regularization=0.0),
    dict(learning_rate=0.05, max_leaf_nodes=127, min_samples_leaf=50, l2_regularization=1.0),
    dict(learning_rate=0.03, max_leaf_nodes=255, min_samples_leaf=80, l2_regularization=3.0),
]


def _hgb(classe, params):
    return _arbres(classe(categorical_features=[0, 1], max_iter=800, early_stopping=True,
                          validation_fraction=0.1, n_iter_no_change=25, random_state=GRAINE, **params))


def _regression(modele):
    return TransformedTargetRegressor(regressor=modele, func=np.log, inverse_func=np.exp)


def _regression_m2(modele):
    return PrixParM2(modele)


COLS = CATEGORIES + NUMERIQUES


def _metriques_reg(y, pred):
    return {"MAE_eur": round(mean_absolute_error(y, pred)), "RMSE_eur": round(root_mean_squared_error(y, pred)),
            "erreur_mediane_eur": round(median_absolute_error(y, pred)),
            "erreur_mediane_pct": round(float(np.median(np.abs(pred - y) / y)) * 100, 1),
            "R2": round(r2_score(y, pred), 3)}


def _metriques_cla(y, pred):
    return {"exactitude": round(accuracy_score(y, pred), 3), "F1_macro": round(f1_score(y, pred, average="macro"), 3),
            "matrice_confusion": confusion_matrix(y, pred, labels=NIVEAUX).tolist()}


def regression(sets):
    """sets : dict avec 'fit', 'valid' (dans l'entraînement), 'train', 'test' (coordonnées exactes), 'test_commune'."""
    y = lambda nom: sets[nom]["valeur"]  # noqa: E731
    resultats = {}
    print("  - modèles de comparaison (entraînés sur tout l'entraînement)")
    for nom, m in {"reference (prix médian)": _regression(_dummy(DummyRegressor(strategy="median"))),
                   "Ridge (linéaire)": _regression(_lineaire(Ridge(alpha=1.0)))}.items():
        m.fit(sets["train"][COLS], y("train"))
        resultats[nom] = _metriques_reg(y("test"), m.predict(sets["test"][COLS]))
        print(f"    {nom:30} erreur médiane {resultats[nom]['erreur_mediane_pct']:>5} %  R² {resultats[nom]['R2']}")
    print("  - réglage de HistGradientBoosting sur la validation")
    meilleur_p, meilleur_mae = None, None
    for params in GRILLE:
        t0 = time.time()
        m = _regression(_hgb(HistGradientBoostingRegressor, params)).fit(sets["fit"][COLS], y("fit"))
        mae = mean_absolute_error(y("valid"), m.predict(sets["valid"][COLS]))
        print(f"    {params}  MAE validation {mae:,.0f} €  ({time.time() - t0:.0f} s)".replace(",", " "))
        if meilleur_mae is None or mae < meilleur_mae:
            meilleur_p, meilleur_mae = params, mae
    # Variante : prédire le prix au m² puis multiplier par la surface
    m2 = _regression_m2(_hgb(HistGradientBoostingRegressor, meilleur_p)).fit(sets["fit"][COLS], y("fit"))
    mae_m2 = mean_absolute_error(y("valid"), m2.predict(sets["valid"][COLS]))
    print(f"    variante « prix au m² × surface » : MAE validation {mae_m2:,.0f} € (contre {meilleur_mae:,.0f} €)".replace(",", " "))
    fabrique = _regression_m2 if mae_m2 < meilleur_mae else _regression
    final = fabrique(_hgb(HistGradientBoostingRegressor, meilleur_p)).fit(sets["train"][COLS], y("train"))
    nom = "HistGradientBoosting (réglé)"
    resultats[nom] = _metriques_reg(y("test"), final.predict(sets["test"][COLS]))
    resultats[nom]["reglage"] = meilleur_p
    resultats[nom]["centre_commune"] = _metriques_reg(y("test_commune"), final.predict(sets["test_commune"][COLS]))
    print(f"    {nom:30} erreur médiane {resultats[nom]['erreur_mediane_pct']:>5} %  R² {resultats[nom]['R2']}"
          f"  | centre de commune : {resultats[nom]['centre_commune']['erreur_mediane_pct']} %, "
          f"R² {resultats[nom]['centre_commune']['R2']}")
    return resultats, nom, final


def classification(sets, niveau):
    y = lambda nom: niveau(sets[nom]["prix_m2"])  # noqa: E731
    resultats = {}
    print("  - modèles de comparaison")
    for nom, m in {"référence (classe majoritaire)": _dummy(DummyClassifier(strategy="most_frequent")),
                   "Régression logistique": _lineaire(LogisticRegression(max_iter=1000, random_state=GRAINE))}.items():
        m.fit(sets["train"][COLS], y("train"))
        resultats[nom] = _metriques_cla(y("test"), m.predict(sets["test"][COLS]))
        print(f"    {nom:32} exactitude {resultats[nom]['exactitude']}  F1 macro {resultats[nom]['F1_macro']}")
    print("  - réglage de HistGradientBoosting sur la validation")
    meilleur_p, meilleur_f1 = None, None
    for params in GRILLE:
        t0 = time.time()
        m = _hgb(HistGradientBoostingClassifier, params).fit(sets["fit"][COLS], y("fit"))
        f1 = f1_score(y("valid"), m.predict(sets["valid"][COLS]), average="macro")
        print(f"    {params}  F1 macro validation {f1:.3f}  ({time.time() - t0:.0f} s)")
        if meilleur_f1 is None or f1 > meilleur_f1:
            meilleur_p, meilleur_f1 = params, f1
    final = _hgb(HistGradientBoostingClassifier, meilleur_p).fit(sets["train"][COLS], y("train"))
    nom = "HistGradientBoosting (réglé)"
    resultats[nom] = _metriques_cla(y("test"), final.predict(sets["test"][COLS]))
    resultats[nom]["reglage"] = meilleur_p
    resultats[nom]["centre_commune"] = _metriques_cla(y("test_commune"), final.predict(sets["test_commune"][COLS]))
    print(f"    {nom:32} exactitude {resultats[nom]['exactitude']}  F1 macro {resultats[nom]['F1_macro']}"
          f"  | centre de commune : {resultats[nom]['centre_commune']['exactitude']}, "
          f"F1 {resultats[nom]['centre_commune']['F1_macro']}")
    return resultats, nom, final


def _avec_voisins(df, voisins, entrainement):
    return pd.concat([df, voisins.transform(df, entrainement=entrainement)], axis=1)


def main():
    df = charger()
    print(f"{len(df):,} ventes retenues ({(df.type_local == 'Appartement').sum():,} appartements, "
          f"{(df.type_local == 'Maison').sum():,} maisons)".replace(",", " "))
    # Découpage AVANT toute transformation apprise : 80 % entraînement, 20 % test.
    train, test = train_test_split(df, test_size=0.2, random_state=GRAINE, stratify=df["type_local"])
    print(f"entraînement : {len(train):,}  |  test : {len(test):,}".replace(",", " "))
    # Seuils des niveaux : terciles du prix au m² de l'entraînement seulement.
    q1, q2 = train["prix_m2"].quantile([1 / 3, 2 / 3])
    niveau = lambda p: pd.cut(p, [-np.inf, q1, q2, np.inf], labels=NIVEAUX).astype(str)  # noqa: E731

    # Variable spatiale : les voisins viennent de l'entraînement ; chaque vente d'entraînement s'en exclut.
    voisins = VoisinsPrix().fit(train)
    train_f = _avec_voisins(train, voisins, True)
    test_f = _avec_voisins(test, voisins, False)
    # Cas d'usage de l'agent : le bien est placé au centre de sa commune (médiane des ventes d'entraînement)
    centres = train.groupby("commune")[["lat", "lon"]].median()
    test_c = test.copy()
    connu = test_c["commune"].isin(centres.index)
    test_c.loc[connu, ["lat", "lon"]] = centres.loc[test_c.loc[connu, "commune"]].to_numpy()
    test_c = _avec_voisins(test_c, voisins, False)
    # Validation : 15 % de l'entraînement, pour choisir les réglages sans toucher au test
    idx_fit, idx_valid = train_test_split(train_f.index, test_size=0.15, random_state=GRAINE)
    sets = {"train": train_f, "test": test_f, "test_commune": test_c,
            "fit": train_f.loc[idx_fit], "valid": train_f.loc[idx_valid]}

    print("\nA. Régression : prix de vente (€)")
    res_a, best_a, model_a = regression(sets)
    print("\nB. Classification : niveau de prix au m²")
    res_b, best_b, model_b = classification(sets, niveau)

    DOSSIER.mkdir(exist_ok=True)
    seuils = {"seuil_abordable_moyen": round(q1), "seuil_moyen_cher": round(q2)}
    meta = {"sklearn": sklearn.__version__, "variables": COLS, "voisins": voisins}
    joblib.dump({"pipeline": model_a, **meta}, DOSSIER / "prix_regression.joblib", compress=3)
    joblib.dump({"pipeline": model_b, "niveaux": NIVEAUX, "seuils_eur_m2": seuils, **meta},
                DOSSIER / "niveau_classification.joblib", compress=3)
    metrics = {
        "date": date.today().isoformat(), "graine": GRAINE, "sklearn": sklearn.__version__,
        "donnees": {"ventes": len(df), "entrainement": len(train), "test": len(test),
                    "source": "DVF 2025, ventes d'un seul local (appartement ou maison)"},
        "regression": {"retenu": best_a, "resultats": res_a},
        "classification": {"retenu": best_b, "seuils_eur_m2": seuils, "resultats": res_b},
    }
    (DOSSIER / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nModèles retenus : A = {best_a} ; B = {best_b}. Fichiers écrits dans {DOSSIER}")


if __name__ == "__main__":
    main()
