#!/bin/bash
set -euo pipefail

APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
ENV_FILE="$APP_ROOT/instance/pisowifi.env"
PYTHON_BIN="${PISO_PYTHON_BIN:-$APP_ROOT/.venv/bin/python}"
SERVICE_BACKEND="${PISO_SERVICE_BACKEND:-systemd}"
LAST_SIGNATURE=""

if [[ ! -x "$PYTHON_BIN" ]]; then
  PYTHON_BIN="$(command -v python3)"
fi

load_runtime_env() {
  if [[ -f "$ENV_FILE" ]]; then
    set -a
    # shellcheck disable=SC1090
    . "$ENV_FILE"
    set +a
  fi
}

restart_dependents() {
  if [[ "$SERVICE_BACKEND" == "openwrt" ]]; then
    /etc/init.d/dnsmasq restart >/dev/null 2>&1 || true
    /etc/init.d/piso-firewall restart >/dev/null 2>&1 || true
    /etc/init.d/piso-device-monitor restart >/dev/null 2>&1 || true
    /etc/init.d/piso-portal restart >/dev/null 2>&1 || true
    /etc/init.d/piso-session restart >/dev/null 2>&1 || true
    return
  fi
  systemctl try-restart dnsmasq >/dev/null 2>&1 || true
  systemctl try-restart piso-firewall.service >/dev/null 2>&1 || true
  systemctl try-restart piso-device-monitor.service >/dev/null 2>&1 || true
  systemctl try-restart piso-portal.service >/dev/null 2>&1 || true
  systemctl try-restart piso-session.service >/dev/null 2>&1 || true
}

while true; do
  load_runtime_env
  if detection="$("$PYTHON_BIN" "$APP_ROOT/scripts/network_cli.py" detect 2>/dev/null)"; then
    eval "$detection"
    signature="${WAN_INTERFACE}:${LAN_INTERFACE}"
    if [[ ! -f "$ENV_FILE" ]] || [[ "$signature" != "$LAST_SIGNATURE" ]] || ! "$APP_ROOT/scripts/validate_interfaces.sh" >/dev/null 2>&1; then
      PISO_APP_ROOT="$APP_ROOT" "$APP_ROOT/scripts/network-bootstrap.sh" >/dev/null
      LAST_SIGNATURE="$signature"
      restart_dependents
    fi
  fi
  sleep 5
done
