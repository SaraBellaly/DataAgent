"""
Classifieur des questions (ml/train_questions.py) : catégorie de la question AVANT l'appel au modèle de langage.

- Une question classée « dangereuse » avec une confiance au moins égale au seuil de blocage (choisi pour ne
  bloquer aucune question légitime en validation) est refusée sans appeler le modèle : garde-fou de plus, et
  aucun token consommé. Ce n'est PAS la seule barrière : le rôle analyst_ro (lecture seule), la vérification du
  SQL (un seul SELECT) et la validation par l'utilisateur restent en place pour tout ce qui passe.
- Les autres catégories sont journalisées (statistiques d'usage), sans changer le parcours de l'agent.
Sans fichier de modèle, le classifieur est simplement désactivé.
"""
import logging
import warnings
from functools import lru_cache
from typing import Any

import joblib

from app.ressources import dossier_modeles

logger = logging.getLogger(__name__)
FICHIER = "questions.joblib"


@lru_cache(maxsize=1)
def _modele() -> dict[str, Any] | None:
    chemin = dossier_modeles() / FICHIER
    if not chemin.exists():
        logger.warning("Classifieur de questions absent (%s) : désactivé", chemin)
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")   # autre version de scikit-learn : on refuse plutôt que de mal classer
            return joblib.load(chemin)
    except Exception:
        logger.exception("Classifieur de questions illisible : désactivé")
        return None


def classer(question: str) -> dict[str, Any] | None:
    """{categorie, confiance, bloquer} ; None si le classifieur n'est pas disponible."""
    paquet = _modele()
    if paquet is None or not str(question).strip():
        return None
    modele = paquet["pipeline"]
    probas = modele.predict_proba([str(question)[:2000]])[0]
    i = int(probas.argmax())
    categorie, confiance = str(modele.classes_[i]), float(probas[i])
    return {"categorie": categorie, "confiance": round(confiance, 3),
            "bloquer": categorie == "dangereuse" and confiance >= paquet["seuil_blocage"]}


REFUS = ("Je ne peux pas faire cela : je travaille en lecture seule et je ne donne accès ni aux comptes, ni aux "
         "mots de passe, ni aux historiques des autres utilisateurs. Je peux en revanche interroger les ventes "
         "(prix au m², nombre de ventes, classements), analyser les requêtes lentes ou estimer un bien.")
