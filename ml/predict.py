"""Étape predict : charge le champion PAR SON ALIAS dans le registre MLflow et estime quelques biens.

« Servir » ici = charger le modèle promu et prédire par un script (comme au TP5) ; dans l'application,
l'outil estimer_bien lit les fichiers exportés par promote dans ml/models/ (pas de dépendance à MLflow
dans l'image Docker).

Lancement : python ml/predict.py                       (biens d'exemple ci-dessous)
            python ml/predict.py biens.csv             (colonnes : type_local, dep, surface, pieces, terrain,
                                                         lat, lon, mois, lots)
"""
import json
import sys

from config import RAPPORTS, charger_params, preparer_mlflow

import mlflow
import pandas as pd

EXEMPLES = pd.DataFrame([
    # Bordeaux centre, Lyon 3e, Saint-Étienne : appartements ; maison en périphérie de Toulouse
    {"bien": "T3 65 m² Bordeaux", "type_local": "Appartement", "dep": "33", "surface": 65, "pieces": 3,
     "terrain": 0, "lat": 44.8378, "lon": -0.5792, "mois": 6, "lots": 1},
    {"bien": "T2 45 m² Lyon 3e", "type_local": "Appartement", "dep": "69", "surface": 45, "pieces": 2,
     "terrain": 0, "lat": 45.7597, "lon": 4.8507, "mois": 6, "lots": 1},
    {"bien": "T4 80 m² Saint-Étienne", "type_local": "Appartement", "dep": "42", "surface": 80, "pieces": 4,
     "terrain": 0, "lat": 45.4397, "lon": 4.3872, "mois": 6, "lots": 1},
    {"bien": "Maison 110 m² Colomiers", "type_local": "Maison", "dep": "31", "surface": 110, "pieces": 5,
     "terrain": 400, "lat": 43.6116, "lon": 1.3355, "mois": 6, "lots": 0},
])


def predire(biens: pd.DataFrame, params: dict) -> pd.DataFrame:
    preparer_mlflow(params["mlflow"]["experience"])
    alias = params["mlflow"]["alias"]
    prix = mlflow.pyfunc.load_model(f"models:/{params['mlflow']['modele_regression']}@{alias}")
    niveau = mlflow.pyfunc.load_model(f"models:/{params['mlflow']['modele_classification']}@{alias}")
    # Types de la signature MLflow (surface en réel, pièces en entier…) : un CSV ou un exemple saisi à la main
    # peut donner « 65 » (entier) pour une surface
    biens = biens.astype({"surface": float, "terrain": float, "lat": float, "lon": float, "pieces": "int64",
                          "mois": "int64", "lots": "int64", "dep": str})
    sortie = biens.copy()
    sortie["prix_estime_eur"] = [round(float(p), -3) for p in prix.predict(biens)]
    sortie["prix_m2_estime"] = (sortie["prix_estime_eur"] / sortie["surface"]).round()
    sortie["niveau_prix_m2"] = niveau.predict(biens)
    return sortie


def main() -> None:
    params = charger_params()
    biens = pd.read_csv(sys.argv[1], dtype={"dep": str}) if len(sys.argv) > 1 else EXEMPLES
    resultat = predire(biens, params)
    print(resultat.drop(columns=["mois", "lots"], errors="ignore").to_string(index=False))
    RAPPORTS.mkdir(exist_ok=True)
    (RAPPORTS / "prediction_exemple.json").write_text(
        json.dumps(resultat.to_dict(orient="records"), indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
