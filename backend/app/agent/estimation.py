"""
Outil d'estimation (modèles entraînés dans ml/train.py sur les ventes DVF 2025) :

- estimer_bien : prix estimé (régression) et niveau de prix au m² (classification) d'un bien décrit
                 par sa commune, son type, sa surface et son nombre de pièces.

Les modèles sont des fichiers joblib chargés une seule fois. La position du bien est celle du centre des
ventes connues de la commune (latitude et longitude médianes) : l'outil donne un ordre de grandeur pour la
commune, pas une expertise d'une adresse. Lecture seule, comme les autres outils.
"""
import json
import warnings
from functools import lru_cache
from typing import Any

import joblib
import pandas as pd

from app.agent.erreurs import ToolError
from app.ressources import dossier_modeles

# Dossier des modèles : ML_MODELS_DIR (image Docker), paquet installé, ou ml/models du dépôt (app/ressources.py).
# Ce module n'importe la base qu'au moment de chercher une commune : l'estimation pure (estimer) marche hors ligne.
MODELES = dossier_modeles()
TYPES = {"appartement": "Appartement", "maison": "Maison"}
MOIS_NEUTRE = 6   # milieu de l'année : la date de la future vente n'est pas connue
BORNES = {"surface": (9, 500), "pieces": (1, 12)}
INDETERMINE = "indéterminé"


def niveau_ou_abstention(probas: Any, classes: list[str], seuil: float) -> tuple[str, str]:
    """Règle de service (pas une classe apprise) : sous le seuil de confiance, le niveau n'est pas donné."""
    le_plus_probable = classes[int(probas.argmax())]
    return (le_plus_probable if float(probas.max()) >= seuil else INDETERMINE), le_plus_probable


def _seuil_abstention() -> dict[str, Any]:
    """Seuil mesuré par l'étape abstention du pipeline (ml/models/abstention.json) ; sans lui, pas d'abstention."""
    chemin = MODELES / "abstention.json"
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {"seuil_confiance": 0.0}


@lru_cache(maxsize=1)
def _charger() -> tuple[Any, Any, dict]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")   # version de scikit-learn différente de l'entraînement : on refuse
            regression = joblib.load(MODELES / "prix_regression.joblib")
            classification = joblib.load(MODELES / "niveau_classification.joblib")
        metrics = json.loads((MODELES / "metrics.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ToolError("Les modèles d'estimation ne sont pas disponibles : lancer « python ml/train.py ».") from None
    except Exception:
        raise ToolError("Les modèles d'estimation sont illisibles avec cette version de scikit-learn : "
                        "relancer « python ml/train.py ».") from None
    return regression, classification, metrics


def _centre_commune(code: str) -> tuple[str, float, float]:
    from app.agent.tools import _read_only  # import tardif : seule cette étape a besoin de la base
    from app.db.connection import pool_ro

    with pool_ro.connection() as conn:
        _read_only(conn, 5_000)
        row = conn.execute(
            "SELECT max(code_departement), percentile_cont(0.5) WITHIN GROUP (ORDER BY latitude), "
            "       percentile_cont(0.5) WITHIN GROUP (ORDER BY longitude), count(*) "
            "FROM immo.dvf_mutations WHERE code_commune = %s AND latitude IS NOT NULL", (code,)).fetchone()
        conn.rollback()
    if not row or not row[3]:
        raise ToolError(f"Aucune vente connue sous le code {code}. Pour Paris, Lyon et Marseille, utiliser le code "
                        "d'un arrondissement (chercher_commune les liste).")
    return row[0], row[1], row[2]


def _type_et_bornes(type_local: str, surface: float, pieces: int) -> str:
    type_dvf = TYPES.get(str(type_local).strip().lower())
    if not type_dvf:
        raise ToolError("Type de bien non géré : « Appartement » ou « Maison ».")
    for nom, valeur in (("surface", surface), ("pieces", pieces)):
        bas, haut = BORNES[nom]
        if not bas <= float(valeur) <= haut:
            raise ToolError(f"{nom} hors de la plage couverte par les modèles ({bas} à {haut}).")
    return type_dvf


def estimate_property(code_commune: str, type_local: str, surface: float, pieces: int,
                      terrain: float = 0) -> dict[str, Any]:
    """Outil de l'agent : le bien est placé au centre des ventes de sa commune (lu dans la base)."""
    _type_et_bornes(type_local, surface, pieces)
    dep, lat, lon = _centre_commune(str(code_commune).strip())
    return estimer(dep, lat, lon, type_local, surface, pieces, terrain)


def estimer(dep: str, lat: float, lon: float, type_local: str, surface: float, pieces: int,
            terrain: float = 0) -> dict[str, Any]:
    """Estimation à partir d'une position connue, sans base de données (commande `dataagent estimer`)."""
    type_dvf = _type_et_bornes(type_local, surface, pieces)
    regression, classification, metrics = _charger()
    bien = pd.DataFrame([{"type_local": type_dvf, "dep": dep, "surface": float(surface), "pieces": int(pieces),
                          "terrain": float(max(terrain or 0, 0)), "lat": lat, "lon": lon,
                          "mois": MOIS_NEUTRE, "lots": 1}])   # date de vente et nombre de lots : inconnus ici
    bien = pd.concat([bien, regression["voisins"].transform(bien)], axis=1)[regression["variables"]]
    prix = float(regression["pipeline"].predict(bien)[0])
    probas = classification["pipeline"].predict_proba(bien)[0]
    classes = list(classification["pipeline"].classes_)
    abstention = _seuil_abstention()
    niveau, le_plus_probable = niveau_ou_abstention(probas, classes, abstention["seuil_confiance"])
    # Fiabilité annoncée : celle mesurée avec le bien placé au centre de sa commune (cas de cet outil)
    reg = metrics["regression"]["resultats"][metrics["regression"]["retenu"]]["centre_commune"]
    cla = metrics["classification"]["resultats"][metrics["classification"]["retenu"]]["centre_commune"]
    marge = reg["erreur_mediane_pct"] / 100
    return {
        "prix_estime_eur": round(prix, -3),
        "fourchette_eur": [round(prix * (1 - marge), -3), round(prix * (1 + marge), -3)],
        "prix_m2_estime": round(prix / float(surface)),
        "niveau_prix_m2": niveau,
        "confiance_niveau": round(float(probas.max()), 2),
        **({"niveau_le_plus_probable": le_plus_probable,
            "a_verifier": (f"Confiance {float(probas.max()):.2f} sous le seuil de {abstention['seuil_confiance']} : "
                           "niveau non donné, à vérifier par un humain. Le prix estimé reste indicatif."),
            } if niveau == INDETERMINE else {}),
        "seuils_niveaux_eur_m2": classification["seuils_eur_m2"],
        "fiabilite": (f"Sur des ventes jamais vues, l'erreur médiane du modèle est de {reg['erreur_mediane_pct']} % "
                      f"(R² {reg['R2']}) et le niveau est juste dans {round(cla['exactitude'] * 100)} % des cas. "
                      "Le bien est situé au centre des ventes de la commune ; l'état, l'étage ou la rue ne sont "
                      "pas connus du modèle."),
    }
