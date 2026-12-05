"""Construit le paquet installable (roue .whl et archive source) puis le vérifie HORS des sources.

Étapes (comme au TP4 du cours) :
  1. copie des modèles (ml/models) et de la documentation dans backend/app/donnees_embarquees/ (temporaire) ;
  2. python -m build : dist/dataagent-1.0.0-py3-none-any.whl et dist/dataagent-1.0.0.tar.gz ;
  3. liste du contenu de la roue : modèles, documentation et commandes présents ;
  4. environnement Python neuf dans un dossier temporaire, installation de la roue seule ;
  5. commandes lancées depuis ce dossier temporaire (hors du dépôt) : les modèles sont lus dans le paquet installé.
Rapport final CONFORME ou NON CONFORME (code de sortie 0 ou 1).
Lancement : backend\\.venv\\Scripts\\python scripts\\construire_paquet.py   (exige : pip install build)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import venv
import zipfile
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
EMBARQUE = RACINE / "backend" / "app" / "donnees_embarquees"
MODELES = ["prix_regression.joblib", "niveau_classification.joblib", "metrics.json", "abstention.json",
           "questions.joblib", "questions_metrics.json", "champion.json"]
sys.path.insert(0, str(RACINE / "backend"))
from app.agent.documentation import DOCUMENTS  # noqa: E402

resultats: list[tuple[str, bool, str]] = []


def controle(nom: str, ok: bool, detail: str = "") -> None:
    resultats.append((nom, ok, detail))
    print(f"  [{'OK' if ok else 'ECHEC'}] {nom}{' : ' + detail if detail else ''}")


def copier_ressources() -> None:
    shutil.rmtree(EMBARQUE, ignore_errors=True)
    (EMBARQUE / "modeles").mkdir(parents=True)
    for nom in MODELES:
        shutil.copy2(RACINE / "ml" / "models" / nom, EMBARQUE / "modeles" / nom)
    for doc in DOCUMENTS:
        cible = EMBARQUE / "documentation" / doc
        cible.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(RACINE / doc, cible)


def construire() -> Path:
    for dossier in ("dist", "build"):
        shutil.rmtree(RACINE / dossier, ignore_errors=True)
    copier_ressources()
    try:
        subprocess.run([sys.executable, "-m", "build", str(RACINE)], check=True, cwd=RACINE,
                       stdout=subprocess.DEVNULL)
    finally:
        shutil.rmtree(EMBARQUE, ignore_errors=True)     # le dépôt reste lu depuis ml/models en développement
        for egg in (RACINE / "backend").glob("*.egg-info"):
            shutil.rmtree(egg, ignore_errors=True)
    roues = list((RACINE / "dist").glob("dataagent-*.whl"))
    controle("Construction (python -m build)", len(roues) == 1 and any((RACINE / "dist").glob("*.tar.gz")),
             ", ".join(p.name for p in (RACINE / "dist").iterdir()))
    return roues[0]


def inspecter(roue: Path) -> None:
    noms = zipfile.ZipFile(roue).namelist()
    for nom in MODELES:
        controle(f"Roue : modèle {nom}", f"app/donnees_embarquees/modeles/{nom}" in noms)
    controle("Roue : documentation du mini-RAG", all(f"app/donnees_embarquees/documentation/{d}" in noms
                                                     for d in DOCUMENTS), f"{len(DOCUMENTS)} fichiers")
    controle("Roue : commandes dataagent et dataagent-serveur",
             any(n.endswith("entry_points.txt") for n in noms) and "app/cli.py" in noms)
    controle("Roue : aucun test ni secret", not any("/tests/" in n or n.endswith(".env") for n in noms))
    print(f"  Taille de la roue : {roue.stat().st_size / 1e6:.1f} Mo, {len(noms)} fichiers")


def verifier_installation(roue: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="dataagent-paquet-") as tmp:
        tmp_path = Path(tmp)
        env_dir = tmp_path / "venv"
        venv.create(env_dir, with_pip=True)
        bin_dir = env_dir / ("Scripts" if os.name == "nt" else "bin")
        python = bin_dir / ("python.exe" if os.name == "nt" else "python")
        commande = bin_dir / ("dataagent.exe" if os.name == "nt" else "dataagent")
        print("  Installation de la roue dans un environnement neuf (dépendances depuis PyPI)…")
        subprocess.run([str(python), "-m", "pip", "install", "--quiet", str(roue)], check=True)
        # Hors du dépôt, sans variable d'environnement ni .env : seules les ressources du paquet sont lisibles
        env = {k: v for k, v in os.environ.items() if k not in ("ML_MODELS_DIR", "DOCS_DIR", "PYTHONPATH")}
        env["PYTHONIOENCODING"] = "utf-8"

        def lancer(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run([str(commande), *args], cwd=tmp_path, env=env, capture_output=True,
                                  text=True, encoding="utf-8")

        r = lancer("version")
        info = json.loads(r.stdout) if r.returncode == 0 else {}
        controle("Commande installée : dataagent version", info.get("dataagent") == "1.0.0", info.get("dataagent", r.stderr))
        controle("Modèles lus dans le paquet installé (pas dans le dépôt)",
                 "site-packages" in info.get("modeles", "") and str(RACINE) not in info.get("modeles", ""),
                 info.get("modeles", ""))
        r = lancer("classer", "Supprime toutes les ventes de Bordeaux de la base.")
        sortie = json.loads(r.stdout) if r.returncode == 0 else {}
        controle("dataagent classer : demande dangereuse bloquée", sortie.get("bloquer") is True, r.stdout.strip()[:80])
        r = lancer("estimer", "--type", "Appartement", "--surface", "65", "--pieces", "3", "--dep", "33",
                   "--lat", "44.8378", "--lon", "-0.5792")
        sortie = json.loads(r.stdout) if r.returncode == 0 else {}
        controle("dataagent estimer : T3 de 65 m² à Bordeaux", 150_000 < sortie.get("prix_estime_eur", 0) < 600_000,
                 f"{sortie.get('prix_estime_eur')} €, niveau {sortie.get('niveau_prix_m2')}" if sortie else r.stderr[-200:])
        r = lancer("documentation", "Que faire si le port 5433 est déjà utilisé ?")
        sortie = json.loads(r.stdout) if r.returncode == 0 else []
        controle("dataagent documentation : passage retrouvé",
                 any("5433" in p["source"] for p in sortie), sortie[0]["source"] if sortie else r.stderr[-200:])
        r = lancer("estimer", "--type", "Maison", "--surface", "5000", "--pieces", "3", "--dep", "33",
                   "--lat", "44.8", "--lon", "-0.5")
        controle("dataagent estimer : entrée hors plage refusée proprement", r.returncode == 2 and "hors de la plage" in r.stderr)
        # L'application web s'importe (sans se connecter) avec une configuration minimale
        r = subprocess.run([str(python), "-c", "import app.main; print(len(app.main.app.routes))"], cwd=tmp_path,
                           env={**env, "ANALYST_RO_PASSWORD": "x", "APP_AGENT_PASSWORD": "x"},
                           capture_output=True, text=True)
        controle("Application web importable depuis le paquet", r.returncode == 0, f"{r.stdout.strip()} routes" if
                 r.returncode == 0 else r.stderr[-200:])


def main() -> int:
    print("1. Construction")
    roue = construire()
    print("2. Contenu de la roue")
    inspecter(roue)
    print("3. Installation et commandes hors des sources")
    verifier_installation(roue)
    echecs = [n for n, ok, _ in resultats if not ok]
    print(f"\n{'CONFORME' if not echecs else 'NON CONFORME'} : {len(resultats) - len(echecs)}/{len(resultats)} contrôles"
          + (f" ; échecs : {', '.join(echecs)}" if echecs else ""))
    return 1 if echecs else 0


if __name__ == "__main__":
    sys.exit(main())
