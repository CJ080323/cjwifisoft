#!/bin/bash
set -euo pipefail

APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
exec "$APP_ROOT/.venv/bin/python" "$APP_ROOT/scripts/network_cli.py" detect
