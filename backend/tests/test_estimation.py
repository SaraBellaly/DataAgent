"""
Modèles de machine learning (ml/train.py) et outil estimer_bien, sur la base réelle.
"""
import json

import pytest

from app.agent import estimation, tools
from app.agent.estimation import MODELES

pytestmark = pytest.mark.integration


def test_metriques_du_modele_au_dessus_des_seuils():
    """Contrôle de non-régression : un modèle réentraîné moins bon est refusé."""
    m = json.loads((MODELES / "metrics.json").read_text(encoding="utf-8"))
    reg = m["regression"]["resultats"][m["regression"]["retenu"]]
    cla = m["classification"]["resultats"][m["classification"]["retenu"]]
    ref = m["regression"]["resultats"]["reference (prix médian)"]
    assert reg["R2"] >= 0.7 and reg["erreur_mediane_pct"] <= 20
    assert reg["MAE_eur"] < ref["MAE_eur"] * 0.6               # nettement meilleur que la référence
    assert cla["F1_macro"] >= 0.70
    assert m["donnees"]["test"] > 10_000                        # évalué sur des ventes jamais vues


@pytest.mark.donnees
def test_estimation_bordeaux(_app_started):
    code = tools.find_commune("Bordeaux")[0]["code_insee"]
    r = estimation.estimate_property(code, "Appartement", 65, 3)
    assert 150_000 < r["prix_estime_eur"] < 600_000
    assert r["fourchette_eur"][0] < r["prix_estime_eur"] < r["fourchette_eur"][1]
    assert r["niveau_prix_m2"] in ("abordable", "moyen", "cher")
    assert 3_000 < r["prix_m2_estime"] < 8_000


@pytest.mark.donnees
def test_plus_grand_et_plus_cher(_app_started):
    code = "69383"   # Lyon 3e arrondissement
    petit = estimation.estimate_property(code, "Appartement", 30, 1)["prix_estime_eur"]
    grand = estimation.estimate_property(code, "Appartement", 100, 4)["prix_estime_eur"]
    assert grand > petit


def test_entrees_refusees(_app_started):
    with pytest.raises(tools.ToolError):
        estimation.estimate_property("33063", "Château", 100, 4)
    with pytest.raises(tools.ToolError):
        estimation.estimate_property("33063", "Maison", 5000, 4)
    with pytest.raises(tools.ToolError):
        estimation.estimate_property("69123", "Appartement", 60, 3)   # Lyon : seulement des arrondissements


def test_abstention_sous_le_seuil():
    """Seuil d'abstention : sous la confiance minimale, le niveau devient « indéterminé » (règle de service)."""
    import numpy as np

    classes = ["abordable", "cher", "moyen"]
    assert estimation.niveau_ou_abstention(np.array([0.8, 0.1, 0.1]), classes, 0.7) == ("abordable", "abordable")
    assert estimation.niveau_ou_abstention(np.array([0.5, 0.4, 0.1]), classes, 0.7) == ("indéterminé", "abordable")
    assert estimation.niveau_ou_abstention(np.array([0.5, 0.4, 0.1]), classes, 0.0)[0] == "abordable"


def test_seuil_d_abstention_mesure_et_coherent():
    seuil = json.loads((MODELES / "abstention.json").read_text(encoding="utf-8"))
    assert 0.5 <= seuil["seuil_confiance"] <= 0.9
    assert seuil["mesure"]["exactitude"] > seuil["sans_abstention"]["exactitude"]
    assert seuil["mesure"]["couverture"] >= 0.5          # au moins la moitié des biens reçoit un niveau
