"""Entraînement : modèles produits, métriques complètes, meilleurs que les références, reproductibles."""
import joblib
import pytest
from train import REFERENCE_CLA, REFERENCE_REG, RETENU, Entrainement, metriques_cles, sauvegarder


def test_metriques_completes(entraine):
    _, _, metrics = entraine
    cles = metriques_cles(metrics)
    assert set(cles) >= {"reg_R2", "reg_commune_R2", "cla_f1_macro", "cla_commune_f1_macro"}
    assert len(metrics["classification"]["resultats"][RETENU]["matrice_confusion"]) == 3


def test_meilleur_que_les_references(entraine):
    _, _, m = entraine
    reg, cla = m["regression"]["resultats"], m["classification"]["resultats"]
    assert reg[RETENU]["MAE_eur"] < reg[REFERENCE_REG]["MAE_eur"]
    assert cla[RETENU]["F1_macro"] > cla[REFERENCE_CLA]["F1_macro"]


def test_paquets_sauvegardes_et_rechargeables(entraine, ventes, tmp_path):
    paquet_a, paquet_b, metrics = entraine
    sauvegarder(tmp_path, paquet_a, paquet_b, metrics)
    a = joblib.load(tmp_path / "prix_regression.joblib")
    b = joblib.load(tmp_path / "niveau_classification.joblib")
    biens = ventes.head(5).reset_index(drop=True)
    X = biens.join(a["voisins"].transform(biens))[a["variables"]]
    assert (a["pipeline"].predict(X) > 0).all()
    assert set(b["pipeline"].predict(X)) <= {"abordable", "moyen", "cher"}


@pytest.mark.slow
def test_reproductible_avec_la_meme_graine(entraine, ventes, params):
    _, _, une_autre = Entrainement(params, log=lambda _: None).executer(ventes)
    assert metriques_cles(une_autre) == metriques_cles(entraine[2])


def test_courbe_d_abstention():
    """Relever le seuil réduit la couverture et ne dégrade pas l'exactitude (données jouets)."""
    import numpy as np
    from abstention import SEUILS, courbe

    classes = ["abordable", "cher", "moyen"]
    probas = np.array([[0.9, 0.05, 0.05], [0.4, 0.35, 0.25], [0.1, 0.8, 0.1], [0.5, 0.45, 0.05]])
    vrais = np.array(["abordable", "moyen", "cher", "cher"])
    c = courbe(probas, classes, vrais)
    assert [ligne["seuil"] for ligne in c] == SEUILS
    assert c[0]["couverture"] == 1.0 and c[0]["exactitude"] == 0.5
    assert c[0]["erreurs_opposees_pct"] == 25.0                  # « abordable » prédit pour un bien « cher »
    a_07 = next(ligne for ligne in c if ligne["seuil"] == 0.7)
    assert a_07["couverture"] == 0.5 and a_07["exactitude"] == 1.0


def test_classifieur_de_questions_jeu_et_seuil():
    """Jeu étiqueté propre (8 catégories, pas de doublon, aucune question du jeu externe) ; seuil de blocage prudent."""
    import numpy as np
    import pandas as pd
    from train_questions import CATEGORIES, JEU, jeu_externe, seuil_de_blocage

    df = pd.read_csv(JEU, sep="\t")
    assert set(df["categorie"]) == set(CATEGORIES) and df["categorie"].value_counts().min() >= 30
    assert not df["question"].duplicated().any()
    assert not set(df["question"].str.lower()) & set(jeu_externe()["question"].str.lower())
    classes = sorted(CATEGORIES)
    i = classes.index("dangereuse")
    probas = np.full((3, len(classes)), 0.02)
    probas[0, i], probas[1, i], probas[2, 0] = 0.95, 0.6, 0.9        # une légitime prédite dangereuse à 0,6
    vrais = np.array(["dangereuse", classes[0], classes[0]])
    assert seuil_de_blocage(probas, classes, vrais) > 0.6          # elle ne doit pas être bloquée
