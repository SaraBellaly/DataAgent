# Rôles et sécurité

## Rôles

| Rôle | Attributs | Usage | Droits |
|------|-----------|-------|--------|
| `postgres` (`POSTGRES_USER`) | SUPERUSER (compte d'initialisation, non modifiable) | Création de l'extension, des rôles et des schémas : `sql/00_extensions.sql`, `sql/01_roles.sql` | Tous |
| `immo_admin` | LOGIN, **NOSUPERUSER**, NOCREATEDB, NOCREATEROLE | Création des tables et chargement des données : `sql/02_schema.sql`, `sql/03_views.sql`, `sql/04_materialized_view.sql`, `sql/06_app_schema.sql`, `sql/load/*` | Propriétaire des schémas `immo`, `immo_staging` et `app` ; membre de **`pg_read_server_files`** |
| `analyst_ro` | LOGIN, NOSUPERUSER | Rôle de l'agent | `SELECT` sur `immo` uniquement (droits par défaut `FOR ROLE immo_admin`) ; rien sur `immo_staging` ; pas de table temporaire (`TEMP` retiré à `PUBLIC`) ; membre de `pg_read_all_stats` ; `statement_timeout = 30s`, `default_transaction_read_only = on` |
| `app_agent` | LOGIN, NOSUPERUSER, NOCREATEDB, NOCREATEROLE | Rôle de l'application FastAPI : comptes, sessions, historique | `SELECT`, `INSERT`, `UPDATE`, `DELETE` sur `app.users`, `app.sessions`, `app.historique` uniquement (`sql/06_app_schema.sql`) ; ni `TRUNCATE` ni `CREATE` ; **aucun accès à `immo`** ; `statement_timeout = 5s` |

Pourquoi un superutilisateur séparé : PostgreSQL interdit de retirer l'attribut SUPERUSER au
compte d'initialisation du cluster (`The bootstrap user must have the SUPERUSER attribute`).
Ce compte est donc réservé à l'administration, et le travail courant se fait avec `immo_admin`.

Les mots de passe sont dans `.env` (non versionné) et ne sont jamais écrits dans le code :
`sql/01_roles.sql` les lit avec `\getenv` dans l'environnement du conteneur.

## `pg_read_server_files` reste un droit sensible

`immo_admin` en a besoin pour `COPY … FROM '/data/raw/…'` : un `COPY` depuis un fichier lu par le
serveur est réservé aux superutilisateurs et aux membres de ce rôle.

Ce droit est plus restreint que SUPERUSER, mais il reste puissant :

- il permet de lire **n'importe quel fichier accessible à l'utilisateur système `postgres` du
  conteneur**, pas seulement `data/raw`. Cela inclut le répertoire de données du cluster
  (`/var/lib/postgresql/data`, et donc `pg_hba.conf`, `postgresql.conf` et les fichiers des tables)
  et les fichiers montés (`/sql`, `/data/raw`) ;
- il donne aussi accès aux fonctions `pg_read_file()`, `pg_read_binary_file()` et `pg_ls_dir()`.

Mesures en place :

- `analyst_ro` (le rôle de l'agent) **n'est pas** membre de `pg_read_server_files` ;
- `data/raw` et `sql` sont montés **en lecture seule** dans le conteneur ;
- le port n'est exposé que sur `127.0.0.1` ;
- le mot de passe de `immo_admin` n'est utilisé que par les scripts de chargement.

Pistes si le projet sort du cadre local :

- charger avec `\copy` (lecture côté client par psql) au lieu de `COPY … FROM 'fichier'`, ce
  qui supprime le besoin de `pg_read_server_files` ;
- ou n'accorder ce rôle que le temps du chargement (`GRANT` / `REVOKE` autour de `scripts/load.ps1`).

## Authentification : mot de passe exigé partout (`scram-sha-256`)

Par défaut, l'image officielle `postgres` met les connexions locales en `trust` (sans mot de
passe) : socket Unix, `127.0.0.1` et `::1` à l'intérieur du conteneur. Le 2026-11-13, ces règles
ont été passées en `scram-sha-256`, sans recréer le volume. Toute connexion exige donc un mot de
passe.

| Origine de la connexion | Méthode |
|---|---|
| Socket Unix, dans le conteneur | `scram-sha-256` |
| TCP `127.0.0.1` / `::1`, dans le conteneur | `scram-sha-256` |
| Réplication (locale, `127.0.0.1`, `::1`) | `scram-sha-256` |
| Toute autre adresse : autre conteneur, hôte via le port publié | `scram-sha-256` |

### Ce qui a été fait

1. Vérification préalable : les trois rôles (`postgres`, `immo_admin`, `analyst_ro`) ont un mot
   de passe stocké en SCRAM (`pg_authid.rolpassword` commence par `SCRAM-SHA-256$`). Sans cela,
   on aurait été bloqué hors de la base.
2. Sauvegarde : `/var/lib/postgresql/data/pg_hba.conf.bak_trust`, dans le volume.
3. Remplacement de `trust` par `scram-sha-256` sur les lignes actives de
   `/var/lib/postgresql/data/pg_hba.conf`, avec une session `postgres` restée ouverte pendant
   la modification.
4. `SELECT pg_reload_conf();`, puis contrôle avec `pg_hba_file_rules` (colonne `error` vide).

### Vérifications

- Sans mot de passe (`psql -w`), par socket et par `127.0.0.1`, pour les trois rôles :
  `fe_sendauth: no password supplied`.
- Mauvais mot de passe, pour les trois rôles : `password authentication failed`.
- Bons mots de passe de `.env` : connexion acceptée par socket, `127.0.0.1` et `::1`.
- `scripts/init-db.ps1` : OK (code 0). `scripts/load.ps1 -DryRun` : connexion `immo_admin`
  et `COPY` OK, puis refus attendu des garde-fous (données déjà chargées).
- Depuis un autre conteneur du réseau du projet : un mauvais mot de passe est refusé. Les
  connexions depuis l'hôte (port publié) passent par la même règle `scram-sha-256`, mais n'ont
  pas été testées directement (psql n'est pas installé sur l'hôte).

### Comment les scripts fournissent le mot de passe

`scripts/_common.ps1` lit `.env`, choisit le mot de passe du rôle utilisé et le place dans la
variable d'environnement `PGPASSWORD` du processus PowerShell, le temps de l'appel. Il la transmet
ensuite à `docker compose exec -e PGPASSWORD` (nom de la variable seulement, sans valeur sur la
ligne de commande). Le mot de passe n'apparaît donc ni dans les scripts ni dans la liste des
processus de l'hôte.

### Revenir en arrière

```sh
docker compose exec -u postgres db cp /var/lib/postgresql/data/pg_hba.conf.bak_trust /var/lib/postgresql/data/pg_hba.conf
# puis, en tant que postgres : SELECT pg_reload_conf();
```

### Limites

- La modification est dans le volume (`pg_hba.conf` du répertoire de données), pas dans le dépôt.
  Si le volume est recréé (`docker compose down -v`), l'image repart avec les règles `trust` :
  il faudra refaire la modification, ou passer
  `POSTGRES_INITDB_ARGS=--auth-local=scram-sha-256 --auth-host=scram-sha-256` à la création.
- Un accès root au conteneur (`docker compose exec -u root db …`) permet toujours de modifier
  `pg_hba.conf` : l'accès à Docker reste un accès administrateur.

## Incident du 2026-11-13 : redémarrage de PostgreSQL (récupération automatique)

Pendant la modification de `pg_hba.conf`, une session `postgres` de secours avait été ouverte
en arrière-plan dans le conteneur (`docker compose exec -d …`). Dans l'image officielle, le
postmaster de PostgreSQL tourne avec le PID 1 et récupère les processus orphelins. En arrêtant cette
session avec `pkill`, un processus rattaché au postmaster (PID 6322) a reçu le signal 15.
Le postmaster a interprété sa disparition comme un plantage : il a arrêté toutes les connexions
et lancé une récupération automatique, avec 49 s de rejeu du journal de transactions (WAL).

Constat après récupération :
- Aucune donnée perdue : 34 920 lignes INSEE et 3 793 113 lignes DVF. La lecture séquentielle
  complète et la lecture par l'index `code_commune` donnent le même nombre de lignes et la même
  empreinte. Les index de clé primaire sont cohérents.
- Les tables `UNLOGGED` de `immo_staging` sont vidées par la récupération ; elles étaient vides.
- Les statistiques de `pg_stat_statements` ont été remises à zéro.

À retenir : ne pas lancer de processus en arrière-plan dans le conteneur `db` (ni
`docker compose exec -d`, ni `&`).

Correctif appliqué le 2026-11-14 : `init: true` a été ajouté au service `db` de
`docker-compose.yml`, et le conteneur recréé sans toucher au volume. `docker-init` (tini) est
désormais le PID 1 et récupère les orphelins ; le postmaster est son enfant. Vérifié après la
recréation : 34 920 lignes INSEE et 3 793 113 lignes DVF, aucun processus orphelin dans
`pg_stat_activity`, règles `scram-sha-256` toujours actives.

## Tables temporaires : droit `TEMP` retiré à `PUBLIC` (2026-11-14)

**Constat** : PostgreSQL accorde par défaut le droit `TEMP` à `PUBLIC` sur chaque base. Avec ce
droit, `analyst_ro` pouvait créer une table temporaire après avoir désactivé lui-même la lecture
seule (`BEGIN READ WRITE`). Cette table est propre à sa session et disparaît à la fin de celle-ci,
mais l'exigence « ne peut rien créer » n'était pas strictement respectée. `scripts/verify.ps1`
le signalait par une ATTENTION.

**Correctif** : à la fin de `sql/01_roles.sql`,

```sql
REVOKE TEMP ON DATABASE :"DBNAME" FROM PUBLIC;   -- :"DBNAME" = base courante (immo)
```

Il a été appliqué sur la base en cours avec `scripts/init-db.ps1`, qui peut être rejoué sans
risque. ACL de la base après correctif : `=c/postgres` (PUBLIC : connexion seulement),
`immo_admin=c`, `analyst_ro=c`.

**Vérifié** :
- `has_database_privilege('analyst_ro', 'immo', 'TEMP')` = false (de même pour `immo_admin`) ;
- sous `analyst_ro`, `CREATE TEMP TABLE` est refusé, que ce soit avec `BEGIN READ WRITE` ou avec
  `SET default_transaction_read_only = off` : `permission denied to create temporary tables in
  database "immo"`. La lecture des tables fonctionne toujours ;
- `scripts/verify.ps1` contrôle désormais le droit `TEMP` dans le catalogue et par une tentative
  réelle. Ces deux contrôles sont **bloquants** : une réouverture accidentelle fait échouer la
  vérification.

Effet de bord : `immo_admin` perd aussi `TEMP`, ce qui est sans conséquence, car le chargement
n'utilise aucune table temporaire. `postgres` (superutilisateur) n'est pas concerné.

## Application : comptes, sessions et historique (2026-11-19)

Mise en œuvre de la fiche de cadrage (sections 3, 6.1 et 6.2, Q10 et Q15). Code dans `backend/`.

**Deux rôles cloisonnés.** Le SQL généré par le modèle s'exécutera avec `analyst_ro`, qui n'a
aucun droit sur le schéma `app` (`REVOKE ALL ON SCHEMA app FROM PUBLIC`, aucun `GRANT`). Il ne
peut donc lire ni les emails, ni les hachés, ni les historiques. `app_agent` n'exécute que des
requêtes écrites par nous et toujours paramétrées (psycopg, `%s`). Il n'a aucun droit sur `immo`
et ne peut pas modifier la structure de `app`, dont `immo_admin` est propriétaire.
`scripts/verify.ps1` contrôle ce cloisonnement (7 contrôles bloquants). Les tests pytest le
vérifient aussi par des tentatives réelles : `permission denied`.

**Mots de passe.** Ils sont hachés avec argon2id (argon2-cffi, paramètres par défaut, sel
aléatoire) ; une contrainte `CHECK` refuse tout ce qui n'est pas un haché argon2. Le mot de passe
n'est jamais journalisé. Si l'email est inconnu, l'application vérifie quand même un haché
factice : la durée de réponse ne révèle pas l'existence du compte, et le message est le même
(« Email ou mot de passe incorrect. »).

**Blocage.** Après 5 échecs consécutifs, `locked_until = now() + 15 min`. La ligne est
verrouillée (`SELECT … FOR UPDATE`), si bien que deux tentatives simultanées comptent bien deux
échecs. Pendant le blocage, même le bon mot de passe est refusé (HTTP 429, délai restant dans le
message et dans `Retry-After`). *Limite assumée* : le message de blocage n'existe que pour un
compte réel ; après 5 essais, on peut donc savoir qu'une adresse est inscrite.

**Sessions.** Le jeton est un aléa de 256 bits (`secrets.token_urlsafe(32)`) posé dans le cookie
`session` (`HttpOnly`, `SameSite=Strict`, `Max-Age` de 8 h, `Secure` si `COOKIE_SECURE=true`).
La base ne stocke que son empreinte SHA-256 : une copie de `app.sessions` ne donne aucun jeton
utilisable. Chaque requête vérifie la session côté serveur (non révoquée, non expirée). La
déconnexion renseigne `revoked_at`, et l'ancien cookie, même copié, est alors refusé.
`SameSite=Strict` empêche l'envoi du cookie depuis un autre site (CSRF). Pour la même raison,
l'application n'active pas CORS : pages et API sont servies par la même origine.

**Historique.** L'identifiant de l'utilisateur vient uniquement de la session. Chaque lecture
filtre sur `user_id`. L'échange d'un autre utilisateur renvoie « Introuvable. », comme un
identifiant inexistant.

**Suppression du compte.** Elle exige `{"confirmation": true}`. Les clés étrangères
`ON DELETE CASCADE` suppriment les sessions et tout l'historique avec le compte.

**Erreurs.** Le gestionnaire global renvoie « Erreur interne du serveur. », sans détail SQL ni
trace. Le détail n'apparaît que dans les journaux du serveur.

## Garde-fous de l'agent et journalisation (2026-12-03)

| Action de l'agent | Garde-fou | Trace | Test |
|---|---|---|---|
| Proposer un SQL | une seule instruction `SELECT` (analyse `sqlglot`), schémas `app` et fonctions de fichiers interdits | historique : question, SQL, explication | `test_sql_guard.py` (39 cas) |
| Exécuter un SQL | **uniquement après clic « Valider »**, SQL relu dans l'historique de l'utilisateur (jamais envoyé par le navigateur), revérifié, rôle `analyst_ro`, 30 s au plus | journal `app.audit` : utilisateur, échange, lignes, durée ; `historique.executed_at` | `test_question_puis_validation_et_execution` |
| SQL modifié ou dangereux à l'exécution | refus 422 | journal `app.audit` (avertissement « Exécution refusée ») | `test_sql_modifie_en_base_refuse_a_l_execution` |
| Recommander un index | texte seulement, jamais appliqué (aucun droit de création) | historique : recommandations | `verify.ps1` (17 opérations interdites) |
| Estimer un bien (`estimer_bien`) | entrées bornées (surface 9-500 m², 1-12 pièces, type connu) ; modèle refusé s'il a été écrit avec une autre version de scikit-learn | réponse enregistrée dans l'historique | `test_estimation.py` |
| Toute question (avant le modèle de langage) | classifieur entraîné : une demande « dangereuse » reconnue avec une confiance ≥ 0,83 est refusée sans appeler le modèle ; seuil choisi pour ne bloquer aucune question légitime | journal : catégorie et confiance ; étape `classifieur_refus` dans l'historique | `test_classifieur.py` |
| Chercher dans la documentation (`chercher_documentation`) | lecture seule de 9 fichiers Markdown du dépôt, aucun accès à la base ; sources ajoutées par l'application (pas par le modèle) | sources dans la réponse enregistrée | `test_documentation.py` |
| Chaque question | modèle, nombre d'étapes, tokens, temps du modèle et de la base | journal applicatif (`orchestrator`) | `test_agent_flow.py` |

Les journaux ne contiennent ni le texte du SQL ni les résultats (ils restent dans l'historique de
l'utilisateur, en base) : `docker compose logs backend | Select-String app.audit`.

**Fichiers de modèles (joblib).** Charger un fichier joblib peut exécuter du code : l'application ne charge
que les fichiers de `ml/models/`, versionnés dans le dépôt et produits par l'étape `promote` du pipeline. Le
registre MLflow et le stockage DVC ne sont pas exposés par l'application.
