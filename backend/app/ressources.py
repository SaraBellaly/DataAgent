"""
Emplacement des modèles entraînés et de la documentation, selon le mode d'exécution :
  1. variable d'environnement (ML_MODELS_DIR, DOCS_DIR) : image Docker ;
  2. fichiers embarqués dans le paquet installé (app/donnees_embarquees/, copiés par scripts/construire_paquet.py) ;
  3. dépôt Git (ml/models/, fichiers Markdown) : développement.
Aucune dépendance à la base ni à la configuration : utilisable par la commande `dataagent` hors ligne.
"""
import os
from pathlib import Path

EMBARQUE = Path(__file__).resolve().parent / "donnees_embarquees"
DEPOT = Path(__file__).resolve().parents[2]


def _choisir(variable: str, embarque: Path, depot: Path) -> Path:
    if os.environ.get(variable):
        return Path(os.environ[variable])
    return embarque if embarque.is_dir() else depot


def dossier_modeles() -> Path:
    return _choisir("ML_MODELS_DIR", EMBARQUE / "modeles", DEPOT / "ml" / "models")


def dossier_documentation() -> Path:
    return _choisir("DOCS_DIR", EMBARQUE / "documentation", DEPOT)
