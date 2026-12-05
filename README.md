# Agent de gestion de base de données : marché immobilier français

[![CI](https://github.com/SaraBellaly/DataAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/SaraBellaly/DataAgent/actions/workflows/ci.yml)

Base PostgreSQL 16 destinée à un agent qui analyse les requêtes SQL : repérer les requêtes
coûteuses, lire leurs plans `EXPLAIN`, expliquer leur lenteur, proposer des index ou des
réécritures, et traduire des questions métier en SQL. **L'agent ne modifie jamais la structure de
la base sans validation humaine** : il se connecte avec un rôle en lecture seule (`analyst_ro`).

Données : deux sources publiques reliées par le code commune INSEE.

| Source | Contenu | Table | Volume |
|---|---|---|---|
| DVF géolocalisé (Etalab), 2025 | transactions immobilières | `immo.dvf_mutations` | 3 793 113 lignes, environ 1,6 Go |
| COG INSEE 2026 et populations de référence 2023 | communes et arrondissements municipaux, avec leur population | `immo.insee_communes` | 34 920 lignes |

**Phase 1 terminée** : infrastructure, schéma, chargement, vérification, vue de prix au m².  
**Phase 2 terminée** : optimisation des performances (vue matérialisée), identification des codes orphelins.  
**Phase 3, authentification terminée** : application FastAPI (`backend/`), inscription, connexion
par session de 8 h (cookie `HttpOnly` + `SameSite`), blocage après 5 échecs, historique personnel,
suppression du compte. Voir [backend/README.md](backend/README.md).  
**Phase 4 terminée** : agent SQL (outils en lecture seule, exécution après validation), interface React
et voix, estimation du prix d'un bien par apprentissage automatique (outil `estimer_bien`), cycle MLOps
(DVC, MLflow, promotion du champion), qualité et intégration continue. Version **1.0.0**
([CHANGELOG.md](CHANGELOG.md)).

## Sommaire

- [Démarrage rapide : une commande](#démarrage-rapide--une-commande)
- [Architecture](#architecture)
- [Arborescence](#arborescence)
- [Prérequis](#prérequis)
- [Installation](#installation)
- [Chargement des données](#chargement-des-données)
- [Vérification](#vérification)
- [Se connecter](#se-connecter)
- [Requêtes d'exemple](#requêtes-dexemple)
- [La vue v_prix_m2_commune et sa version matérialisée](#la-vue-v_prix_m2_commune-et-sa-version-matérialisée)
- [Codes orphelins](#codes-orphelins)
- [Estimation et cycle ML](#estimation-et-cycle-ml)
- [Classifieur des questions](#classifieur-des-questions)
- [Questions sur le projet : mini-RAG](#questions-sur-le-projet--mini-rag)
- [Paquet Python installable](#paquet-python-installable)
- [Qualité, tests et intégration continue](#qualité-tests-et-intégration-continue)
- [Sécurité](#sécurité)
- [Limites connues](#limites-connues)
- [Points ouverts](#points-ouverts)

## Démarrage rapide : une commande

Sur une machine vierge avec **Docker Desktop** démarré (Windows PowerShell 5.1+, ou `pwsh` sous macOS/Linux) :

```powershell
git clone https://github.com/SaraBellaly/DataAgent.git ; cd DataAgent
.\scripts\installer.ps1 -LlmApiKey gsk_votre_cle     # clé gratuite : https://console.groq.com
```

Le script enchaîne toutes les étapes décrites plus bas et dans [INSTALL.md](INSTALL.md) : `.env` avec des
mots de passe aléatoires, téléchargement des données publiques (environ 120 Mo), base et rôles, mot de passe
exigé pour les connexions locales, chargement (environ 5 min), vue matérialisée, puis construction et
lancement de l'application. Il est idempotent : relancé, il saute ce qui est déjà fait.
Application : **http://127.0.0.1:8000** (créer un compte, puis poser une question).

## Architecture

Schéma en image : [docs/architecture.svg](docs/architecture.svg).

```mermaid
flowchart LR
    U[Navigateur<br>texte ou voix] -->|HTTPS local, cookie de session| F
    subgraph APP[Conteneur backend : image Docker unique]
        F[FastAPI<br>interface React compilée + API] --> AU[Authentification<br>argon2id, sessions]
        F --> A[Orchestrateur de l'agent<br>boucle d'appel d'outils]
        A --> G[Garde-fou SQL<br>sqlglot : un seul SELECT]
        A --> T[Outils en lecture seule<br>schéma, communes, pg_stat_statements, EXPLAIN]
        A --> E[estimer_bien<br>modèles ML ml/models]
        A --> R[chercher_documentation<br>mini-RAG : morceaux + TF-IDF]
        F --> C[Classifieur des questions<br>refus avant le modèle si dangereuse]
    end
    A <-->|question, outils| L[Groq : gpt-oss-120b<br>secours gpt-oss-20b, Whisper]
    AU & A -->|rôle app_agent| H[(PostgreSQL : schéma app<br>comptes, sessions, historique)]
    T & E -->|rôle analyst_ro, lecture seule| D[(PostgreSQL : schéma immo<br>DVF 2025, INSEE, vue matérialisée)]
    F -->|exécution après clic « Valider »<br>analyst_ro| D
    subgraph MLOPS[Cycle ML hors ligne : ml/]
        P[prepare] --> TR[train] --> PR[promote] --> PD[predict]
        TR -. runs .-> M[(MLflow<br>suivi + registre)]
        PR -. alias champion .-> M
    end
    D --> P
    PR -->|fichiers du champion| E
```

**Parcours d'une question.** Le navigateur envoie la question (ou l'audio, transcrit par Whisper) avec le
cookie de session. FastAPI identifie l'utilisateur, puis l'orchestrateur envoie au modèle la question, la
liste des outils et les échanges récents **de cette conversation seulement**. Le modèle appelle des outils
(schéma, recherche de commune, requêtes coûteuses, `EXPLAIN`, `estimer_bien`, `chercher_documentation`) ; chaque appel s'exécute
avec le rôle `analyst_ro`, en lecture seule et limité à 30 s. La réponse finale (explication, SQL proposé,
recommandations) est enregistrée dans l'historique de l'utilisateur. Le SQL proposé n'est exécuté que
lorsque l'utilisateur clique sur « Valider et exécuter », après une nouvelle vérification.

## Arborescence

```
DataAgent/
├── data/raw/                  # fichiers bruts (non versionnés, cf. docs/sources.md)
├── docs/
│   ├── sources.md             # provenance des données, codes hors référentiel
│   ├── securite.md            # rôles, authentification, droits sensibles, incidents
│   ├── compte-rendu.md        # compte rendu du projet (choix, résultats mesurés, limites)
│   └── fiches-suivi.md        # fiches de suivi hebdomadaires et contribution par membre
├── scripts/
│   ├── installer.ps1          # installation complète en une commande
│   ├── ci-init-db.sh          # base de test vide pour la CI
│   ├── verifier-livrable.ps1  # clone propre + installation + contrôles (machine vierge simulée)
│   ├── _common.ps1            # fonctions partagées (lecture de .env, appel de psql dans le conteneur)
│   ├── init-db.ps1            # extension, rôles, schémas, tables, vues, schéma app (idempotent)
│   ├── load.ps1               # chargement des CSV (staging puis INSERT typé), option -DryRun
│   ├── create-mat-view.ps1    # crée la vue matérialisée v_prix_m2_commune_mat
│   ├── refresh-mat-view.ps1   # la rafraîchit après un nouveau chargement
│   └── verify.ps1             # compteurs, valeurs nulles, codes orphelins, droits des rôles
├── sql/
│   ├── 00_extensions.sql      # pg_stat_statements                       (postgres)
│   ├── 01_roles.sql           # rôles immo_admin, analyst_ro, app_agent ; schémas (postgres)
│   ├── 02_schema.sql          # tables et index                          (immo_admin)
│   ├── 03_views.sql           # vue v_prix_m2_commune                    (immo_admin)
│   ├── 04_materialized_view.sql  # vue matérialisée v_prix_m2_commune_mat (immo_admin)
│   ├── 05_view_alternative_coverage.sql  # vue large optionnelle, non créée par défaut
│   ├── 06_app_schema.sql      # tables app.users, sessions, historique   (immo_admin)
│   ├── verify.sql             # contrôles lancés par verify.ps1          (analyst_ro)
│   └── load/                  # tables de transit et scripts de chargement (immo_admin)
├── backend/                   # API FastAPI : authentification, agent, voix (cf. backend/README.md)
├── ml/                        # estimation : prepare, train, promote, predict, tests (cf. ml/README.md)
├── evaluation/                # jeu de 15 questions de référence et résultats de l'agent
├── .github/workflows/ci.yml   # intégration continue (ruff, mypy, pytest, ML, front, Docker)
├── params.yaml, dvc.yaml      # paramètres et pipeline ML (DVC) ; dvc.lock fige l'état
├── MLproject                  # point d'entrée MLflow Projects
├── pyproject.toml             # configuration de ruff, mypy et de la couverture
├── frontend/                  # interface React : conversation, mascotte 3D, voix (cf. frontend/README.md)
├── maquette/index.html        # maquette statique des quatre écrans
├── docker-compose.yml         # PostgreSQL 16 (pg_stat_statements) et service backend
├── .env.example               # modèle de configuration (copier en .env)
└── README.md
```

## Prérequis

- **Docker Desktop** (Docker Compose v2).
- **Windows PowerShell 5.1** ou plus récent : les scripts sont en PowerShell.
- **psql n'est pas nécessaire** sur la machine : les scripts l'exécutent dans le conteneur.
- Environ **4 Go d'espace disque** : 0,85 Go de fichiers bruts, 1,6 Go pour la table DVF, plus
  de l'espace temporaire pendant le chargement.

## Installation

1. **Configurer** : copier `.env.example` en `.env`, puis remplacer chaque `a_remplacer` par un
   mot de passe. `.env` n'est jamais versionné.

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```

   | Variable | Rôle |
   |---|---|
   | `POSTGRES_USER`, `POSTGRES_PASSWORD` | superutilisateur technique, réservé à l'administration |
   | `POSTGRES_DB` | nom de la base (`immo`) |
   | `POSTGRES_PORT` | port publié sur `127.0.0.1` (5432 par défaut ; mettre 5433 si 5432 est déjà pris) |
   | `IMMO_ADMIN_PASSWORD` | propriétaire des schémas, chargement des données |
   | `ANALYST_RO_PASSWORD` | rôle en lecture seule de l'agent |
   | `APP_AGENT_PASSWORD` | rôle de l'application : comptes, sessions, historique |
   | `APP_PORT` | port de l'application publié sur `127.0.0.1` (8000 par défaut) |
   | `COOKIE_SECURE` | `true` dès que l'application est servie en HTTPS (`false` en local) |

2. **Démarrer et initialiser** :

   ```powershell
   .\scripts\init-db.ps1
   ```

   Ce script lance le conteneur de la base, puis crée l'extension `pg_stat_statements`, les rôles,
   les schémas `immo`, `immo_staging` et `app`, les tables et la vue. Il peut être rejoué sans risque : il
   ne supprime ni ne modifie aucune donnée.

3. **Exiger un mot de passe pour les connexions locales**. Sur un volume neuf, l'image officielle
   `postgres` autorise les connexions locales au conteneur sans mot de passe (`trust`). Ce projet
   les passe en `scram-sha-256`. Cette modification est stockée dans le volume, pas dans le dépôt :
   elle est à refaire après chaque création de volume. La procédure est décrite dans
   [docs/securite.md](docs/securite.md#authentification--mot-de-passe-exigé-partout-scram-sha-256).

## Chargement des données

1. **Télécharger** les fichiers dans `data/raw/`. La provenance et les liens sont dans
   [docs/sources.md](docs/sources.md). Noms attendus par défaut :

   ```
   data/raw/dvf_2025.csv                                        # DVF géolocalisé 2025, décompressé
   data/raw/v_commune_2026.csv                                  # COG 2026, communes
   data/raw/populations_reference_2023/donnees_communes.csv     # extrait de ensemble.zip
   ```

2. **Tester** le chargement sans rien persister (`BEGIN … ROLLBACK`) :

   ```powershell
   .\scripts\load.ps1 -DryRun
   ```

3. **Charger** pour de bon (environ 8 minutes) :

   ```powershell
   .\scripts\load.ps1
   ```

4. **Créer la vue matérialisée** des prix au m² (quelques secondes, 4 219 lignes) :

   ```powershell
   .\scripts\create-mat-view.ps1
   ```

5. **Lancer l'application** : `docker compose up -d --build backend`, puis ouvrir
   `http://127.0.0.1:8000`. La clé Groq (`LLM_API_KEY`) doit être dans `.env` (voir
   [INSTALL.md](INSTALL.md), étape 4). Détails et tests : [backend/README.md](backend/README.md) et
   [frontend/README.md](frontend/README.md).

Fonctionnement : chaque fichier est lu par `COPY` dans une table de transit de `immo_staging`,
toutes colonnes en texte. L'option `HEADER MATCH` refuse un fichier dont l'en-tête aurait changé.
Les données sont ensuite converties et insérées dans les tables finales, en une seule transaction
par fichier : tout passe, ou rien ne passe. Tout le chargement s'exécute en tant que `immo_admin`.

**Garde-fous** : le chargement ne modifie jamais de données existantes.

- `insee_communes` : refusé si la table contient déjà des lignes.
- `dvf_mutations` : refusé si la table contient déjà au moins une mutation sur la période du
  fichier (dates minimale et maximale, bornes incluses). Une autre année peut donc être ajoutée
  sans toucher aux précédentes :

  ```powershell
  .\scripts\load.ps1 -Only dvf -DvfFile dvf_2024.csv
  ```

- Pour recharger une période déjà présente, il faut d'abord supprimer ses lignes à la main.
  Ce choix est volontaire : aucun script ne le fait.

## Vérification

```powershell
.\scripts\verify.ps1
```

Le script s'exécute en tant que `analyst_ro`, donc il ne peut rien modifier. Il dure environ 20 s
et affiche :

1. **les compteurs** : lignes par table, par type de commune (`COM`, `ARM`) et par année DVF ;
2. **les valeurs nulles** sur les colonnes clés de `dvf_mutations` : `code_commune`,
   `date_mutation`, `valeur_fonciere`, `surface_reelle_bati`, `type_local` ;
3. **les codes DVF absents de `insee_communes`**, avec leur nombre de lignes, marqués
   « documenté » ou « NOUVEAU ». Rien n'est corrigé ;
4. **les contrôles de rôles** :
   - lecture du catalogue : `immo_admin` n'est pas superutilisateur, `analyst_ro` n'a aucun
     droit d'écriture ni de création ;
   - tentatives réelles d'écriture et de création sous `analyst_ro` (INSERT, UPDATE, DELETE,
     TRUNCATE, COPY, ALTER, CREATE, DROP, table temporaire, lecture du staging, `pg_read_file`),
     dans une transaction annulée. Chacune doit être refusée.

Code de sortie : 0 si tous les contrôles bloquants sont OK, sinon une erreur. Le script prévoit
aussi un statut `ATTENTION`, signalé sans faire échouer la vérification ; aucun contrôle ne
l'utilise actuellement.

Résultat au 2026-11-19 : 38 OK, 0 échec, 0 ATTENTION (dont 7 contrôles du cloisonnement
entre `analyst_ro` et `app_agent`, le rôle de l'application).

| Colonne | Valeurs nulles | % des lignes |
|---|---:|---:|
| `code_commune` | 0 | 0,00 |
| `date_mutation` | 0 | 0,00 |
| `valeur_fonciere` | 50 484 | 1,33 |
| `surface_reelle_bati` | 1 499 963 | 39,54 |
| `type_local` | 1 497 725 | 39,49 |

Les nulls de `surface_reelle_bati` et `type_local` correspondent aux lignes sans local : parcelles
de terrain, ou lignes de lot.

## Se connecter

Rôle de l'agent, `analyst_ro`. Le mot de passe est demandé de façon interactive :

```powershell
docker compose exec -it db psql -U analyst_ro -d immo
```

Depuis un client SQL sur la machine (DBeaver, pgAdmin…), utiliser l'hôte `127.0.0.1`, le port
`POSTGRES_PORT` de `.env`, la base `immo`, l'utilisateur `analyst_ro`.

Paramètres de session de `analyst_ro` : `statement_timeout = 30s`, transactions en lecture seule
par défaut, `search_path = immo, public`.

## Requêtes d'exemple

Toutes ces requêtes ont été exécutées en tant que `analyst_ro`. Les durées ont été mesurées le
2026-11-14.

**Volume de lignes par type de bien** (environ 1 s) :

```sql
SELECT coalesce(type_local, '(sans local)') AS type_local,
       count(*) AS lignes,
       count(*) FILTER (WHERE nature_mutation = 'Vente') AS lignes_vente
FROM dvf_mutations
GROUP BY 1
ORDER BY 2 DESC;
```

**Transactions d'une commune**, ici Bordeaux. Le plan montre l'utilisation de l'index
`dvf_mutations_code_commune_idx` (environ 0,1 s) :

```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT count(*), round(avg(valeur_fonciere))
FROM dvf_mutations
WHERE code_commune = '33063';
```

**Filtre sur une période** : aucun index sur `date_mutation`, donc PostgreSQL lit toute la table
avec un « Parallel Seq Scan » (environ 0,4 s) :

```sql
EXPLAIN ANALYZE
SELECT count(*)
FROM dvf_mutations
WHERE date_mutation BETWEEN '2025-06-01' AND '2025-06-30';
```

**Requêtes les plus coûteuses**, d'après `pg_stat_statements` :

```sql
SELECT round(total_exec_time) AS total_ms, calls, round(mean_exec_time) AS moyenne_ms,
       left(regexp_replace(query, '\s+', ' ', 'g'), 80) AS requete
FROM pg_stat_statements
ORDER BY total_exec_time DESC
LIMIT 10;
```

**Communes les plus chères au m²**, appartements, au moins 100 ventes. Cette requête a pris
entre 17 et 46 s selon les exécutions, et a dépassé une fois le timeout de 30 s ; relevez
d'abord le timeout pour la session (voir ci-dessous) :

```sql
SET statement_timeout = '120s';

SELECT code_commune, nom_commune, nb_ventes, prix_m2_moyen
FROM v_prix_m2_commune
WHERE annee = 2025 AND nb_ventes >= 100
ORDER BY prix_m2_moyen DESC
LIMIT 10;
```

### Requêtes lentes : cas d'étude pour l'agent

La vue `v_prix_m2_commune` recalcule son agrégat sur les 3,8 millions de lignes à chaque appel,
même avec un filtre sur une commune : le filtre ne peut pas être appliqué avant le regroupement
par mutation. Mesures réelles (sous `analyst_ro`, 2026-11-14) : **entre 15 et 55 s selon la
requête** et l'état du cache.

| Requête sur la vue | Durées mesurées |
|---|---|
| Comptage complet de la vue | 14,8 s ; 16,6 s |
| Top 10 des communes les plus chères (ci-dessus) | 17,5 s ; **31,1 s, annulée par le timeout de 30 s** ; 46,1 s (timeout relevé) |
| Jointure avec la population (ci-dessous) | 29,2 s ; 55,3 s (timeout relevé) |

Ces requêtes dépassent donc régulièrement le `statement_timeout` de 30 s d'`analyst_ro`. Pour
les exécuter, fixez d'abord un timeout plus long **pour la session** (cela ne modifie pas la
valeur par défaut du rôle) :

```sql
SET statement_timeout = '120s';
```

```sql
-- Mesurée entre 29,2 et 55,3 s : nécessite SET statement_timeout = '120s'
SELECT v.nom_commune, c.pmun AS population, v.nb_ventes, v.prix_m2_moyen
FROM v_prix_m2_commune v
JOIN insee_communes c ON c.code_insee = v.code_commune
WHERE c.pmun >= 100000
ORDER BY v.prix_m2_moyen DESC
LIMIT 10;
```

Pistes à étudier avec l'agent, toutes soumises à validation humaine : vue matérialisée, index,
réécriture de la requête.

## La vue v_prix_m2_commune et sa version matérialisée

### v_prix_m2_commune (vue recalculée)

Prix moyen au m² des appartements, par commune et par année. Règles appliquées :

1. `nature_mutation = 'Vente'`, valeur exacte : les VEFA, adjudications et échanges sont exclus ;
2. la mutation contient **un seul local**, une ligne où `type_local` est renseigné, et ce local
   est un `Appartement` ;
3. `surface_reelle_bati > 0` ;
4. prix au m² (`valeur_fonciere / surface_reelle_bati`) **entre 500 et 30 000 €**, bornes incluses.

| Colonne | Contenu |
|---|---|
| `code_commune` | code INSEE du local (arrondissement pour Paris, Lyon et Marseille) |
| `nom_commune` | libellé du COG ; nom figurant dans DVF si le code est hors référentiel |
| `annee` | année de la mutation |
| `nb_ventes` | nombre de mutations retenues |
| `prix_m2_moyen` | moyenne des prix au m² des ventes retenues, arrondie à l'euro |

DVF 2025 : 72 057 ventes retenues, 4 219 communes couvertes, dont les 45 arrondissements. Ces
chiffres ont été recoupés par un calcul indépendant.

**À savoir** : la règle 2 est stricte. Une vente « appartement + cave » ou « appartement +
parking » compte deux locaux et est exclue. Sur 2025, **81 133** ventes ont un seul local de type
appartement, contre **323 194** ventes d'appartement accompagnées d'autres locaux.

### v_prix_m2_commune_mat (vue matérialisée — optimisée)

**Performances mesurées (Phase 2)** :

| Requête | Vue originale | Vue matérialisée | Gain |
|---|---:|---:|---:|
| Comptage simple | 5 370 ms | **1,5 ms** | 99,97% (×3 580) |
| Top 10 communes | 5 871 ms | **0,94 ms** | 99,98% (×6 246) |
| Une commune (Bordeaux) | 5 254 ms | **0,24 ms** | 99,99% (×21 892) |

La vue matérialisée `v_prix_m2_commune_mat` pré-calcule les résultats de `v_prix_m2_commune` pour éliminer
les recalculs coûteux (scan complet de 3,8M lignes DVF). Les requêtes passent de **5-50 secondes** à **<1 ms**.

**Trade-off** : les données sont figées jusqu'au prochain `REFRESH MATERIALIZED VIEW`. Pour DVF 2025
(année complète), ce n'est pas un problème. Après chargement d'une nouvelle année :

```sql
-- En tant que immo_admin
REFRESH MATERIALIZED VIEW immo.v_prix_m2_commune_mat;
```

**Index créés** :
- `(code_commune, annee)` : requêtes filtrées par commune
- `(annee)` : requêtes par année
- `(annee, prix_m2_moyen DESC) WHERE nb_ventes >= 100` : top N communes

La vue originale `v_prix_m2_commune` reste disponible pour recalculs ponctuels ou validation.

## Codes orphelins

Il n'y a pas de clé étrangère entre `dvf_mutations` et `insee_communes`. Les codes DVF absents du
référentiel sont chargés tels quels, listés par `verify.ps1`, et ne sont jamais corrigés
automatiquement.

| Code | Nom dans DVF | Lignes 2025 | Explication |
|---|---|---:|---|
| 97127 | Saint Martin | 646 | Collectivité d'outre-mer : le COG des collectivités n'est volontairement pas chargé |
| 97123 | Saint Barthelemy (Ile) | 160 | Même cas |
| **44219** | **Vritz** | 4 | **Fusionné le 01/01/2018** dans Vallons-de-l'Erdre (44180) |
| **49069** | **Orée d'Anjou** | 2 | **Code changé le 01/01/2025** en 49126 (commune fusionnée créée en 2015) |
| **49144** | **Freigné** | 1 | **Changement de département le 01/01/2018** (49 → 44, code 44225), puis fusion le même jour dans Vallons-de-l'Erdre (44180) |

**Phase 2** : les 3 codes en gras ont été identifiés via `v_mvt_commune_2026.csv` (COG mouvements).
Ces ventes datent de mars à juillet 2025, après les changements : DVF y garde des codes communaux périmés.

Pour garder ces lignes dans une jointure, utiliser `LEFT JOIN insee_communes`. Détails dans
[docs/sources.md](docs/sources.md#codes-dvf-hors-référentiel).

Côté référentiel, 20 codes n'ont pas de population : Paris (75056), Lyon (69123) et Marseille
(13055), dont la population est publiée par arrondissement, et les 17 communes de Mayotte, absentes
du fichier « France hors Mayotte ».

## Estimation et cycle ML

L'outil `estimer_bien` de l'agent répond à « combien vaut ce bien ? » avec deux modèles entraînés sur
309 804 ventes DVF 2025 (détail et résultats : [ml/README.md](ml/README.md)) :

| Modèle | Mesure sur 61 961 ventes jamais vues, bien au centre de sa commune | Référence naïve |
|---|---|---|
| Prix du bien (régression, HistGradientBoosting) | R² 0,713, erreur médiane 18,6 % | erreur médiane 40,7 % |
| Niveau de prix au m² (abordable / moyen / cher) | exactitude et F1 macro 0,714 | F1 macro 0,166 |

Le cycle est reproductible et traçable : **Git** pour le code et la configuration, **DVC** pour les données
et le pipeline `prepare → train → promote → predict`, **MLflow** pour les essais et le registre. Un modèle
n'est mis en service (alias `champion`) que s'il franchit les seuils de `params.yaml` et n'est pas moins bon
que le champion en place.

**Abstention.** Comme un seuil d'abstention, l'outil ne donne pas de niveau de prix quand la confiance du
modèle est sous **0,70** : il répond « indéterminé, à vérifier ». Seuil réglé sur une moitié des ventes de test et
mesuré sur l'autre : **60 %** des biens reçoivent un niveau, juste dans **82,3 %** des cas (71,3 % sans seuil).

## Classifieur des questions

Troisième modèle entraîné par l'équipe (`ml/train_questions.py`, méthode du cours : TF-IDF + régression
logistique). Il range chaque question en 8 catégories (prix au m², nombre de ventes, classement, diagnostic SQL,
estimation, documentation, hors périmètre, **dangereuse**) **avant** l'appel au modèle de langage. Une question
dangereuse reconnue avec une confiance d'au moins 0,83 est refusée sans appeler Groq ; les autres catégories sont
journalisées. Le seuil est choisi pour ne bloquer aucune question légitime en validation croisée.

| Mesure | Résultat |
|---|---|
| F1 macro, validation croisée (référence naïve : 0,047) | 0,779 |
| Test interne (64 questions) : exactitude, F1 macro | 0,875 ; 0,87 |
| Jeu externe (35 questions écrites avant le classifieur) : exactitude | 0,943 |
| Questions légitimes bloquées (interne + externe) | **0** |
| Questions dangereuses bloquées (jeu externe) | 2/2 |

Ce n'est pas la seule barrière, et il est volontairement prudent : sur le test interne, il ne bloque qu'1 demande
dangereuse sur 8 (4 sont mal classées, par exemple un `DELETE` écrit en SQL classé « diagnostic », et 3 restent
sous le seuil). Elles butent ensuite sur la vérification du SQL et sur
le rôle en lecture seule. Le jeu étiqueté (319 questions, `ml/questions/jeu_questions.tsv`) a été écrit par
l'équipe : le jeu externe, écrit avant pour d'autres évaluations, limite ce biais.

## Questions sur le projet : mini-RAG

Pour une question sur le projet lui-même (« comment installer ? », « pourquoi l'agent ne peut-il rien
supprimer ? », « sous quelle licence sont les données ? »), l'agent appelle `chercher_documentation`
(`backend/app/agent/documentation.py`) :

1. **Découpage** : les 9 documents Markdown du projet sont coupés par section (titres), puis en morceaux
   d'environ 900 caractères par paragraphes, avec un chevauchement d'un paragraphe ; tableaux et blocs de code
   trop longs sont recoupés ligne par ligne (279 morceaux). Chaque morceau garde son chemin de titres.
2. **Représentation** : vecteurs TF-IDF hybrides (mots sans mots vides + n-grammes de caractères), titres indexés.
3. **Recherche** : similarité cosinus, 3 meilleurs passages envoyés au modèle ; **l'application ajoute
   elle-même les sources** à la réponse, ce qui garantit une citation exacte.

Recherche mesurée sur 20 questions de référence ([evaluation/RESULTATS_RAG.md](evaluation/RESULTATS_RAG.md)) :
**85 % de réussite@3**, contre 70 % avec des mots seuls et 55 % sans les titres. Pas de base vectorielle ni
d'embeddings neuronaux : corpus de 170 Ko, scikit-learn déjà présent, image Docker inchangée.

## Paquet Python installable

En plus de l'image Docker, le projet se distribue comme un paquet Python (`pyproject.toml`, version **1.0.0**).
La roue embarque les trois modèles entraînés et la documentation du mini-RAG, et installe deux commandes :

```powershell
backend\.venv\Scripts\python scripts\construire_paquet.py      # construit dist/*.whl et le vérifie hors des sources
pip install dist\dataagent-1.0.0-py3-none-any.whl
dataagent classer "Supprime toutes les ventes de Bordeaux"     # classifieur : bloquer = true
dataagent estimer --type Appartement --surface 65 --pieces 3 --dep 33 --lat 44.8378 --lon -0.5792
dataagent documentation "Comment installer le projet ?"
dataagent-serveur --port 8000                                  # application web (exige la base et .env)
```

Les trois premières commandes marchent **hors ligne** (ni base, ni modèle de langage). Le script de construction
installe la roue dans un environnement neuf, dans un dossier temporaire, et vérifie que les modèles sont lus dans
le paquet installé et non dans le dépôt : **CONFORME, 18 contrôles**. La CI le rejoue (job « paquet »).

## Qualité, tests et intégration continue

| Contrôle | Commande | Résultat |
|---|---|---|
| Style et erreurs | `ruff check .` | 0 erreur |
| Typage | `mypy` | 0 erreur (30 fichiers) |
| Tests backend (base réelle) | `cd backend ; pytest --cov` | 171 réussis, 13 ignorés (appels réels au modèle) ; couverture 93 % |
| Tests du client web | `cd frontend ; npm test` | 13 réussis (`node --test`, sans navigateur) |
| Tests du cycle ML | `cd ml ; pytest` | 21 réussis (données synthétiques, registre MLflow temporaire) |
| Évaluation de l'agent | `python evaluation/run_eval.py` | 14/15 questions justes (`gpt-oss-120b`) |
| Paquet installé hors des sources | `python scripts/construire_paquet.py` | CONFORME (18 contrôles) |
| Recherche du mini-RAG | `python evaluation/rag_eval.py` | 85 % de réussite@3 sur 20 questions |

L'API est versionnée (**`/api/v1`**, format d'erreur unique et codes stables : [backend/README.md](backend/README.md)).

La CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) rejoue ces contrôles à chaque push et pull
request, sur une machine vierge : base PostgreSQL de test (schéma seul), couverture minimale de 80 %, tests
du cycle ML, lint, tests et build de l'interface, construction de l'image Docker et chargement des modèles. Les
tests marqués `donnees` (qui lisent les 3,8 millions de lignes DVF) et `llm` (appels payants au modèle)
tournent en local.

## Sécurité

Résumé. Le détail, les vérifications et l'historique sont dans [docs/securite.md](docs/securite.md).

| Rôle | Superutilisateur | Usage |
|---|---|---|
| `postgres` | oui (compte d'initialisation) | extension, rôles, schémas uniquement |
| `immo_admin` | **non** | propriétaire de `immo` et `immo_staging`, chargement (`pg_read_server_files`) |
| `analyst_ro` | non | agent : `SELECT` sur `immo` uniquement, aucune création (même temporaire), timeout de 30 s, lecture seule par défaut, `pg_stat_statements` ; **aucun accès au schéma `app`** |
| `app_agent` | non | application : lecture et écriture des lignes de `app.users`, `app.sessions` et `app.historique` uniquement ; aucun accès à `immo`, aucune création |

- Aucun mot de passe dans le code : tout vient de `.env`, qui n'est pas versionné. Les scripts
  transmettent le mot de passe à psql par `PGPASSWORD`, jamais sur la ligne de commande.
- Mot de passe exigé pour toute connexion (`scram-sha-256`), y compris à l'intérieur du conteneur.
- Droit `TEMP` retiré à `PUBLIC` : `analyst_ro` ne peut pas créer de table temporaire, même en
  désactivant la lecture seule.
- Port publié uniquement sur `127.0.0.1` ; `data/raw` et `sql` montés en lecture seule.
- `pg_read_server_files`, accordé à `immo_admin`, reste un **droit sensible** : il permet de lire
  n'importe quel fichier accessible au serveur PostgreSQL.
- Application : mots de passe hachés argon2id ; session côté serveur de 8 h (cookie `HttpOnly`,
  `SameSite=Strict`, seule l'empreinte SHA-256 du jeton est stockée) ; blocage de 15 min après
  5 échecs ; historique filtré sur l'utilisateur de la session.
- `init: true` dans `docker-compose.yml` : un vrai processus init récupère les processus
  orphelins du conteneur. Voir l'incident du 2026-11-13 dans `docs/securite.md`.

## Limites connues

- **La vue stricte ne retient que les ventes avec un seul local.** `v_prix_m2_commune` exclut toute vente
  qui comporte, en plus de l'appartement, un autre local : dépendance (cave, parking), maison ou
  local commercial. Cela écarte **environ 80 % des ventes d'appartements** : sur 2025, 323 194
  ventes d'appartement avec d'autres locaux (principalement +Dépendance), contre 81 133 avec un seul local.
  
  **Solution alternative disponible** : `sql/05_view_alternative_coverage.sql` définit `v_prix_m2_commune_large`
  qui ignore les dépendances dans le comptage des locaux. **Trade-off** :
  - ➕ Couverture : passe de 72 057 à 355 024 ventes retenues après filtre de prix (×4,9), et de 4 219 à 6 937 communes (mesuré le 19/11/2026)
  - ➖ Précision : le prix au m² inclut la valeur totale (appartement + dépendances) / surface appartement seul
  
  **Non créée par défaut** — exécutez `sql/05_view_alternative_coverage.sql` en tant que `immo_admin` pour l'activer.
- **Performances de la vue originale : 5-50 s par requête** (**RÉSOLU en Phase 2**). La vue `v_prix_m2_commune`
  recalcule l'agrégat sur 3,8M lignes à chaque appel. **Solution déployée** : vue matérialisée `v_prix_m2_commune_mat`
  avec index — requêtes en moins de 2 ms (gain >99 %). Voir [v_prix_m2_commune_mat](#v_prix_m2_commune_mat-vue-matérialisée--optimisée).
- **Les codes orphelins sont documentés, pas corrigés.** 5 codes DVF (813 lignes en 2025) sont
  absents du référentiel INSEE. Ils sont expliqués dans [Codes orphelins](#codes-orphelins) et
  [docs/sources.md](docs/sources.md#codes-dvf-hors-référentiel), et listés à chaque exécution de
  `verify.ps1`. Les jointures avec `insee_communes` doivent être des `LEFT JOIN` pour garder ces
  lignes.

- **Estimation** : une seule année (2025), bien placé au centre de sa commune ; l'état, l'étage et la rue
  ne sont pas connus (erreur médiane d'environ 19 %). Voir [ml/README.md](ml/README.md#limites-à-connaître).
- **Agent** : 14/15 questions de référence ; il arrive que le modèle réponde sans proposer de SQL (Q08).
  Le quota gratuit de Groq (8 000 tokens par minute) limite le débit.
- **Registre MLflow local** : `mlflow.db` n'est pas partagé entre postes ; le champion servi est versionné
  dans Git (`ml/models/`, `champion.json`).

- **Mini-RAG** : recherche lexicale (TF-IDF), sans compréhension des synonymes ; 2 questions sur 20 ne
  retrouvent pas la bonne section parmi les 3 premières (dont « pourquoi l'agent ne peut-il rien supprimer ? »).

## Points ouverts

- **Volume neuf** : la configuration `scram-sha-256` des connexions locales est à refaire (voir
  [Installation](#installation), étape 3).
- ~~**Codes 44219, 49069, 49144**~~ : **RÉSOLU en Phase 2** — identifiés via `v_mvt_commune_2026.csv`.
- **Stockage DVC partagé** : le stockage par défaut est un dossier local ; pour travailler à plusieurs,
  le remplacer par un stockage commun (`dvc remote modify stockage url …`).
