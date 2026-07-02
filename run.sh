#!/usr/bin/env bash
# One-command local run. Creates a venv, installs deps, launches the app.
set -e
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "→ Creating virtual environment…"
  python3 -m venv .venv
fi
source .venv/bin/activate

echo "→ Installing dependencies…"
pip install -q --upgrade pip
pip install -q -r requirements.txt

HOST="${APP_HOST:-127.0.0.1}"
PORT="${APP_PORT:-8000}"
echo "→ Starting EstateAI at http://${HOST}:${PORT}"
exec uvicorn app.main:app --host "$HOST" --port "$PORT" --reload
