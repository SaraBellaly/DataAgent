#!/usr/bin/env bash
# Base de test vide (schéma, rôles, vues, tables de l'application, SANS les données DVF/INSEE).
# Utilisée par l'intégration continue ; reproductible en local :
#   bash scripts/ci-init-db.sh            (conteneur ci_postgres sur le port 55432)
# Variables lues dans l'environnement (valeurs factices acceptées) :
#   POSTGRES_PASSWORD, IMMO_ADMIN_PASSWORD, ANALYST_RO_PASSWORD, APP_AGENT_PASSWORD
set -euo pipefail

CONTAINER="${CI_PG_CONTAINER:-ci_postgres}"
PORT="${CI_PG_PORT:-55432}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
: "${POSTGRES_PASSWORD:?}" "${IMMO_ADMIN_PASSWORD:?}" "${ANALYST_RO_PASSWORD:?}" "${APP_AGENT_PASSWORD:?}"

docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
# MSYS_NO_PATHCONV : sous Git Bash (Windows), garder /sql tel quel dans le conteneur
MSYS_NO_PATHCONV=1 docker run -d --name "$CONTAINER" -p "127.0.0.1:${PORT}:5432" \
  -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD="$POSTGRES_PASSWORD" -e POSTGRES_DB=immo \
  -e IMMO_ADMIN_PASSWORD -e ANALYST_RO_PASSWORD -e APP_AGENT_PASSWORD \
  -v "$ROOT/sql:/sql:ro" \
  postgres:16 -c shared_preload_libraries=pg_stat_statements -c pg_stat_statements.track=all >/dev/null

for _ in $(seq 1 60); do
  docker exec "$CONTAINER" pg_isready -q -U postgres && break
  sleep 2
done
sleep 2   # le serveur redémarre une fois après l'initialisation de l'image officielle
for _ in $(seq 1 30); do
  docker exec "$CONTAINER" pg_isready -q -U postgres && break
  sleep 1
done

run_sql() {   # run_sql <rôle> <mot de passe> <fichier>
  echo ">> $3 ($1)"
  MSYS_NO_PATHCONV=1 docker exec -e PGPASSWORD="$2" "$CONTAINER" \
    psql -X -q -h 127.0.0.1 -U "$1" -d immo -v ON_ERROR_STOP=1 -f "$3"
}

run_sql postgres   "$POSTGRES_PASSWORD"   /sql/00_extensions.sql
run_sql postgres   "$POSTGRES_PASSWORD"   /sql/01_roles.sql
run_sql immo_admin "$IMMO_ADMIN_PASSWORD" /sql/02_schema.sql
run_sql immo_admin "$IMMO_ADMIN_PASSWORD" /sql/03_views.sql
run_sql immo_admin "$IMMO_ADMIN_PASSWORD" /sql/06_app_schema.sql
echo "Base de test prête sur 127.0.0.1:${PORT}"
