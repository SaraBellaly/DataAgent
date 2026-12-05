# Journal des changements

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) ; versions selon
[SemVer](https://semver.org/lang/fr/). Chaque version publiée correspond à un tag Git (`git tag v1.0.0`).

## [1.0.0] - 2026-12-05

Version remise pour l'évaluation (L3 : version déployée, évaluée, soutenue).

### Ajouté
- **Estimation par apprentissage automatique** (Bloc 7) : outil `estimer_bien` de l'agent, avec deux modèles
  entraînés sur 309 804 ventes DVF 2025 : prix d'un bien (régression, R² 0,713, erreur médiane 18,6 %) et
  niveau de prix au m² (classification abordable / moyen / cher, F1 macro 0,714), mesurés avec le bien au
  centre de sa commune, comme dans l'agent.
- **Cycle MLOps** : pipeline DVC `prepare → train → promote → predict` (`dvc.yaml`, `params.yaml`,
  `dvc.lock`), données brutes suivies par DVC, essais journalisés dans MLflow, registre de modèles avec alias
  `champion` et règles de promotion (seuils et comparaison au champion), MLflow Projects (`MLproject`).
- **Qualité** : ruff, mypy, couverture mesurée (93 % sur `backend/app`), configuration dans `pyproject.toml`.
- **Intégration continue** (GitHub Actions) : ruff, mypy, pytest sur une base PostgreSQL de test avec
  couverture minimale de 80 %, tests du cycle ML, lint et build de l'interface, construction de l'image Docker.
- **Installation en une commande** : `scripts/installer.ps1` (configuration, téléchargement des données, base,
  chargement, application).
- Journalisation côté serveur des exécutions validées et des requêtes refusées.
- **Mini-RAG sur la documentation** : outil `chercher_documentation` (découpage par sections avec
  chevauchement, TF-IDF hybride, similarité cosinus, sources ajoutées par l'application) ; recherche évaluée sur
  20 questions : 85 % de réussite@3 (`evaluation/RESULTATS_RAG.md`).
- **Contrat versionné `/api/v1`** : format d'erreur unique `{"erreur": {code, message, champs}}` et codes stables ;
  anciennes adresses `/api/...` conservées. Interface passée sur `/api/v1`.
- **Tests du client web** (`node --test`, 13 tests) : réponses, codes d'erreur, session expirée, API injoignable.
- **Abstention de l'estimation** : niveau « indéterminé » sous une confiance de 0,70 (60 % de biens décidés, exactitude
  0,823 contre 0,713), étape DVC `abstention` ; CI déclenchée sur toutes les branches.
- **Classifieur des questions** (3e modèle entraîné) : 8 catégories, TF-IDF mots + caractères et régression
  logistique ; refus des demandes dangereuses avant l'appel au modèle de langage ; F1 macro 0,87 (test interne),
  exactitude 0,943 sur un jeu externe, aucune question légitime bloquée ; étape DVC, run MLflow, alias champion.
- **Paquet Python installable** (`pyproject.toml`, roue `dataagent-1.0.0`) : modèles et documentation embarqués,
  commandes `dataagent` (classer, estimer, documentation, hors ligne) et `dataagent-serveur` ; vérifié hors des
  sources par `scripts/construire_paquet.py` (18 contrôles) et par la CI.
- Compte rendu, fiches de suivi et schéma d'architecture à jour (`docs/`).

### Corrigé
- L'image Docker cherchait les modèles dans `/ml/models` au lieu de `/app/ml/models` : l'outil
  `estimer_bien` échouait dans le conteneur (variable `ML_MODELS_DIR`).
- Réponses de la base vides (`fetchone()` sans ligne) signalées par une erreur explicite (relevé par mypy).

## [0.6.0] - 2026-11-21
- Bloc 6 : vue matérialisée rafraîchie sans suppression, mise à jour de la fiche de cadrage.
- Bloc 5 : évaluation de l'agent sur 15 questions de référence (14/15 avec `gpt-oss-120b`, 13/15 avec
  `gpt-oss-20b`), rappel du modèle quand il répond en texte.

## [0.4.0] - 2026-11-20
- Bloc 4 : interface React (conversation, résultats en tableau et graphique, mascotte 3D), dictée vocale
  (Whisper), modèle de secours automatique quand le quota du modèle principal est épuisé.

## [0.3.0] - 2026-11-19
- Bloc 3 : agent d'analyse SQL (Groq `gpt-oss-120b`), outils en lecture seule, vérification du SQL par
  analyse syntaxique, exécution seulement après validation de l'utilisateur.
- Bloc 2 : authentification (argon2id, session `HttpOnly`/`SameSite`, blocage après 5 échecs), historique
  personnel cloisonné.
- Bloc 1 : vue matérialisée, rôle `app_agent`, schéma `app`.

## [0.1.0] - 2026-11-14
- Infrastructure PostgreSQL 16 (Docker Compose, `pg_stat_statements`), chargement DVF 2025 et INSEE,
  vérification, vue des prix au m², documentation d'installation.

[1.0.0]: https://github.com/SaraBellaly/DataAgent/releases/tag/v1.0.0
