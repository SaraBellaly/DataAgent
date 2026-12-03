"""Évaluation de la recherche du mini-RAG (sans appel au modèle de langage) : le bon passage est-il retrouvé ?

Mesures sur le jeu evaluation/rag_questions.py (20 questions) :
  - réussite@1 et réussite@3 : une section attendue figure parmi les 1 ou 3 premiers passages ;
  - MRR@5 : moyenne de 1/rang du premier passage attendu (0 s'il n'est pas dans les 5 premiers).
Configurations comparées : représentation (mots, mots sans mots vides, n-grammes de caractères, hybride),
taille des morceaux, titres indexés ou non. Écrit evaluation/RESULTATS_RAG.md.

Lancement : backend\\.venv\\Scripts\\python evaluation\\rag_eval.py
"""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))
sys.path.insert(0, str(RACINE / "evaluation"))

from rag_questions import QUESTIONS  # noqa: E402

from app.agent.documentation import DOCUMENTS, TAILLE_CIBLE, Index, decouper  # noqa: E402


def corpus(taille: int):
    return [m for nom in DOCUMENTS for m in decouper((RACINE / nom).read_text(encoding="utf-8"), nom, taille)]


def attendu(morceau, cibles) -> bool:
    return any(morceau.source == f and any(frag in t for t in morceau.titres) for f, frag in cibles)


def evaluer(index: Index) -> dict:
    h1 = h3 = mrr = 0.0
    echecs = []
    for code, question, cibles in QUESTIONS:
        resultats = index.chercher(question, k=5, seuil=0.0)
        rang = next((i + 1 for i, (m, _) in enumerate(resultats) if attendu(m, cibles)), None)
        h1 += rang == 1
        h3 += rang is not None and rang <= 3
        mrr += 1 / rang if rang else 0
        if not rang or rang > 3:
            premier = resultats[0][0].reference if resultats else "aucun passage"
            echecs.append((code, question, rang, premier))
    n = len(QUESTIONS)
    return {"h1": h1 / n, "h3": h3 / n, "mrr": mrr / n, "echecs": echecs}


def main() -> None:
    lignes = ["# Évaluation de la recherche du mini-RAG", "",
              f"Jeu de référence : {len(QUESTIONS)} questions sur le projet (`evaluation/rag_questions.py`), "
              "chacune avec les sections de la documentation qui y répondent. Mesure de la **recherche seule** (sans modèle de langage) : réussite@k = une section "
              "attendue parmi les k premiers passages ; MRR@5 = moyenne de 1/rang.", "",
              "| Représentation | Taille des morceaux | Titres indexés | Morceaux | Réussite@1 | Réussite@3 | MRR@5 |",
              "|---|---|---|---|---|---|---|"]
    configurations = [(mode, TAILLE_CIBLE, True) for mode in ("mots", "mots_sans_vides", "caracteres", "hybride")]
    configurations += [("hybride", 500, True), ("hybride", 1500, True), ("hybride", TAILLE_CIBLE, False)]
    resultats = {}
    for mode, taille, titres in configurations:
        morceaux = corpus(taille)
        r = evaluer(Index(morceaux, mode=mode, titres=titres))
        resultats[(mode, taille, titres)] = r
        lignes.append(f"| {mode} | {taille} | {'oui' if titres else 'non'} | {len(morceaux)} | {r['h1']:.0%} | "
                      f"{r['h3']:.0%} | {r['mrr']:.2f} |")
        print(f"{mode:16} taille {taille:5} titres {titres!s:5} : @1 {r['h1']:.0%}  @3 {r['h3']:.0%}  "
              f"MRR {r['mrr']:.2f}")
    retenu = resultats[("hybride", TAILLE_CIBLE, True)]
    lignes += ["", f"**Configuration retenue** : hybride, morceaux d'environ {TAILLE_CIBLE} caractères, titres indexés "
               "(celle de `backend/app/agent/documentation.py`). Des morceaux de 1 500 caractères font un peu mieux au "
               "premier rang, mais doublent le texte envoyé au modèle pour chaque question (quota Groq de 8 000 "
               "tokens par minute). **Biais** : la configuration est choisie sur ce même jeu de 20 questions, écrit "
               "par l'équipe qui connaît la documentation ; les scores sont donc optimistes.", "", "## Questions manquées (hors des 3 premiers)", ""]
    if retenu["echecs"]:
        lignes += [f"- **{c}** {q} : rang {r or '> 5'} ; premier passage : `{p}`" for c, q, r, p in retenu["echecs"]]
    else:
        lignes.append("Aucune.")
    (RACINE / "evaluation" / "RESULTATS_RAG.md").write_text("\n".join(lignes) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
