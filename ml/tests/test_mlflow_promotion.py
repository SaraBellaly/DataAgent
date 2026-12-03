"""MLflow (runs, registre, alias champion) et règles de promotion."""
import json

import mlflow
import pytest
from promote import decider

SEUILS = {"regression_r2_min": 0.70, "regression_erreur_mediane_pct_max": 20.0,
          "classification_f1_macro_min": 0.70, "tolerance": 0.005}
BON = {"reg_commune_R2": 0.75, "reg_commune_erreur_mediane_pct": 17.0, "cla_commune_f1_macro": 0.74}


@pytest.mark.parametrize(("candidat", "motif"), [
    ({**BON, "reg_commune_R2": 0.60}, "R² régression"),
    ({**BON, "reg_commune_erreur_mediane_pct": 25.0}, "erreur médiane"),
    ({**BON, "cla_commune_f1_macro": 0.65}, "F1 macro classification"),
])
def test_refus_sous_le_seuil(candidat, motif):
    promu, raisons = decider(candidat, None, SEUILS)
    assert not promu and any(motif in r for r in raisons)


def test_refus_si_moins_bon_que_le_champion():
    champion = {**BON, "cla_commune_f1_macro": 0.80}
    promu, raisons = decider(BON, champion, SEUILS)
    assert not promu and "champion" in raisons[0]


def test_promu_si_seuils_franchis_et_pas_moins_bon():
    assert decider(BON, {**BON, "reg_commune_R2": 0.752}, SEUILS) == (True, [])   # écart dans la tolérance
    assert decider(BON, None, SEUILS) == (True, [])


def _cycle(entraine, ventes, params, dossiers, monkeypatch):
    """train (journalisation) puis promote, dans des dossiers temporaires."""
    import promote
    import train

    candidat, servis, rapports = dossiers
    paquet_a, paquet_b, metrics = entraine
    train.sauvegarder(candidat, paquet_a, paquet_b, metrics)
    exemple = ventes.drop(columns=["valeur", "prix_m2", "commune"]).head(3)
    run = train.journaliser(params, metrics, candidat, exemple)
    (candidat / "run.json").write_text(json.dumps(run))
    monkeypatch.setattr(promote, "CANDIDAT", candidat)
    monkeypatch.setattr(promote, "SERVIS", servis)
    monkeypatch.setattr(promote, "RAPPORTS", rapports)
    monkeypatch.setattr(promote, "charger_params", lambda: params)
    promote.main()
    return run, json.loads((rapports / "promotion.json").read_text(encoding="utf-8"))


def test_run_journalise_puis_champion_charge_par_alias(entraine, ventes, params, mlflow_temporaire, monkeypatch):
    dossiers = [mlflow_temporaire / d for d in ("candidat", "servis", "rapports")]
    for d in dossiers:
        d.mkdir()
    # Seuils adaptés aux données synthétiques : on teste la mécanique, pas la qualité
    params = {**params, "promote": {**SEUILS, "regression_r2_min": 0.0, "classification_f1_macro_min": 0.0,
                                    "regression_erreur_mediane_pct_max": 100.0}}
    run, decision = _cycle(entraine, ventes, params, dossiers, monkeypatch)

    # Run MLflow : paramètres et métriques présents
    r = mlflow.get_run(run["run_id"])
    assert "cla_commune_f1_macro" in r.data.metrics and r.data.params["graine"] == "42"
    # Promotion : alias champion posé, fichiers servis copiés, champion.json écrit
    assert decision["promu"] is True
    servis = dossiers[1]
    assert (servis / "prix_regression.joblib").exists() and (servis / "champion.json").exists()
    version = mlflow.MlflowClient().get_model_version_by_alias("test-prix", "champion")
    assert str(version.version) == decision["versions"]["test-prix"]
    # Chargement par alias, sans connaître la version, puis prédiction
    from predict import predire

    sortie = predire(ventes.head(4), params)
    assert (sortie["prix_estime_eur"] > 0).all()
    assert set(sortie["niveau_prix_m2"]) <= {"abordable", "moyen", "cher"}

    # Second cycle avec des seuils impossibles : refus, le champion reste en place
    params_strict = {**params, "promote": {**SEUILS, "regression_r2_min": 2.0}}
    avant = (servis / "champion.json").read_text(encoding="utf-8")
    _, refus = _cycle(entraine, ventes, params_strict, dossiers, monkeypatch)
    assert refus["promu"] is False and refus["raisons_du_refus"]
    assert (servis / "champion.json").read_text(encoding="utf-8") == avant
