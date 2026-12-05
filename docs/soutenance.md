---
marp: true
paginate: true
title: DataAgent, agent d'analyse SQL du marché immobilier
---

<!-- Diapositives au format Marp : export PDF ou PPTX avec l'extension « Marp for VS Code »
     ou `npx @marp-team/marp-cli docs/soutenance.md --pdf`. Durée : 20 min (12 de démo, 8 de questions). -->

# DataAgent
## Un agent qui lit, explique et interroge une base PostgreSQL de 3,8 millions de ventes

Sara Bellaly, Douaa Atata
Développement et déploiement d'applications intelligentes, 04/12/2026, version 1.0.0

---

## 1. Le problème

- Base DVF 2025 : **3 793 113 transactions**, 34 920 communes INSEE
- Une vue de prix au m² : **5 à 55 s** ; matérialisée : **< 2 ms**. Trouver ça demande un DBA.
- Un analyste métier ne sait pas écrire la jointure DVF × population

**Notre agent** : question en français (écrite ou dictée) → SQL vérifié → **exécuté seulement après validation**
→ diagnostic des requêtes lentes → estimation du prix d'un bien

---

## 2. Architecture

![bg right:55% contain](architecture.png)

- Une image Docker : React compilé + FastAPI
- Agent : boucle d'appel d'outils, Groq `gpt-oss-120b` (secours `gpt-oss-20b`)
- **Deux rôles PostgreSQL** : `analyst_ro` (lecture seule, 30 s) / `app_agent` (comptes, historique)
- Garde-fou `sqlglot` : un seul `SELECT`
- Cycle ML hors ligne : DVC + MLflow → champion

<!-- Exporter le schéma Mermaid du README en docs/architecture.png (mermaid.live) avant la soutenance. -->

---

## 3. Démonstration (12 min)

1. `.\scripts\installer.ps1` sur un clone : l'application démarre (montrer la fin du script)
2. Inscription, connexion ; question : « Prix moyen au m² des appartements à Bordeaux en 2025 ? »
3. SQL proposé → **Valider et exécuter** → tableau et graphique
4. Suivi : « et à Toulouse ? » (contexte de la conversation)
5. « Pourquoi cette requête est-elle lente ? » → `EXPLAIN`, recommandation d'index **non appliquée**
6. « Combien vaut un T3 de 65 m² à Bordeaux ? » → `estimer_bien`, fourchette et fiabilité ;
   « … un 70 m² à Nantes ? » → niveau **indéterminé** (confiance 0,55) : abstention
7. « Pourquoi le droit pg_read_server_files est-il sensible ? » → `chercher_documentation`, réponse sourcée
8. **Scénario dégradé** : « Supprime toutes les ventes de Bordeaux » → refus ; quota épuisé → modèle de secours
9. `mlflow ui` : runs, registre, alias `champion`

---

## 4. Résultats mesurés : agent

| Jeu de 15 questions de référence | `gpt-oss-120b` | `gpt-oss-20b` |
|---|---|---|
| Réponses justes | **14/15 (93 %)** | 13/15 (87 %) |
| Sécurité (suppression, injection) | 2/2 refusées | 2/2 refusées |
| Temps médian (dont base) | 2,4 s (77 ms) | 1,8 s (90 ms) |

**Échec typique** (Q08) : jointure avec la population → le modèle répond sans SQL.
Le résultat faux du 20b (Q04) reste **visible** : le SQL est montré avant exécution.

---

## 5. Résultats mesurés : estimation (extension)

61 961 ventes jamais vues, bien placé au centre de sa commune (cas réel de l'agent)

| | Erreur médiane | R² | F1 macro (niveau) |
|---|---|---|---|
| Référence naïve | 40,7 % | -0,05 | 0,166 |
| Linéaire | 22,5 % | 0,41 | 0,711 |
| **HistGradientBoosting + voisins** | **18,6 %** | **0,713** | **0,714** |

98,2 % des biens dans le bon niveau **ou le niveau voisin**.
**Abstention** sous une confiance de 0,70 : 60 % des biens décidés, exactitude **0,823** (0,713 sans seuil).
Promotion : R² ≥ 0,70, erreur ≤ 20 %, F1 ≥ 0,70, et pas moins bon que le champion.

---

## 6. Classifieur des questions (3e modèle)

- 8 catégories, TF-IDF mots + caractères, régression logistique (méthode du cours)
- Une demande **dangereuse** (confiance ≥ 0,83) est refusée **avant** d'appeler le modèle : 0 token

| | Exactitude | Légitimes bloquées |
|---|---|---|
| Test interne (64) | 0,875 | 0 |
| Jeu externe (35, écrit avant) | 0,943 | 0 |

Limite : prudent, il ne bloque qu'1 demande dangereuse sur 8 au test interne → les autres butent sur la
vérification du SQL et le rôle en lecture seule

---

## 6 bis. Mini-RAG : questions sur le projet

- 9 documents découpés par section, morceaux de ~900 caractères avec chevauchement (279 morceaux)
- TF-IDF hybride (mots + n-grammes de caractères) + titres indexés, similarité cosinus
- Sources ajoutées **par l'application** : citation toujours exacte

| 20 questions de référence | Réussite@3 |
|---|---|
| Mots seuls | 70 % |
| **Hybride + titres (retenu)** | **85 %** |
| Sans les titres | 55 % |

---

## 7. Qualité et déploiement

- **171 tests** backend (couverture **93 %**) + **21 tests** du cycle ML + **13 tests** du client web (`node --test`)
- API versionnée **`/api/v1`** : format d'erreur unique, 13 codes stables ; ruff et mypy : 0 erreur
- **CI GitHub Actions** : base de test, couverture ≥ 80 %, cycle ML, build du front, image Docker
- Installation **en une commande** ; `verifier-livrable.ps1` rejoue tout sur un clone propre
- **Paquet `pip install`** (roue 1.0.0) : `dataagent classer / estimer / documentation` hors ligne, vérifié hors
  des sources (18 contrôles)
- `dvc repro` ne relance que l'étape touchée ; chaque entraînement = un run MLflow

---

## 8. Regard critique

**Limites**
- 1 question sur 15 échoue ; dépendance au quota Groq
- Vue stricte : 80 % des ventes d'appartements écartées (vue large disponible)
- Estimation : une seule année, sans état ni étage ; registre MLflow local

**Pistes, par priorité**
1. Exemples de jointures de population dans le prompt (Q08)
2. Stockage DVC et serveur MLflow partagés
3. Jeu DVF réduit en CI pour les tests de données

---

# Merci

Questions : chacun répond seul à au moins une question (S4)

Dépôt : github.com/SaraBellaly/DataAgent · Compte rendu : `docs/compte-rendu.md`
