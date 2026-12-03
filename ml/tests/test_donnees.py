"""Données : nettoyage, découpage stratifié, absence de fuite de la cible dans la variable « voisins »."""
import numpy as np
import pandas as pd
import pytest

from app.agent.voisins import VoisinsPrix
from data import nettoyer

BORNES = {"prix_m2_min": 500, "prix_m2_max": 30000, "surface_min": 9, "surface_max": 500, "pieces_max": 12}


def _vente(**kw):
    base = {"type_local": "Appartement", "valeur": 200000, "surface": 50, "pieces": 2, "terrain": 0, "dep": "33",
            "commune": "33063", "lat": 44.8, "lon": -0.5, "mois": 6, "lots": 1}
    return {**base, **kw}


def test_nettoyage_ecarte_les_valeurs_aberrantes():
    df = pd.DataFrame([_vente(), _vente(valeur=1000), _vente(surface=4, valeur=20000), _vente(pieces=20),
                       _vente(valeur=20_000_000)])
    propre = nettoyer(df, BORNES)
    assert len(propre) == 1
    assert propre["prix_m2"].iloc[0] == 4000


def test_decoupage_stratifie(entraine, ventes, params):
    _, _, metrics = entraine
    d = metrics["donnees"]
    assert d["entrainement"] + d["test"] == d["ventes"] == len(ventes)
    assert abs(d["test"] / d["ventes"] - params["train"]["test_size"]) < 0.01


def test_seuils_des_niveaux_ordonnes(entraine):
    seuils = entraine[1]["seuils_eur_m2"]
    assert seuils["seuil_abordable_moyen"] < seuils["seuil_moyen_cher"]


def test_voisins_sans_fuite_de_la_cible():
    """À l'entraînement, une vente ne doit jamais compter son propre prix parmi ses voisins."""
    rng = np.random.default_rng(1)
    n = 300
    df = pd.DataFrame({"type_local": "Appartement", "lat": 45 + rng.normal(0, 0.01, n),
                       "lon": 4 + rng.normal(0, 0.01, n), "prix_m2": 3000.0})
    df.loc[0, "prix_m2"] = 1_000_000.0          # prix extrême : s'il fuyait, il apparaîtrait dans ses voisins
    v = VoisinsPrix().fit(df)
    en_entrainement = v.transform(df, entrainement=True)
    assert en_entrainement.loc[0, "voisins_med5"] == pytest.approx(3000.0)
    assert en_entrainement.loc[0, "voisins_pondere"] == pytest.approx(3000.0)
    # Hors entraînement (estimation d'un nouveau bien), la vente 0 est un voisin légitime
    assert v.transform(df.iloc[[0]], entrainement=False).loc[0, "voisins_pondere"] > 3000.0
