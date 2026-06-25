#!/bin/bash
set -euo pipefail

APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
INSTANCE_DIR="$APP_ROOT/instance"
SERVICE_BACKEND="${PISO_SERVICE_BACKEND:-systemd}"
PYTHON_BIN="${PISO_PYTHON_BIN:-$APP_ROOT/.venv/bin/python}"
DNSMASQ_CONFIG="${PISO_DNSMASQ_CONFIG:-/etc/dnsmasq.d/pisowifi.conf}"
SYSCTL_FILE="${PISO_SYSCTL_FILE:-/etc/sysctl.d/99-pisowifi.conf}"
IPTABLES_RULES="${PISO_IPTABLES_RULES:-/etc/iptables/rules.v4}"
PORTAL_IP="${PISO_PORTAL_IP:-10.0.0.1}"
PORTAL_PORT="${PISO_PORTAL_PORT:-80}"
DHCP_RANGE_START="${PISO_DHCP_RANGE_START:-10.0.0.10}"
DHCP_RANGE_END="${PISO_DHCP_RANGE_END:-10.0.0.200}"

if [[ "$SERVICE_BACKEND" == "openwrt" ]]; then
  PYTHON_BIN="${PISO_PYTHON_BIN:-$(command -v python3)}"
  DNSMASQ_CONFIG="${PISO_DNSMASQ_CONFIG:-/etc/dnsmasq.d/pisowifi.conf}"
  SYSCTL_FILE="${PISO_SYSCTL_FILE:-}"
  IPTABLES_RULES="${PISO_IPTABLES_RULES:-}"
fi

mkdir -p "$INSTANCE_DIR" "$(dirname "$DNSMASQ_CONFIG")"
if [[ -n "$SYSCTL_FILE" ]]; then
  mkdir -p "$(dirname "$SYSCTL_FILE")"
fi
if [[ -n "$IPTABLES_RULES" ]]; then
  mkdir -p "$(dirname "$IPTABLES_RULES")"
fi

if [[ -f "$INSTANCE_DIR/pisowifi.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  . "$INSTANCE_DIR/pisowifi.env"
  set +a
  PORTAL_IP="${PISO_PORTAL_IP:-$PORTAL_IP}"
  PORTAL_PORT="${PISO_PORTAL_PORT:-$PORTAL_PORT}"
  DHCP_RANGE_START="${PISO_DHCP_RANGE_START:-$DHCP_RANGE_START}"
  DHCP_RANGE_END="${PISO_DHCP_RANGE_END:-$DHCP_RANGE_END}"
fi

eval "$(PYTHONPATH="${PYTHONPATH:-}" "$PYTHON_BIN" "$APP_ROOT/scripts/network_cli.py" configure)"

: "${WAN_INTERFACE:?WAN interface detection failed}"
: "${LAN_INTERFACE:?LAN interface detection failed}"

if [[ -n "$SYSCTL_FILE" ]]; then
  cat > "$SYSCTL_FILE" <<EOF
net.ipv4.ip_forward=1
net.ipv4.conf.all.rp_filter=0
net.ipv4.conf.default.rp_filter=0
EOF
  sysctl --system >/dev/null
else
  sysctl -w net.ipv4.ip_forward=1 >/dev/null
  sysctl -w net.ipv4.conf.all.rp_filter=0 >/dev/null 2>&1 || true
  sysctl -w net.ipv4.conf.default.rp_filter=0 >/dev/null 2>&1 || true
fi

cat > "$DNSMASQ_CONFIG" <<EOF
interface=$LAN_INTERFACE
bind-interfaces
domain-needed
bogus-priv
listen-address=127.0.0.1,$PORTAL_IP
dhcp-range=$DHCP_RANGE_START,$DHCP_RANGE_END,255.255.255.0,12h
dhcp-option=3,$PORTAL_IP
dhcp-option=6,$PORTAL_IP
dhcp-authoritative
server=1.1.1.1
server=8.8.8.8
address=/connectivitycheck.gstatic.com/$PORTAL_IP
address=/clients3.google.com/$PORTAL_IP
address=/captive.apple.com/$PORTAL_IP
address=/www.apple.com/$PORTAL_IP
address=/msftconnecttest.com/$PORTAL_IP
address=/www.msftconnecttest.com/$PORTAL_IP
address=/msftncsi.com/$PORTAL_IP
address=/www.msftncsi.com/$PORTAL_IP
dhcp-leasefile=/var/lib/misc/dnsmasq.leases
log-dhcp
EOF

if [[ "$SERVICE_BACKEND" == "openwrt" ]] && command -v uci >/dev/null 2>&1; then
  config_dir="$(dirname "$DNSMASQ_CONFIG")"
  if ! uci -q show dhcp.@dnsmasq[0].confdir | grep -Fq "$config_dir"; then
    uci add_list dhcp.@dnsmasq[0].confdir="$config_dir" >/dev/null
    uci commit dhcp
  fi
fi

"$APP_ROOT/scripts/portal-iptables.sh" init "$WAN_INTERFACE" "$LAN_INTERFACE" "$PORTAL_IP" "$PORTAL_PORT"
if [[ -n "$IPTABLES_RULES" ]]; then
  iptables-save > "$IPTABLES_RULES" || true
fi
if [[ "$SERVICE_BACKEND" == "openwrt" ]]; then
  /etc/init.d/dnsmasq restart || true
else
  systemctl restart dnsmasq || true
fi

echo "WAN_INTERFACE=$WAN_INTERFACE"
echo "LAN_INTERFACE=$LAN_INTERFACE"
