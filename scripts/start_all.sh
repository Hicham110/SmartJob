#!/usr/bin/env bash
# Démarre backend, plateforme JADE et interface en arrière-plan (journaux dans logs/).
set -euo pipefail
source "$(dirname "$0")/common.sh"
cd "$ROOT"

wait_for() { # url, nom, délai
  for _ in $(seq 1 "${3:-60}"); do curl -sf -o /dev/null "$1" && { echo "    $2 prêt"; return 0; }; sleep 1; done
  echo "!! $2 ne répond pas ($1) — voir logs/"; return 1
}
start() { # nom, commande…
  local name=$1; shift
  if [[ -f "$RUN_DIR/$name.pid" ]] && kill -0 "$(cat "$RUN_DIR/$name.pid")" 2>/dev/null; then
    echo "==> $name déjà démarré (pid $(cat "$RUN_DIR/$name.pid"))"; return
  fi
  echo "==> Démarrage de $name"
  nohup "$@" > "$LOG_DIR/$name.out" 2>&1 &
  echo $! > "$RUN_DIR/$name.pid"
}

start backend bash scripts/start_backend.sh
wait_for "http://127.0.0.1:$BACKEND_PORT/health" "Backend FastAPI" 90
start jade bash scripts/start_jade.sh "$@"
wait_for "http://127.0.0.1:$JADE_GATEWAY_PORT/health" "Plateforme JADE" 60
start ui bash scripts/start_ui.sh --server.headless true
wait_for "http://127.0.0.1:$UI_PORT/_stcore/health" "Interface Streamlit" 60
cat <<MSG

SmartJob est démarré :
  Interface   http://127.0.0.1:$UI_PORT
  API (docs)  http://127.0.0.1:$BACKEND_PORT/docs
  JADE        http://127.0.0.1:$JADE_GATEWAY_PORT/health
Arrêt : scripts/stop_all.sh
MSG
