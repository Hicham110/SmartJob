#!/usr/bin/env bash
# Démarre l'interface Streamlit : http://127.0.0.1:8501
set -euo pipefail
source "$(dirname "$0")/common.sh"
cd "$ROOT"
exec "$VENV/bin/streamlit" run interface/app.py --server.port "$UI_PORT" --server.address "${UI_HOST:-127.0.0.1}" \
  --browser.gatherUsageStats false "$@"
