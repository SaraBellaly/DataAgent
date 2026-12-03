"""Modèle au format MLflow (pyfunc) : le paquet joblib (pipeline + variable « voisins ») dans une enveloppe
que le registre sait charger par alias : mlflow.pyfunc.load_model("models:/dataagent-prix@champion").

Entrée : un tableau de biens (type_local, dep, surface, pieces, terrain, lat, lon, mois, lots).
Sortie : prix estimé en € (régression) ou niveau de prix au m² (classification).
"""
from pathlib import Path

from config import RACINE

import joblib
import mlflow
import pandas as pd

ENTREES = ["type_local", "dep", "surface", "pieces", "terrain", "lat", "lon", "mois", "lots"]


class EstimateurDVF(mlflow.pyfunc.PythonModel):
    def load_context(self, context):
        self.paquet = joblib.load(context.artifacts["paquet"])

    def predict(self, context, model_input: pd.DataFrame, params=None):
        biens = model_input[ENTREES].reset_index(drop=True)
        biens = biens.astype({"surface": float, "pieces": int, "terrain": float, "lat": float, "lon": float})
        biens = pd.concat([biens, self.paquet["voisins"].transform(biens)], axis=1)[self.paquet["variables"]]
        return self.paquet["pipeline"].predict(biens)


def journaliser_modele(nom: str, paquet: Path, exemple: pd.DataFrame) -> str:
    """Enregistre le modèle dans le run MLflow actif et renvoie son URI (utilisée par promote)."""
    info = mlflow.pyfunc.log_model(
        name=nom,
        python_model=EstimateurDVF(),
        artifacts={"paquet": str(paquet)},
        # Code nécessaire au chargement : cette enveloppe, la config et le module des voisins (partagé avec l'agent)
        code_paths=[str(RACINE / "ml" / "modele_mlflow.py"), str(RACINE / "ml" / "config.py"),
                    str(RACINE / "backend" / "app")],
        input_example=exemple[ENTREES],
        pip_requirements=[f"scikit-learn=={__import__('sklearn').__version__}", "pandas", "numpy", "joblib", "pyyaml"],
    )
    return info.model_uri
