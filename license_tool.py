#!/bin/bash
set -euo pipefail

APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
VENV="${PISO_VENV:-$APP_ROOT/.venv}"
PYTHON_BIN="${PISO_PYTHON_BIN:-$VENV/bin/python}"

if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3 || true)"
fi

if [[ -z "$PYTHON_BIN" || ! -x "$PYTHON_BIN" ]]; then
  echo "[ERROR] Python not found. Set PISO_PYTHON_BIN or install python3." >&2
  exit 1
fi

if [[ -f "$APP_ROOT/instance/pisowifi.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  . "$APP_ROOT/instance/pisowifi.env"
  set +a
fi

echo "[INFO] Running schema migration/bootstrap via Flask app init"
cd "$APP_ROOT"
"$PYTHON_BIN" - <<'PY'
from app import create_app
create_app()
print("[INFO] Database schema check/migration complete.")
PY
