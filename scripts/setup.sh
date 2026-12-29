#!/usr/bin/env bash
# Installation complète : environnement Python, modèles spaCy, configuration, compilation JADE.
set -euo pipefail
source "$(dirname "$0")/common.sh"
cd "$ROOT"

echo "==> Environnement Python ($VENV)"
[[ -d "$VENV" ]] || python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip >/dev/null
"$VENV/bin/pip" install -r requirements.txt

echo "==> Modèles spaCy (FR + EN)"
"$PY" -m spacy download fr_core_news_sm || "$VENV/bin/pip" install \
  https://github.com/explosion/spacy-models/releases/download/fr_core_news_sm-3.8.0/fr_core_news_sm-3.8.0-py3-none-any.whl
"$PY" -m spacy download en_core_web_sm || "$VENV/bin/pip" install \
  https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl

if [[ "${WITH_OPTIONAL:-0}" == "1" ]]; then
  echo "==> Dépendances optionnelles (embeddings, Playwright)"
  "$VENV/bin/pip" install -r requirements-optional.txt
  "$PY" -m playwright install chromium || true
fi

[[ -f .env ]] || { cp .env.example .env; echo "==> .env créé depuis .env.example (à adapter)"; }

echo "==> Compilation du système multi-agents JADE"
bash jade-mas/build.sh

command -v tesseract >/dev/null || echo "!! Tesseract absent : l'OCR des PDF scannés sera désactivé (apt install tesseract-ocr tesseract-ocr-fra)"
echo "Installation terminée. Étape suivante : scripts/init_db.sh puis scripts/start_all.sh"
