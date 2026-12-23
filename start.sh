#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  echo "[TutorOS Paper] Creating Python virtual environment..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi

if [ ! -f "web/dist/index.html" ]; then
  echo "[TutorOS Paper] Building frontend..."
  (cd web && npm install && npm run build)
fi

echo "[TutorOS Paper] Starting local server at http://127.0.0.1:18799 ..."
exec .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 18799
