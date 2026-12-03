"""Chemins et paramètres partagés par les étapes du cycle ML (prepare, train, promote, predict).

Les paramètres viennent de params.yaml (racine du dépôt), suivi par DVC : modifier une valeur puis
`dvc repro` ne relance que les étapes qui en dépendent.
Le suivi MLflow est local par défaut (sqlite:///mlflow.db, artefacts dans mlartifacts/) ;
MLFLOW_TRACKING_URI permet de pointer vers un serveur partagé.
"""
import os
import sys
from pathlib import Path
from typing import Any

import yaml

RACINE = Path(__file__).resolve().parents[1]
ML = RACINE / "ml"
PARAMS = RACINE / "params.yaml"

DONNEES = RACINE / "data" / "ml" / "ventes.parquet"         # sortie de prepare (suivie par DVC)
CANDIDAT = ML / "models" / "candidat"                       # sortie de train (suivie par DVC)
SERVIS = ML / "models"                                      # modèles du champion, lus par l'agent
RAPPORTS = ML / "rapports"                                  # décision de promotion, prédiction d'exemple

FICHIER_REGRESSION = "prix_regression.joblib"
FICHIER_CLASSIFICATION = "niveau_classification.joblib"
FICHIER_METRIQUES = "metrics.json"
FICHIER_RUN = "run.json"
FICHIER_CHAMPION = "champion.json"

# Le module des voisins est partagé avec l'agent (backend/app/agent/voisins.py) : un seul code pour
# l'entraînement et l'utilisation, sinon le modèle répondrait à côté.
os.environ.setdefault("MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR", "false")

if str(RACINE / "backend") not in sys.path:
    sys.path.insert(0, str(RACINE / "backend"))


def charger_params(chemin: Path = PARAMS) -> dict[str, Any]:
    with open(chemin, encoding="utf-8") as f:
        return yaml.safe_load(f)


def tracking_uri() -> str:
    return os.environ.get("MLFLOW_TRACKING_URI") or f"sqlite:///{(RACINE / 'mlflow.db').as_posix()}"


def preparer_mlflow(experience: str):
    """Configure MLflow (suivi local par défaut) et renvoie l'identifiant de l'expérience."""
    import mlflow

    mlflow.set_tracking_uri(tracking_uri())
    exp = mlflow.get_experiment_by_name(experience)
    if exp is not None:
        mlflow.set_experiment(experience)
        return exp.experiment_id
    artefacts = os.environ.get("MLFLOW_ARTIFACT_ROOT") or (RACINE / "mlartifacts").as_uri()
    exp_id = mlflow.create_experiment(experience, artifact_location=artefacts)
    mlflow.set_experiment(experience)
    return exp_id
