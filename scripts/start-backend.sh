#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"

if [ ! -d "$BACKEND_DIR/.venv" ]; then
  echo "Missing backend virtual environment. Run scripts/setup.sh first."
  exit 1
fi

# shellcheck disable=SC1091
source "$BACKEND_DIR/.venv/bin/activate"
cd "$ROOT_DIR"
exec uvicorn api.main:app --host 0.0.0.0 --port 8000 --app-dir backend
