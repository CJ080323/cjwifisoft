#!/bin/bash
set -euo pipefail

APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
DB_PATH="${PISO_DATABASE:-$APP_ROOT/instance/piso.db}"
BACKUP_DIR="${PISO_BACKUP_DIR:-$APP_ROOT/backups}"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT_FILE="${1:-$BACKUP_DIR/piso-db-${STAMP}.sqlite3}"

mkdir -p "$BACKUP_DIR"

if [[ ! -f "$DB_PATH" ]]; then
  echo "[ERROR] Database not found: $DB_PATH" >&2
  exit 1
fi

if ! command -v sqlite3 >/dev/null 2>&1; then
  echo "[ERROR] sqlite3 is required for backup." >&2
  exit 1
fi

echo "[INFO] Creating SQLite online backup"
echo "[INFO] Source: $DB_PATH"
echo "[INFO] Target: $OUT_FILE"
sqlite3 "$DB_PATH" ".backup '$OUT_FILE'"

echo "[INFO] Backup complete: $OUT_FILE"
