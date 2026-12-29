#!/usr/bin/env bash
# Démarre le backend FastAPI (services IA + stockage). Documentation : http://127.0.0.1:8000/docs
set -euo pipefail
source "$(dirname "$0")/common.sh"
cd "$ROOT"
exec "$VENV/bin/uvicorn" smartjob_backend.main:app --host "${BACKEND_HOST:-127.0.0.1}" --port "$BACKEND_PORT" "$@"
