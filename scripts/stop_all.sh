#!/usr/bin/env bash
# Arrête les services lancés par start_all.sh.
source "$(dirname "$0")/common.sh"
for name in ui jade backend; do
  pidfile="$RUN_DIR/$name.pid"
  if [[ -f "$pidfile" ]]; then
    pid=$(cat "$pidfile")
    if kill -0 "$pid" 2>/dev/null; then
      pkill -TERM -P "$pid" 2>/dev/null || true
      kill "$pid" 2>/dev/null || true
      echo "==> $name arrêté (pid $pid)"
    fi
    rm -f "$pidfile"
  fi
done
