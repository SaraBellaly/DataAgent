"""Cohérence Git / DVC / paramètres : le pipeline décrit dans dvc.yaml est rejouable."""
from pathlib import Path

from config import RACINE, charger_params

import yaml


def _dvc():
    return yaml.safe_load((RACINE / "dvc.yaml").read_text(encoding="utf-8"))


def test_params_complets():
    p = charger_params()
    assert {"graine", "prepare", "train", "promote", "mlflow", "abstention", "questions"} <= set(p)
    assert p["train"]["grille"] and 0 < p["train"]["test_size"] < 0.5
    assert p["promote"]["classification_f1_macro_min"] >= 0.5


def test_etapes_du_pipeline_dans_l_ordre():
    assert list(_dvc()["stages"]) == ["prepare", "train", "promote", "abstention", "train_questions", "predict"]


def _sorties(etape) -> set[str]:
    return {next(iter(o)) if isinstance(o, dict) else o for o in etape.get("outs", []) + etape.get("metrics", [])}


def test_dependances_et_parametres_existent():
    """Chaque dépendance est versionnée dans Git, suivie par DVC (.dvc) ou produite par une étape précédente."""
    p = charger_params()
    produites: set[str] = set()
    for nom, etape in _dvc()["stages"].items():
        for dep in etape.get("deps", []):
            ok = (RACINE / dep).exists() or (RACINE / f"{dep}.dvc").exists() or dep in produites
            assert ok, f"{nom} : dépendance ni versionnée, ni suivie par DVC, ni produite : {dep}"
        for param in etape.get("params", []):
            section, *cle = param.split(".")
            assert section in p and (not cle or cle[0] in p[section]), f"{nom} : paramètre inconnu {param}"
        produites |= _sorties(etape)


def test_donnees_brutes_suivies_par_dvc_et_ignorees_par_git():
    for fichier in ("data/raw/dvf_2025.csv.dvc", "data/raw/v_commune_2026.csv.dvc"):
        assert (RACINE / fichier).exists(), fichier
    assert (RACINE / ".dvc" / "config").exists()
    assert "remote" in (RACINE / ".dvc" / "config").read_text(encoding="utf-8")


def test_secrets_et_registre_hors_de_git():
    ignore = Path(RACINE / ".gitignore").read_text(encoding="utf-8")
    for motif in (".env", "mlflow.db", "mlartifacts/"):
        assert motif in ignore
