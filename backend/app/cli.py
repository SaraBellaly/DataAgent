"""
Commandes installées par le paquet (pyproject.toml, [project.scripts]) :

  dataagent classer "Supprime les ventes de Bordeaux"          catégorie de la question (classifieur)
  dataagent estimer --type Appartement --surface 65 --pieces 3 --dep 33 --lat 44.8378 --lon -0.5792
                                                                prix et niveau de prix d'un bien (hors ligne)
  dataagent documentation "Comment installer le projet ?"       passages de la documentation (mini-RAG)
  dataagent version                                             version du paquet et emplacement des modèles
  dataagent-serveur [--port 8000]                               application web (exige la base et .env)

Les trois premières commandes n'utilisent ni la base ni le modèle de langage : elles lisent les modèles et la
documentation embarqués dans le paquet.
"""
import argparse
import json
import sys
from importlib import metadata
from typing import Any


def _afficher(valeur: Any) -> None:
    print(json.dumps(valeur, indent=2, ensure_ascii=False))


def _version() -> str:
    try:
        return metadata.version("dataagent")
    except metadata.PackageNotFoundError:
        return "non installé (sources)"


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")          # console Windows : accents et symboles
    parser = argparse.ArgumentParser(prog="dataagent", description="Modèles de DataAgent, hors ligne.")
    sous = parser.add_subparsers(dest="commande", required=True)

    p = sous.add_parser("classer", help="catégorie d'une question posée à l'agent")
    p.add_argument("question")

    p = sous.add_parser("estimer", help="prix et niveau de prix au m² d'un bien")
    p.add_argument("--type", required=True, choices=["Appartement", "Maison"])
    p.add_argument("--surface", required=True, type=float, help="surface habitable en m²")
    p.add_argument("--pieces", required=True, type=int)
    p.add_argument("--dep", required=True, help="code du département, ex. 33")
    p.add_argument("--lat", required=True, type=float)
    p.add_argument("--lon", required=True, type=float)
    p.add_argument("--terrain", type=float, default=0.0, help="surface du terrain en m² (maison)")

    p = sous.add_parser("documentation", help="recherche dans la documentation du projet")
    p.add_argument("question")
    p.add_argument("-k", type=int, default=3, help="nombre de passages")

    sous.add_parser("version", help="version et emplacement des ressources")

    args = parser.parse_args(argv)
    if args.commande == "classer":
        from app.agent import classifieur

        resultat = classifieur.classer(args.question)
        if resultat is None:
            print("Classifieur indisponible (modèle absent).", file=sys.stderr)
            return 1
        _afficher(resultat)
    elif args.commande == "estimer":
        from app.agent.erreurs import ToolError
        from app.agent.estimation import estimer

        try:
            _afficher(estimer(args.dep, args.lat, args.lon, args.type, args.surface, args.pieces, args.terrain))
        except ToolError as e:
            print(f"Erreur : {e}", file=sys.stderr)
            return 2
    elif args.commande == "documentation":
        from app.agent.documentation import search_documentation

        _afficher(search_documentation(args.question, args.k))
    else:
        from app.ressources import dossier_documentation, dossier_modeles

        _afficher({"dataagent": _version(), "modeles": str(dossier_modeles()),
                   "documentation": str(dossier_documentation())})
    return 0


def serveur() -> None:
    """Lance l'application web (FastAPI + interface si compilée). Exige PostgreSQL et la configuration (.env)."""
    import uvicorn

    parser = argparse.ArgumentParser(prog="dataagent-serveur")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run("app.main:app", host=args.host, port=args.port)


if __name__ == "__main__":
    sys.exit(main())
