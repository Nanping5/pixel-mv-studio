#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
export PYTHONDONTWRITEBYTECODE=1
PORT="${PORT:-8000}"
echo "Starting Pixel MV Studio Backend on http://127.0.0.1:${PORT}"
exec python3 -m uvicorn backend.main:app --host 127.0.0.1 --port "${PORT}" --workers 1
