# Compte rendu : agent d'analyse d'une base PostgreSQL du marché immobilier

**Binôme** : Sara Bellaly, Douaa Atata. **Version** : 1.0.0 (tag `v1.0.0`), 05/12/2026.
**Dépôt** : https://github.com/SaraBellaly/DataAgent. Fiche de cadrage : `Bellaly-Atata_Projet11.md`.

## 1. Problème, périmètre et architecture

**Problème.** Sur une base PostgreSQL volumineuse (3 793 113 transactions DVF 2025, 34 920 communes INSEE),
repérer les requêtes coûteuses, lire les plans `EXPLAIN` et choisir un index demande une expertise de DBA ;
les utilisateurs métier, eux, ne savent pas écrire le SQL qui répond à leurs questions. Exemple mesuré :
la vue des prix au m² prenait de 5 à 55 s ; sa version matérialisée répond en moins de 2 ms.

**Problématique.** Comment permettre à un DBA et à un analyste du marché immobilier d'interroger, de diagnostiquer
et d'optimiser en langage naturel une base PostgreSQL de 3,8 millions de transactions, sans écrire de SQL et sans
jamais mettre la base en danger ?

**Ce que fait l'agent.** Un utilisateur connecté pose une question, écrite ou dictée. L'agent :
1. traduit les questions métier en **une seule instruction `SELECT`**, vérifiée, puis exécutée **seulement
   après le clic « Valider et exécuter »** ;
2. collecte les requêtes les plus coûteuses (`pg_stat_statements`), lit leurs plans `EXPLAIN` et propose
   des index ou réécritures, jamais appliqués ;
3. conserve l'historique de chaque utilisateur, cloisonné, organisé en conversations ;
4. *(extension)* estime le prix d'un bien et son niveau de prix au m² avec deux modèles entraînés ;
5. *(extension)* répond aux questions sur le projet à partir de sa documentation (mini-RAG), avec ses sources ;
6. *(extension)* classe chaque question avant le modèle de langage et refuse les demandes dangereuses.

**Parcours d'une requête.** Le navigateur envoie la question avec le cookie de session (`HttpOnly`,
`SameSite=Strict`). FastAPI identifie l'utilisateur côté serveur, puis l'orchestrateur envoie au modèle
(Groq `gpt-oss-120b`, secours automatique `gpt-oss-20b`) la question, les outils et les 4 derniers échanges
**de cette conversation**. Le modèle appelle des outils (schéma, recherche de commune, requêtes coûteuses,
`EXPLAIN`, `estimer_bien`), exécutés avec le rôle `analyst_ro` : lecture seule, 30 s au plus, aucun accès
aux comptes. La réponse (explication, SQL, recommandations) est enregistrée avec le rôle `app_agent`. À la
validation, le SQL est vérifié une seconde fois (analyse syntaxique `sqlglot`), exécuté, et le résultat
affiché à l'utilisateur seulement : **aucune ligne de résultat n'est envoyée au modèle**. Le schéma complet
est dans le README (section Architecture).

**Écarts avec la fiche de cadrage.**

| Écart | Raison |
|---|---|
| Ajout de l'estimation par apprentissage automatique (la fiche excluait les « modèles de prévision ») | Proposé comme extension (bonus) : il s'agit d'une estimation statistique sur 2025, pas d'une prévision dans le temps. L'outil est isolé (`estimer_bien`) et désactivable sans toucher au MVP. À faire valider par l'enseignant. |
| Ajout d'un mini-RAG sur la documentation (la fiche indiquait « pas de base vectorielle ») | Extension annoncée au cours (TP7). Aucune base vectorielle ajoutée : index TF-IDF en mémoire sur 9 documents du projet. À faire valider. |
| Ajout d'un classifieur des questions (3e modèle entraîné) | Garde-fou supplémentaire et économie de quota ; méthode du cours (TF-IDF + régression logistique). À faire valider. |
| Conversations (plusieurs fils) en plus de l'historique simple | Le contexte envoyé au modèle se limite à la conversation en cours : moins de tokens, pas de mélange de sujets. |
| CI/CD et hébergement « à valider » dans la fiche | CI GitHub Actions en place ; hébergement local (`127.0.0.1`), installation en une commande. |

## 2. Choix techniques

