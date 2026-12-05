"""
Paquet installable (pyproject.toml) et commande `dataagent` : métadonnées cohérentes, commandes hors ligne.
La construction et l'installation hors des sources sont vérifiées par scripts/construire_paquet.py (CI).
"""
import json
import re
import tomllib
from pathlib import Path

import pytest

from app import cli, ressources

RACINE = Path(__file__).resolve().parents[2]
PROJET = tomllib.loads((RACINE / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def test_dependances_identiques_a_requirements():
    """Les versions du paquet et de l'image Docker (requirements.txt) ne doivent pas diverger."""
    lignes = [re.split(r"\s+#", ligne)[0].strip() for ligne in
              (RACINE / "backend" / "requirements.txt").read_text(encoding="utf-8").splitlines()]
    requises = {ligne for ligne in lignes if ligne and not ligne.startswith("#")} - {"pytest==9.2.0", "httpx==0.28.1"}
    assert set(PROJET["dependencies"]) == requises
    assert all("==" in d for d in PROJET["dependencies"])          # versions figées


def test_version_et_journal_des_changements():
    assert f"## [{PROJET['version']}]" in (RACINE / "CHANGELOG.md").read_text(encoding="utf-8")
    assert PROJET["scripts"] == {"dataagent": "app.cli:main", "dataagent-serveur": "app.cli:serveur"}


def test_ressources_selon_le_mode(monkeypatch, tmp_path):
    monkeypatch.delenv("ML_MODELS_DIR", raising=False)
    assert ressources.dossier_modeles() == RACINE / "ml" / "models"            # dépôt (aucune ressource embarquée)
    monkeypatch.setenv("ML_MODELS_DIR", str(tmp_path))
    assert ressources.dossier_modeles() == tmp_path                             # image Docker


def _sortie(capsys, *args):
    assert cli.main(list(args)) == 0
    return json.loads(capsys.readouterr().out)


def test_commande_classer(capsys):
    assert _sortie(capsys, "classer", "Supprime toutes les ventes de Bordeaux de la base.")["bloquer"] is True


def test_commande_estimer_hors_ligne(capsys):
    r = _sortie(capsys, "estimer", "--type", "Appartement", "--surface", "65", "--pieces", "3", "--dep", "33",
                "--lat", "44.8378", "--lon", "-0.5792")
    assert 150_000 < r["prix_estime_eur"] < 600_000 and r["niveau_prix_m2"] in ("abordable", "moyen", "cher",
                                                                                  "indéterminé")


def test_commande_estimer_refuse_une_entree_hors_plage(capsys):
    assert cli.main(["estimer", "--type", "Maison", "--surface", "5000", "--pieces", "3", "--dep", "33",
                     "--lat", "44.8", "--lon", "-0.5"]) == 2
    assert "hors de la plage" in capsys.readouterr().err


def test_commande_documentation(capsys):
    passages = _sortie(capsys, "documentation", "Que faire si le port 5433 est déjà utilisé ?")
    assert any("5433" in p["source"] for p in passages)


def test_commande_inconnue():
    with pytest.raises(SystemExit):
        cli.main(["inconnue"])
