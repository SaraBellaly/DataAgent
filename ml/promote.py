"""Étape promote : décide si le candidat (étape train) devient le champion.

Règles (params.yaml, section promote) :
  1. le candidat franchit les seuils de qualité, mesurés avec le bien au centre de sa commune (cas de l'agent) ;
  2. il n'est pas moins bon que le champion en service (à la tolérance près).
Si oui : ses deux modèles sont inscrits au registre MLflow avec l'alias « champion », et ses fichiers sont
copiés dans ml/models/ (lus par l'outil estimer_bien de l'agent). Sinon, le champion reste en place.
La décision et ses raisons sont écrites dans ml/rapports/promotion.json.

Lancement : python ml/promote.py   — ou   dvc repro promote
"""
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from config import (
    CANDIDAT,
    FICHIER_CHAMPION,
    FICHIER_CLASSIFICATION,
    FICHIER_METRIQUES,
    FICHIER_REGRESSION,
    FICHIER_RUN,
    RAPPORTS,
    SERVIS,
    charger_params,
    preparer_mlflow,
)

from train import metriques_cles


def _lire(chemin: Path) -> dict[str, Any] | None:
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else None


def decider(candidat: dict[str, float], champion: dict[str, float] | None, seuils: dict[str, float]
            ) -> tuple[bool, list[str]]:
    """Renvoie (promu ?, raisons). Les métriques sont celles de metriques_cles()."""
    raisons = []
    if candidat["reg_commune_R2"] < seuils["regression_r2_min"]:
        raisons.append(f"R² régression {candidat['reg_commune_R2']} < {seuils['regression_r2_min']}")
    if candidat["reg_commune_erreur_mediane_pct"] > seuils["regression_erreur_mediane_pct_max"]:
        raisons.append(f"erreur médiane {candidat['reg_commune_erreur_mediane_pct']} % > "
                       f"{seuils['regression_erreur_mediane_pct_max']} %")
    if candidat["cla_commune_f1_macro"] < seuils["classification_f1_macro_min"]:
        raisons.append(f"F1 macro classification {candidat['cla_commune_f1_macro']} < "
                       f"{seuils['classification_f1_macro_min']}")
    if champion is not None:
        tol = seuils["tolerance"]
        if candidat["reg_commune_R2"] < champion["reg_commune_R2"] - tol:
            raisons.append(f"R² moins bon que le champion ({candidat['reg_commune_R2']} contre "
                           f"{champion['reg_commune_R2']})")
        if candidat["cla_commune_f1_macro"] < champion["cla_commune_f1_macro"] - tol:
            raisons.append(f"F1 macro moins bon que le champion ({candidat['cla_commune_f1_macro']} contre "
                           f"{champion['cla_commune_f1_macro']})")
    return not raisons, raisons


def inscrire_au_registre(run: dict[str, str], params: dict[str, Any]) -> dict[str, str]:
    """Inscrit les deux modèles du run au registre et leur donne l'alias champion. Renvoie les versions."""
    import mlflow
    from mlflow import MlflowClient

    preparer_mlflow(params["mlflow"]["experience"])
    client = MlflowClient()
    alias = params["mlflow"]["alias"]
    versions = {}
    for cle, nom in (("uri_regression", params["mlflow"]["modele_regression"]),
                     ("uri_classification", params["mlflow"]["modele_classification"])):
        version = mlflow.register_model(run[cle], nom)
        client.set_registered_model_alias(nom, alias, version.version)
        versions[nom] = str(version.version)
    client.set_tag(run["run_id"], "statut_promotion", alias)
    return versions


def main() -> None:
    params = charger_params()
    metrics_candidat = _lire(CANDIDAT / FICHIER_METRIQUES)
    run = _lire(CANDIDAT / FICHIER_RUN)
    if metrics_candidat is None or run is None:
        raise SystemExit("Aucun candidat : lancer d'abord l'étape train (dvc repro train).")
    metrics_champion = _lire(SERVIS / FICHIER_METRIQUES)
    champion_actuel = _lire(SERVIS / FICHIER_CHAMPION)
    # Comparaison avec le champion seulement s'il a été promu par ce cycle (sinon : modèle de référence)
    cles_champion = metriques_cles(metrics_champion) if metrics_champion and champion_actuel else None

    candidat = metriques_cles(metrics_candidat)
    promu, raisons = decider(candidat, cles_champion, params["promote"])
    decision: dict[str, Any] = {"date": datetime.now().isoformat(timespec="seconds"), "run_id": run["run_id"],
                                "promu": promu, "raisons_du_refus": raisons, "candidat": candidat,
                                "champion_precedent": cles_champion, "seuils": params["promote"]}
    if promu:
        decision["versions"] = inscrire_au_registre(run, params)
        for fichier in (FICHIER_REGRESSION, FICHIER_CLASSIFICATION, FICHIER_METRIQUES):
            shutil.copy2(CANDIDAT / fichier, SERVIS / fichier)
        champion = {"run_id": run["run_id"], "promu_le": decision["date"], "versions": decision["versions"],
                    "alias": params["mlflow"]["alias"], "metriques": candidat}
        (SERVIS / FICHIER_CHAMPION).write_text(json.dumps(champion, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Candidat promu champion : {decision['versions']}")
    else:
        print("Candidat refusé, le champion reste en service :\n  - " + "\n  - ".join(raisons))
    RAPPORTS.mkdir(exist_ok=True)
    (RAPPORTS / "promotion.json").write_text(json.dumps(decision, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
