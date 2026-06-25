#!/bin/bash
set -euo pipefail

ACTION="${1:-}"

base_init() {
  local wan_if="$1"
  local lan_if="$2"
  local portal_ip="$3"
  local portal_port="$4"

  iptables -t nat -N PISO_PORTAL 2>/dev/null || true
  iptables -t nat -N PISO_AUTH_BYPASS 2>/dev/null || true
  iptables -N PISO_FILTER 2>/dev/null || true
  iptables -N PISO_AUTH 2>/dev/null || true
  iptables -N PISO_INPUT 2>/dev/null || true

  iptables -t nat -F PISO_PORTAL
  iptables -t nat -F PISO_AUTH_BYPASS
  iptables -F PISO_FILTER
  iptables -F PISO_AUTH
  iptables -F PISO_INPUT
  iptables -P FORWARD DROP
  iptables -t nat -C PREROUTING -i "$lan_if" -j PISO_PORTAL 2>/dev/null || iptables -t nat -A PREROUTING -i "$lan_if" -j PISO_PORTAL
  iptables -C FORWARD -i "$lan_if" -j PISO_FILTER 2>/dev/null || iptables -A FORWARD -i "$lan_if" -j PISO_FILTER
  iptables -C INPUT -j PISO_INPUT 2>/dev/null || iptables -I INPUT 1 -j PISO_INPUT

  iptables -t nat -A PISO_PORTAL -j PISO_AUTH_BYPASS
  iptables -t nat -A PISO_PORTAL -p udp --dport 53 -j DNAT --to-destination "$portal_ip":53
  iptables -t nat -A PISO_PORTAL -p tcp --dport 53 -j DNAT --to-destination "$portal_ip":53
  iptables -t nat -A PISO_PORTAL -p tcp --dport 80 -j REDIRECT --to-ports "$portal_port"

  iptables -A PISO_INPUT -i lo -j ACCEPT
  iptables -A PISO_INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
  iptables -A PISO_INPUT -i "$lan_if" -p udp --dport 67 -j ACCEPT
  iptables -A PISO_INPUT -i "$lan_if" -p udp --dport 53 -j ACCEPT
  iptables -A PISO_INPUT -i "$lan_if" -p tcp --dport 53 -j ACCEPT
  iptables -A PISO_INPUT -i "$lan_if" -p tcp --dport 80 -j ACCEPT
  iptables -A PISO_INPUT -i "$lan_if" -p tcp --dport "$portal_port" -j ACCEPT
  iptables -A PISO_INPUT -i "$wan_if" -p udp --dport 53 -j DROP
  iptables -A PISO_INPUT -i "$wan_if" -p tcp --dport 53 -j DROP
  iptables -A PISO_INPUT -i "$wan_if" -p tcp --dport 80 -j DROP
  iptables -A PISO_INPUT -i "$wan_if" -p tcp --dport "$portal_port" -j DROP
  iptables -A PISO_INPUT -j RETURN

  iptables -A PISO_FILTER -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
  iptables -A PISO_FILTER -d "$portal_ip"/32 -j ACCEPT
  iptables -A PISO_FILTER -p udp --dport 53 -j ACCEPT
  iptables -A PISO_FILTER -p tcp --dport 53 -j ACCEPT
  iptables -A PISO_FILTER -p tcp -d "$portal_ip" --dport "$portal_port" -j ACCEPT
  iptables -A PISO_FILTER -p tcp -d "$portal_ip" --dport 80 -j ACCEPT
  iptables -A PISO_FILTER -p udp --dport 53 -d 8.8.8.8 -j DROP
  iptables -A PISO_FILTER -p udp --dport 53 -d 1.1.1.1 -j DROP
  iptables -A PISO_FILTER -p udp --dport 53 -d 9.9.9.9 -j DROP
  iptables -A PISO_FILTER -p tcp --dport 53 -d 8.8.8.8 -j DROP
  iptables -A PISO_FILTER -p tcp --dport 53 -d 1.1.1.1 -j DROP
  iptables -A PISO_FILTER -p tcp --dport 53 -d 9.9.9.9 -j DROP
  iptables -A PISO_FILTER -p udp --dport 1194 -j DROP
  iptables -A PISO_FILTER -p udp --dport 51820 -j DROP
  iptables -A PISO_FILTER -j PISO_AUTH
  iptables -A PISO_FILTER -j REJECT

  sysctl -w net.ipv4.ip_forward=1 >/dev/null
  iptables -t nat -C POSTROUTING -o "$wan_if" -j MASQUERADE 2>/dev/null || iptables -t nat -A POSTROUTING -o "$wan_if" -j MASQUERADE
}

authorize() {
  local mac="$1"
  local ip="$2"
  iptables -t nat -C PISO_AUTH_BYPASS -m mac --mac-source "$mac" -s "$ip" -j RETURN 2>/dev/null || iptables -t nat -I PISO_AUTH_BYPASS 1 -m mac --mac-source "$mac" -s "$ip" -j RETURN
  iptables -C PISO_AUTH -m mac --mac-source "$mac" -s "$ip" -j ACCEPT 2>/dev/null || iptables -I PISO_AUTH 1 -m mac --mac-source "$mac" -s "$ip" -j ACCEPT
}

revoke() {
  local mac="$1"
  local ip="$2"
  while iptables -t nat -C PISO_AUTH_BYPASS -m mac --mac-source "$mac" -s "$ip" -j RETURN 2>/dev/null; do
    iptables -t nat -D PISO_AUTH_BYPASS -m mac --mac-source "$mac" -s "$ip" -j RETURN
  done
  while iptables -C PISO_AUTH -m mac --mac-source "$mac" -s "$ip" -j ACCEPT 2>/dev/null; do
    iptables -D PISO_AUTH -m mac --mac-source "$mac" -s "$ip" -j ACCEPT
  done
}

case "$ACTION" in
  init)
    base_init "${2:-eth0}" "${3:-eth1}" "${4:-10.0.0.1}" "${5:-80}"
    ;;
  authorize)
    authorize "${2:?mac required}" "${3:?ip required}"
    ;;
  revoke)
    revoke "${2:?mac required}" "${3:?ip required}"
    ;;
  *)
    echo "Usage: $0 init <wan_if> <lan_if> <portal_ip> <portal_port> | authorize <mac> <ip> | revoke <mac> <ip>"
    exit 1
    ;;
esac