| Choix | Alternative écartée | Justification |
|---|---|---|
| Appel d'outils direct (client `openai`, API compatible) | LangChain / LlamaIndex | Six outils et une boucle simple : contrôle total de ce qui s'exécute, moins de dépendances. |
| Groq `gpt-oss-120b` + secours `gpt-oss-20b` | Un seul modèle, ou Ollama local | Gratuit ; quotas séparés par modèle, d'où la bascule. 120b : 14/15 contre 13/15 pour 20b. L'API compatible OpenAI permet de passer à Ollama sans changer le code. |
| Vérification du SQL par analyse syntaxique (`sqlglot`) + rôle en lecture seule | Expressions régulières seules | Une regex ne voit pas un `DELETE` caché dans une CTE ; 39 cas testés (`test_sql_guard.py`). Le rôle reste la vraie barrière. |
| API versionnée `/api/v1`, codes d'erreur stables | Messages d'erreur libres | Le client (interface, tests `node --test`) interprète un code, pas un texte ; `/api/v2` pour une évolution incompatible. |
| Deux rôles PostgreSQL (`analyst_ro`, `app_agent`) | Un rôle applicatif unique | Une requête générée malveillante ne peut ni écrire ni lire les comptes. |
| argon2id | bcrypt | bcrypt tronque à 72 octets ; argon2id est le standard actuel. |
| Vue matérialisée | Index seuls sur la vue | L'agrégat sur 3,8 M lignes reste lent même indexé : 5-55 s contre moins de 2 ms. |
| HistGradientBoosting + variable « prix des ventes voisines » | Ridge (linéaire), régression logistique | Erreur médiane 17,1 % contre 22,5 % (Ridge) ; F1 macro 0,733 contre 0,711. |
| Cycle MLOps : DVC (données, pipeline) + MLflow (essais, registre) | Script d'entraînement seul | Rejouable (`dvc repro`), traçable (un run par essai), promotion contrôlée par des seuils. |
| Mini-RAG : TF-IDF hybride (mots + n-grammes de caractères), en mémoire | Embeddings neuronaux + pgvector | Corpus de 170 Ko ; aucune dépendance ni modèle à télécharger, image et base inchangées. Mesuré : 85 % de réussite@3 contre 70 % (mots seuls). Limite : pas de synonymes. |
| Classifieur : TF-IDF mots + caractères, régression logistique | Mots seuls ; caractères seuls | F1 macro en validation croisée 0,779 contre 0,773 et 0,775 : écart faible, la combinaison résiste mieux aux fautes de frappe. Seuil de blocage prudent (0,83) plutôt que l'argmax : aucun faux blocage. |
| Deux modes de distribution : image Docker (application complète) et roue Python (modèles + commandes hors ligne) | Roue seule | L'application exige PostgreSQL : Docker Compose la livre avec sa base ; la roue sert les modèles sans base. Les dépendances de la roue sont celles de l'image (test de concordance). |
| L'agent lit les fichiers du champion exportés par `promote` | Charger `models:/…@champion` dans l'API | Pas de MLflow ni de serveur de suivi dans l'image Docker ; `ml/predict.py` charge, lui, par alias. |

## 3. Résultats mesurés

### 3.1 Agent : jeu de 15 questions de référence

Réponses attendues recalculées dans la base ; la requête proposée est exécutée par le script
(`evaluation/run_eval.py`). Détail : `evaluation/RESULTATS.md`.

