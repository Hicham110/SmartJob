#!/usr/bin/env bash
# Crée l'utilisateur et les bases PostgreSQL (si possible) puis les tables SmartJob.
#   scripts/init_db.sh           crée ce qui manque
#   scripts/init_db.sh --reset   supprime et recrée les tables
set -euo pipefail
source "$(dirname "$0")/common.sh"
cd "$ROOT"

DB_USER="${DB_USER:-smartjob}"; DB_PASS="${DB_PASS:-smartjob}"
if command -v psql >/dev/null && { [[ "$(id -u)" == "0" ]] && id postgres >/dev/null 2>&1; }; then
  echo "==> Création du rôle et des bases (via l'utilisateur postgres)"
  su postgres -c "psql -tc \"SELECT 1 FROM pg_roles WHERE rolname='$DB_USER'\" | grep -q 1 || psql -c \"CREATE USER $DB_USER WITH PASSWORD '$DB_PASS' CREATEDB;\""
  for db in smartjob smartjob_test; do
    su postgres -c "psql -tc \"SELECT 1 FROM pg_database WHERE datname='$db'\" | grep -q 1 || psql -c 'CREATE DATABASE $db OWNER $DB_USER;'"
  done
else
  echo "==> Création automatique du rôle impossible (droits). Si besoin, exécutez en tant qu'administrateur :"
  echo "    CREATE USER $DB_USER WITH PASSWORD '$DB_PASS' CREATEDB;"
  echo "    CREATE DATABASE smartjob OWNER $DB_USER; CREATE DATABASE smartjob_test OWNER $DB_USER;"
fi
echo "==> Création des tables"
"$PY" database/init_db.py "$@"
