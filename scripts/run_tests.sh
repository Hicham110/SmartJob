#!/usr/bin/env bash
# Exécute toute la suite de tests :
#   1. tests unitaires Python (modules IA, sans réseau) ;
#   2. tests d'intégration Python (API FastAPI + PostgreSQL de test) ;
#   3. tests Java (JSON + plateforme JADE réelle face à un backend simulé) ;
#   4. test de bout en bout (backend réel + JADE réel + PostgreSQL) : E2E=1 scripts/run_tests.sh
set -euo pipefail
source "$(dirname "$0")/common.sh"
cd "$ROOT"
echo "==> Tests Python (unitaires + intégration)"
"$PY" -m pytest tests/unit tests/integration -q "$@"
echo "==> Tests Java / JADE"
bash jade-mas/build.sh test
if [[ "${E2E:-0}" == "1" ]]; then
  echo "==> Test de bout en bout (workflow complet via JADE)"
  "$PY" -m pytest tests/e2e -q -s
fi
