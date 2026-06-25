#!/bin/bash
set -euo pipefail

ENV_FILE="${PISO_ENV_FILE:-/opt/pisowifi/instance/pisowifi.env}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "Missing environment file: $ENV_FILE" >&2
  exit 1
fi

set -a
. "$ENV_FILE"
set +a

ip link show "$PISO_WAN_INTERFACE" >/dev/null 2>&1 || { echo "WAN interface missing: $PISO_WAN_INTERFACE" >&2; exit 1; }
ip link show "$PISO_LAN_INTERFACE" >/dev/null 2>&1 || { echo "LAN interface missing: $PISO_LAN_INTERFACE" >&2; exit 1; }
ip route | awk '/^default / {print $5}' | grep -qx "$PISO_WAN_INTERFACE" || { echo "Default route is not on WAN interface $PISO_WAN_INTERFACE" >&2; exit 1; }
ip link set "$PISO_LAN_INTERFACE" up >/dev/null 2>&1 || true
ip -4 addr show dev "$PISO_LAN_INTERFACE" | grep -q "10.0.0.1/" || { echo "LAN interface $PISO_LAN_INTERFACE is missing gateway IP 10.0.0.1/24" >&2; exit 1; }
