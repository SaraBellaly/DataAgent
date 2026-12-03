"""Fixtures du cycle ML : données synthétiques (aucune base), paramètres réduits, MLflow temporaire."""
import copy
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ML = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ML))

import config  # noqa: E402  (ajoute aussi backend/ au chemin)


@pytest.fixture(scope="session")
def ventes() -> pd.DataFrame:
    """~1 500 ventes réparties dans 6 communes : le prix au m² dépend de la commune et du type de bien."""
    rng = np.random.default_rng(0)
    communes = {"33063": ("33", 44.84, -0.58, 4800), "31555": ("31", 43.60, 1.44, 3900),
                "42218": ("42", 45.44, 4.39, 1400), "69383": ("69", 45.76, 4.85, 5200),
                "59350": ("59", 50.63, 3.06, 3300), "23096": ("23", 46.17, 1.87, 900)}
    lignes = []
    for code, (dep, lat, lon, m2) in communes.items():
        for _ in range(250):
            maison = rng.random() < 0.4
            surface = float(rng.integers(20, 160))
            prix_m2 = m2 * (0.85 if maison else 1.0) * rng.lognormal(0, 0.15)
            lignes.append({"type_local": "Maison" if maison else "Appartement", "valeur": round(surface * prix_m2),
                           "surface": surface, "pieces": int(max(1, surface // 22)),
                           "terrain": float(rng.integers(100, 800)) if maison else 0.0, "dep": dep, "commune": code,
                           "lat": lat + rng.normal(0, 0.02), "lon": lon + rng.normal(0, 0.02),
                           "mois": int(rng.integers(1, 13)), "lots": 0 if maison else 1})
    df = pd.DataFrame(lignes)
    df["prix_m2"] = df["valeur"] / df["surface"]
    return df


@pytest.fixture(scope="session")
def params() -> dict:
    """params.yaml du dépôt, avec une grille réduite pour des tests rapides."""
    p = copy.deepcopy(config.charger_params())
    p["train"]["grille"] = p["train"]["grille"][:1]
    p["train"]["max_iter"] = 60
    p["mlflow"] = {**p["mlflow"], "experience": "tests", "modele_regression": "test-prix",
                   "modele_classification": "test-niveau"}
    return p


@pytest.fixture(scope="session")
def entraine(ventes, params):
    """Un entraînement complet sur les données synthétiques (réutilisé par plusieurs tests)."""
    from train import Entrainement

    return Entrainement(params, log=lambda _: None).executer(ventes)


@pytest.fixture
def mlflow_temporaire(tmp_path, monkeypatch):
    """Suivi et registre MLflow dans un dossier temporaire : aucun effet sur mlflow.db du dépôt."""
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}")
    monkeypatch.setenv("MLFLOW_ARTIFACT_ROOT", (tmp_path / "artefacts").as_uri())
    return tmp_path
