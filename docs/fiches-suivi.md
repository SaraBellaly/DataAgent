# Fiches de suivi

Une fiche par semaine (grille : F1 livrable démontré, F2 fiche tenue et honnête, F3 contribution par membre).
Les lignes « Commits » sont tirées de `git log` ; les cases **[à compléter]** ne peuvent être remplies que par
l'équipe (blocages vécus, temps passé, répartition réelle). La contribution déclarée doit rester cohérente
avec les commits et les pull requests : c'est ce que vérifie le critère F3.

Membres : **Sara Bellaly** (commits sous « Sara Bellaly » et « sarah »), **Douaa Atata** (« ATATADOUAA »).

---

## Semaine 1 (13/11 au 19/11) : L1, cadrage et squelette qui tourne

**Livrable démontré** : base PostgreSQL chargée (3 793 113 lignes DVF, 34 920 communes), vérification
(38 contrôles), vue des prix au m² puis vue matérialisée ; API FastAPI démarrée (`/health`) ; authentification ;
premier agent SQL en lecture seule.

| Date | Commit | Auteur | Contenu |
|---|---|---|---|
| 14/11 | `8d2504b` | Sara | Infrastructure PostgreSQL, chargement DVF/INSEE |
| 14/11 | `a5fb70a` | Sara | Vérification, vue des prix au m², README |
| 14/11 | `02bfcb4` | Sara | INSTALL.md, sources, maquette de cadrage |
| 18/11 | `1481560` | Douaa | Squelette FastAPI, health checks (8 tests) |
| 19/11 | `e870d6a` | Douaa | Bloc 1 : vue matérialisée, rôle `app_agent`, schéma `app` |
| 19/11 | `f9a0597` | Sara | Bloc 2 : authentification, sessions, historique |
| 19/11 | `15dc3d7` | Douaa | Bloc 3 : agent d'analyse SQL (Groq, lecture seule) |

| Membre | Contribution | Temps passé |
|---|---|---|
| Sara Bellaly | Données, chargement, vérification, documentation d'installation, authentification | [à compléter] |
| Douaa Atata | Squelette FastAPI, schéma `app`, vue matérialisée, premier agent SQL | [à compléter] |

**Écarts avec le prévu** : l'agent a commencé dès la semaine 1 (prévu à partir du 21/11).
**Blocages** : redémarrage de PostgreSQL le 13/11 (processus orphelin), corrigé par `init: true`
(`docs/securite.md`). [à compléter : autres blocages]

---

## Semaine 2 (20/11 au 26/11) : L2, MVP mesuré

**Livrable démontré** : interface React complète (conversation, résultats, historique, voix, mascotte 3D),
modèle de secours automatique, **évaluation sur 15 questions : 14/15 (93 %) avec `gpt-oss-120b`, 13/15 avec
`gpt-oss-20b`, 100 % de sécurité**.

| Date | Commit | Auteur | Contenu |
|---|---|---|---|
| 20/11 | `ccb22bc` | Sara | Bloc 4 (1/2) : backend de l'interface, voix, modèle de secours |
| 20/11 | `8efab37` | Douaa | Bloc 4 (2/2) : interface React, mascotte 3D, voix |
| 21/11 | `b5c8a36` | Sara | Bloc 5 : évaluation de l'agent, rappel du modèle |
| 21/11 | `ba4830a` | Douaa | Bloc 6 : vue matérialisée sans suppression, mise à jour de la fiche |

| Membre | Contribution | Temps passé |
|---|---|---|
| Sara Bellaly | API de l'interface, voix, bascule de modèle, jeu d'évaluation et rapport | [à compléter] |
| Douaa Atata | Interface React et mascotte 3D, rafraîchissement de la vue, fiche de cadrage | [à compléter] |

**Écarts** : interface en React (et non pages HTML servies par FastAPI, comme envisagé au départ) pour les
résultats en graphique et la voix.
**Blocages** : quota gratuit de Groq (8 000 tokens par minute), d'où la bascule automatique sur `gpt-oss-20b`.
[à compléter]

---

## Semaine 3 (27/11 au 04/12) : L3, version déployée, évaluée, soutenue

**Livrable démontré** : clone sur machine vierge puis `scripts/installer.ps1` (une commande) ; image Docker
unique ; CI GitHub Actions au vert ; estimation par apprentissage automatique avec cycle MLOps (DVC, MLflow,
alias `champion`) ; couverture 93 % ; compte rendu.

| Date | Branche / pull request | Auteur | Contenu |
|---|---|---|---|
| 03/12 | `feat/estimation-ml` | Douaa | Bloc 7 : modèles d'estimation et outil `estimer_bien` |
| 03/12 | `ci/qualite` | Douaa | ruff, mypy, couverture, CI, chemin des modèles dans l'image |
| 03/12 | `mlops/dvc-mlflow` | Douaa | DVC, MLflow, promotion, MLproject, tests du cycle ML |
| 03/12 | `docs/livrables` | Douaa | Installation en une commande, vérification du livrable, compte rendu, fiches |
| 03/12 | `feat/mini-rag` | Douaa | Mini-RAG sur la documentation, évaluation de la recherche |
| 05/12 | `feat/cours-complements` | Douaa | API `/api/v1` et codes d'erreur, tests du client web, abstention |
| 05/12 | `feat/classifieur-questions` | Douaa | Classifieur des questions (3e modèle), refus avant le modèle |
| 05/12 | `feat/paquet` | Douaa | Paquet installable (roue), commande `dataagent`, vérification hors des sources |
| [à compléter] | revues des pull requests | Sara | [à compléter : relecture et validation de chaque PR] |

| Membre | Contribution | Temps passé |
|---|---|---|
| Sara Bellaly | [à compléter : relecture des PR, diapositives, préparation de la démonstration…] | [à compléter] |
| Douaa Atata | Estimation ML, MLOps, qualité et CI, installation, documentation | [à compléter] |

**Écarts** : l'estimation ML ajoute un outil hors du périmètre initial (« modèles de prévision » exclus dans la
fiche) : présentée comme extension, à faire valider par l'enseignant.
**Blocages** : [à compléter]

---

## Co-évaluation (confidentielle, à remettre séparément)

Chaque membre répartit 100 points entre ses coéquipiers ; ce tableau n'est **pas** à remplir dans le dépôt.
