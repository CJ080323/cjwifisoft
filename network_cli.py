#!/bin/bash
set -euo pipefail

APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
DB_PATH="${PISO_DATABASE:-$APP_ROOT/instance/piso.db}"
BACKUP_DIR="${PISO_BACKUP_DIR:-$APP_ROOT/backups}"
PRE_RESTORE_STAMP="$(date +%Y%m%d-%H%M%S)"

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <backup-file.sqlite3> [--yes]" >&2
  exit 1
fi

BACKUP_FILE="$1"
CONFIRM="${2:-}"

if [[ "$CONFIRM" != "--yes" ]]; then
  echo "[ERROR] Restore is destructive. Re-run with --yes to continue." >&2
  exit 1
fi

if [[ ! -f "$BACKUP_FILE" ]]; then
  echo "[ERROR] Backup file not found: $BACKUP_FILE" >&2
  exit 1
fi

if ! command -v sqlite3 >/dev/null 2>&1; then
  echo "[ERROR] sqlite3 is required for restore." >&2
  exit 1
fi

mkdir -p "$(dirname "$DB_PATH")" "$BACKUP_DIR"

if [[ -f "$DB_PATH" ]]; then
  PRE_RESTORE_BACKUP="$BACKUP_DIR/pre-restore-${PRE_RESTORE_STAMP}.sqlite3"
  echo "[INFO] Creating pre-restore safety backup: $PRE_RESTORE_BACKUP"
  sqlite3 "$DB_PATH" ".backup '$PRE_RESTORE_BACKUP'"
fi

echo "[INFO] Stopping Piso services for clean restore"
systemctl stop piso-portal.service piso-session.service piso-coin.service piso-firewall.service piso-device-monitor.service piso-network.service dnsmasq || true

TMP_DB="${DB_PATH}.restore.tmp"
rm -f "$TMP_DB"
cp "$BACKUP_FILE" "$TMP_DB"
mv "$TMP_DB" "$DB_PATH"

echo "[INFO] Running migration after restore"
"$APP_ROOT/scripts/db-migrate.sh"

echo "[INFO] Restarting Piso services"
systemctl start piso-network.service piso-firewall.service piso-device-monitor.service dnsmasq piso-portal.service piso-session.service piso-coin.service

echo "[INFO] Restore complete from: $BACKUP_FILE"
