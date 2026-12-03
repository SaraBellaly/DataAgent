"""
Mini-RAG sur la documentation : découpage, recherche, seuil de qualité et passage par l'agent.
Les tests de découpage et de recherche n'utilisent ni la base ni le modèle.
"""
import itertools
import json
import sys
from pathlib import Path

import pytest

from app.agent import documentation as doc
from tests.test_agent_flow import FakeLLM, call, use_llm, user  # fixtures partagées avec le parcours de l'agent

RACINE = Path(__file__).resolve().parents[2]

MARKDOWN = """# Guide

Introduction du guide.

## Installation

Étape un : cloner le dépôt.

```bash
# ceci est un commentaire, pas un titre
git clone depot
```

## Sécurité

### Rôles

Le rôle analyst_ro est en lecture seule.
"""


def test_decoupage_par_section_avec_chemin_de_titres():
    morceaux = doc.decouper(MARKDOWN, "guide.md")
    chemins = [m.titres for m in morceaux]
    assert ("Guide", "Installation") in chemins
    assert ("Guide", "Sécurité", "Rôles") in chemins
    # Un « # » dans un bloc de code n'ouvre pas de section, et le bloc reste entier
    installation = next(m for m in morceaux if m.titres == ("Guide", "Installation"))
    assert "# ceci est un commentaire" in installation.texte and "git clone depot" in installation.texte
    assert installation.reference == "guide.md › Guide › Installation"


def test_section_longue_recoupee_avec_chevauchement():
    paragraphes = [f"Paragraphe {i} : " + "mot " * 40 for i in range(12)]
    morceaux = doc.decouper("## Long\n\n" + "\n\n".join(paragraphes), "long.md", taille=600)
    assert len(morceaux) > 2
    assert all(len(m.texte) <= 600 * 1.6 for m in morceaux)
    # Chevauchement : le dernier paragraphe d'un morceau ouvre le suivant
    for avant, apres in itertools.pairwise(morceaux):
        assert apres.texte.startswith(avant.texte.split("\n\n")[-1])


def test_tableau_trop_long_recoupe_en_gardant_son_entete():
    tableau = "| a | b |\n" + "\n".join(f"| ligne {i} | " + "x" * 60 + " |" for i in range(60))
    morceaux = doc.decouper("## Tableau\n\n" + tableau, "t.md", taille=500)
    assert len(morceaux) > 3
    assert all(m.texte.startswith("| a | b |") for m in morceaux)


def test_corpus_complet_indexe():
    morceaux = doc.charger_corpus()
    assert {m.source for m in morceaux} == set(doc.DOCUMENTS)
    assert max(len(m.texte) for m in morceaux) < 2000


@pytest.mark.parametrize(("question", "source", "titre"), [
    ("Que faire si le port 5433 est déjà utilisé ?", "INSTALL.md", "Le port 5433"),
    ("Pourquoi le droit pg_read_server_files est-il sensible ?", "docs/securite.md", "pg_read_server_files"),
    ("Pourquoi le droit de créer des tables temporaires a-t-il été retiré ?", "docs/securite.md", "temporaires"),
])
def test_recherche_retrouve_la_bonne_section(question, source, titre):
    resultats = doc.search_documentation(question)
    assert any(r["source"].startswith(source) and titre in r["source"] for r in resultats), resultats
    assert len(resultats) <= doc.K_DEFAUT
    assert all(len(r["extrait"]) <= doc.EXTRAIT_MAX + 4 for r in resultats)


def test_resultat_tient_dans_la_limite_d_un_outil():
    from app.core.config import settings

    texte = json.dumps(doc.search_documentation("Comment installer et configurer le projet ?"), ensure_ascii=False)
    assert len(texte) <= settings.agent_max_tool_chars


def test_question_vide_ou_sans_rapport():
    assert doc.search_documentation("") == []
    assert doc.search_documentation("zzqx wvvb kkjh") == []


def test_qualite_de_la_recherche_sur_le_jeu_de_reference():
    """Non-régression : au moins 80 % des 20 questions retrouvent une section attendue parmi 3 passages."""
    sys.path.insert(0, str(RACINE / "evaluation"))
    from rag_eval import evaluer

    resultats = evaluer(doc.index())
    assert resultats["h3"] >= 0.8, resultats["echecs"]


def test_agent_cite_la_documentation(user, use_llm):
    """L'agent appelle chercher_documentation ; les passages et leur source sont renvoyés au modèle."""
    fake = use_llm(FakeLLM(
        {"tool_calls": [call("chercher_documentation", question="droit pg_read_server_files sensible")]},
        {"tool_calls": [call("repondre", explication="Il permet de lire tout fichier du serveur.",
                             sql_propose="", recommandations=[])]},
    ))
    r = user.post("/api/agent/questions", json={"question": "Pourquoi pg_read_server_files est-il sensible ?"})
    assert r.status_code == 200, r.text
    assert r.json()["etapes"] == ["chercher_documentation", "repondre"]
    assert r.json()["sql_propose"] in (None, "")
    # Sources ajoutées par l'application, d'après les passages réellement retrouvés
    assert "Sources (documentation du projet) : docs/securite.md" in r.json()["explication"]
    outil = next(m for m in fake.received[1] if m["role"] == "tool")
    assert "docs/securite.md" in outil["content"] and "pg_read_server_files" in outil["content"]
