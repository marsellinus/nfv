#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

HOST="${WEB_CONTROL_HOST:-0.0.0.0}"
PORT="${WEB_CONTROL_PORT:-5050}"

if [[ -n "${VIRTUAL_ENV:-}" ]]; then
  PY_BIN="$VIRTUAL_ENV/bin/python"
else
  PY_BIN="python3"
fi

echo "Starting web control on ${HOST}:${PORT}"
WEB_CONTROL_HOST="$HOST" WEB_CONTROL_PORT="$PORT" "$PY_BIN" web_control/app.py
