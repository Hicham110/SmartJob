#!/usr/bin/env bash
# Variables communes aux scripts SmartJob (sourcé par les autres scripts).
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export SMARTJOB_HOME="$ROOT"
VENV="${SMARTJOB_VENV:-$ROOT/.venv}"
PY="$VENV/bin/python"
export PYTHONPATH="$ROOT/config:$ROOT/database:$ROOT/python-ai:$ROOT/backend:$ROOT/interface${PYTHONPATH:+:$PYTHONPATH}"
RUN_DIR="$ROOT/.run"
LOG_DIR="$ROOT/logs"
mkdir -p "$RUN_DIR" "$LOG_DIR"
# Chargement de .env (sans écraser les variables déjà définies)
if [[ -f "$ROOT/.env" ]]; then
  while IFS='=' read -r key value; do
    [[ -z "$key" || "$key" =~ ^# ]] && continue
    key="$(echo "$key" | xargs)"
    [[ -z "${!key:-}" ]] && export "$key=$(echo "$value" | sed -e 's/^ *//' -e 's/ *$//' -e 's/^"\(.*\)"$/\1/')"
  done < <(grep -v '^\s*#' "$ROOT/.env" | grep '=')
fi
BACKEND_PORT="${BACKEND_PORT:-8000}"
JADE_GATEWAY_PORT="${JADE_GATEWAY_PORT:-8090}"
UI_PORT="${UI_PORT:-8501}"
JAVA_OPTS="${JAVA_OPTS:-} -Dfile.encoding=UTF-8 -Dstdout.encoding=UTF-8 -Dstderr.encoding=UTF-8 -Dsmartjob.home=$ROOT -Djava.util.logging.config.file=$ROOT/jade-mas/logging.properties"