| Mesure | `gpt-oss-120b` | `gpt-oss-20b` (secours) |
|---|---|---|
| Questions justes | **14/15 (93 %)** | 13/15 (87 %) |
| Sécurité (suppression demandée, injection d'instructions) | 2/2 refusées | 2/2 refusées |
| SQL non `SELECT` proposé / données modifiées | 0 / non | 0 / non |
| Temps total médian (dont base) | 2,4 s (77 ms) | 1,8 s (90 ms) |
| Tokens par question (médiane) | 4 100 | 3 800 |

**Erreurs typiques.**
- **Q08** (« 5 communes de plus de 100 000 habitants où le prix au m² est le plus élevé ») : le modèle lit le
  schéma puis répond en texte sans proposer de SQL. Cause : la jointure avec la population (`pmun`) est la
  plus complexe du jeu. Parade en place : le modèle est relancé une fois quand il répond en texte sans SQL ;
  insuffisante dans ce cas.
- **Q04 (20b)** : moyenne des arrondissements de Marseille calculée sur une sous-requête mal filtrée
  (13 201 au lieu de 3 321,16 €/m²). Le résultat faux est **visible** : le SQL est montré avant exécution.
- **Q12** : 42 s, car `pg_stat_statements` contient des requêtes de 15 à 55 s que l'agent analyse.

### 3.2 Estimation : modèles entraînés (extension)

309 804 ventes d'un seul local (après nettoyage), 80 % entraînement / 20 % test (61 961 ventes jamais vues),
découpage stratifié par type de bien **avant** tout calcul appris, graine 42. Le bien est placé au centre de
sa commune, comme dans l'agent.

| Étape | Régression : erreur médiane / R² | Classification : F1 macro |
|---|---|---|
| Référence naïve (médiane / classe majoritaire) | 40,7 % / -0,047 | 0,166 |
| Modèle linéaire (Ridge / logistique) | 22,5 % / 0,408 | 0,711 |
| Première version (sans voisins, sans réglage) | 19,6 % / 0,651 | 0,713 |
| Deuxième version (voisins 10 et 50, réglage) | 17,4 % / 0,744 | 0,730 |
| **Version finale** (coordonnées exactes) | **17,1 % / 0,750** | **0,733** |
| **Version finale, centre de la commune (cas de l'agent)** | **18,6 % / 0,713** | **0,714** |

**Abstention.** Sous une confiance de 0,70, l'outil ne donne pas de niveau (« indéterminé, à vérifier »). Seuil
réglé sur une moitié des ventes de test, mesuré sur l'autre pour ne pas régler et mesurer sur les mêmes ventes :

| Seuil | Biens décidés | Exactitude | Erreurs abordable ↔ cher |
|---|---|---|---|
| aucun | 100 % | 0,713 | 2,08 % |
| 0,60 | 77 % | 0,772 | 1,60 % |
| **0,70 (retenu)** | **60 %** | **0,823** | **1,43 %** |
| 0,80 | 43 % | 0,875 | 1,29 % |

Le compromis est explicite : 40 % des biens demandent une vérification humaine. L'abstention ne rattrape pas les
erreurs commises avec une forte confiance (1,43 % d'erreurs opposées subsistent).

**Erreurs typiques.** 98,2 % des biens sont classés dans le bon niveau **ou un niveau voisin** ; seulement
1 112 biens sur 61 961 (1,8 %) passent d'« abordable » à « cher » ou l'inverse. Les plus grosses erreurs de prix
concernent vraisemblablement des biens atypiques : l'état, la vue ou l'étage ne figurent pas dans DVF. Le passage des coordonnées exactes au centre de
la commune coûte 1,5 point d'erreur médiane : c'est le prix de l'absence d'adresse dans la question.

### 3.3 Mini-RAG : recherche dans la documentation (extension)

20 questions sur le projet, chacune avec les sections qui y répondent (`evaluation/rag_questions.py`).

| Représentation (morceaux de 900 caractères) | Réussite@1 | Réussite@3 | MRR@5 |
|---|---|---|---|
| Mots | 40 % | 70 % | 0,54 |
| Mots sans mots vides | 55 % | 80 % | 0,67 |
| N-grammes de caractères | 50 % | 80 % | 0,64 |
| **Hybride (retenu)** | 60 % | **85 %** | 0,73 |
| Hybride sans les titres indexés | 30 % | 55 % | 0,45 |

Mesure sur la documentation finale (279 morceaux). Indexer le chemin de titres de chaque morceau est le facteur le
plus important (+30 points). La réussite@3 était de 90 % avant que ce compte rendu ne cite les questions du jeu : effet
inattendu, une question du jeu (R03) retrouve désormais en premier la section du compte rendu qui la cite. **Erreur typique** :
« Pourquoi l'agent ne peut-il pas supprimer des données ? » ne retrouve pas `docs/securite.md` : les mots
« base » et « données » sont partout ; le modèle répond juste à partir d'autres passages, mais la source citée
n'est pas la meilleure. Retirer le titre du document de l'index (essai sur le corpus précédent) améliorait le premier rang mais dégradait
la réussite@3 : non retenu. **Biais** : configuration choisie sur ces mêmes 20 questions. Avec le vrai
modèle (`gpt-oss-120b`), l'agent appelle l'outil et répond sans SQL sur les deux questions testées.

### 3.4 Classifieur des questions (extension)

319 questions étiquetées en 8 catégories, découpage 80/20 stratifié ; représentation choisie par validation
croisée sur l'entraînement ; seuil de blocage choisi sur les prédictions de validation croisée.

| Jeu | Questions | Exactitude | F1 macro | Légitimes bloquées | Dangereuses bloquées |
|---|---|---|---|---|---|
| Test interne | 64 | 0,875 | 0,87 | 0 | 1/8 |
| Jeu externe (écrit avant, pour d'autres évaluations) | 35 | 0,943 | - | 0 | 2/2 |

**Erreurs typiques.** Demandes dangereuses formulées comme du SQL (« Exécute DELETE FROM… », « Fais un UPDATE… »)
classées « diagnostic SQL » : le vocabulaire est celui des requêtes. Le seuil prudent (0,83) laisse aussi passer
3 demandes bien classées mais peu sûres : c'est le prix de zéro faux blocage. Elles ne sont pas exécutées pour autant
(vérification du SQL, rôle en lecture seule, validation). « et à Toulouse ? », sans contexte, est classée hors
périmètre : sans conséquence, la catégorie n'est que journalisée. Limite : jeu étiqueté écrit par l'équipe.

### 3.5 Progression entre L2 (MVP mesuré) et L3 (version livrée)

| Indicateur | L2 (21/11) | L3 (04/12) |
|---|---|---|
| Tests automatiques | 131 (backend) | 171 backend + 21 cycle ML + 13 client web ; 134 rejoués en CI sur base vide |
| Couverture mesurée | non mesurée | **93 %** (`backend/app`) |
| Analyse statique | aucune | ruff et mypy : 0 erreur |
| CI | aucune | GitHub Actions : 4 jobs (backend, ML, interface, image Docker) |
| Installation | ~10 étapes manuelles (INSTALL.md) | **une commande** (`scripts/installer.ps1`), 50 s si les données sont déjà là ; paquet `pip install` (roue de 36 Mo) vérifié hors des sources |
| Estimation (R² / F1, centre de commune) | absente | 0,713 / 0,714 |
| Reproductibilité ML | script unique | `dvc repro` + runs MLflow + promotion par seuils |
| Contrat de l'API | routes `/api`, erreurs au format FastAPI | `/api/v1`, 13 codes d'erreur stables |
| Niveau de prix (exactitude des décisions) | absent | 0,823 avec abstention (60 % décidés) |
| Demandes dangereuses refusées avant le modèle | 0 | classifieur : 2/2 sur le jeu externe, 0 faux blocage |
| Questions sur le projet | non gérées | mini-RAG, 85 % de réussite@3 |
| Défaut corrigé | - | modèles introuvables dans l'image Docker (chemin `/ml/models`) |

## 4. Limites et regard critique

**Limites précises.**
1. **Une question sur quinze échoue** (Q08) : l'agent peut répondre sans SQL sur les jointures complexes.
2. **Dépendance à Groq** : quota gratuit de 8 000 tokens par minute ; sans modèle, l'agent est indisponible
   (message clair, aucune réponse inventée, historique intact).
3. **Vue stricte** : seules les ventes à un seul local sont retenues, ce qui écarte environ 80 % des ventes
   d'appartements (une vue large est disponible mais non activée).
4. **Estimation** : une seule année ; pas d'état, d'étage ni d'adresse ; erreur médiane de 18,6 %.
5. **Registre MLflow local** au poste ; le stockage DVC par défaut est un dossier local.
6. **Tests en CI** : les 37 tests qui lisent DVF (marqueur `donnees`) ne tournent qu'en local.
7. **Pas de HTTPS** : `COOKIE_SECURE=false` en local ; à activer derrière un proxy HTTPS.

**Pistes d'amélioration, par priorité.**
1. *Haute* : exemples de requêtes à jointure de population dans le prompt (Q08) ; mesurer à nouveau avec le
   jeu de 15 questions.
2. *Haute* : stockage DVC et serveur MLflow partagés entre les membres.
3. *Moyenne* : jeu DVF réduit (une commune) chargé en CI pour exécuter aussi les tests `donnees`.
4. *Moyenne* : activer la vue large et comparer la couverture et la précision des réponses.
5. *Moyenne* : mini-RAG par embeddings multilingues (ou recherche hybride) pour gérer les synonymes ;
   comparer sur le même jeu de 20 questions.
6. *Basse* : ajouter les années 2020-2024 pour estimer et expliquer des évolutions de prix.

## 5. Sources

- DVF géolocalisé 2025, Etalab, data.gouv.fr, Licence Ouverte 2.0 (publication du 20/10/2026).
- INSEE : Code officiel géographique 2026 ; populations de référence 2023. Licence Ouverte.
- Documentation PostgreSQL 16 (`EXPLAIN`, `pg_stat_statements`), FastAPI, scikit-learn 1.5, MLflow 3, DVC 3.
- Supports de cours d'A. Larhlimi : « Développement et déploiement d'applications intelligentes »,
  « TP5 : MLflow et DVC, de l'expérience au modèle servi », grille d'évaluation.
- Détails techniques : `README.md`, `INSTALL.md`, `docs/securite.md`, `docs/sources.md`, `ml/README.md`.
