#!/bin/bash
set -euo pipefail

ACTION="${1:-}"
IP="${2:-}"
RATE_UP="${3:-2mbit}"
RATE_DOWN="${4:-4mbit}"
LAN_IF="${PISO_LAN_INTERFACE:-eth1}"
WAN_IF="${PISO_WAN_INTERFACE:-eth0}"

ensure_root() {
  tc qdisc add dev "$LAN_IF" root handle 1: htb default 999 2>/dev/null || true
  tc qdisc add dev "$WAN_IF" root handle 1: htb default 999 2>/dev/null || true
  tc class add dev "$LAN_IF" parent 1: classid 1:999 htb rate 100mbit ceil 100mbit 2>/dev/null || true
  tc class add dev "$WAN_IF" parent 1: classid 1:999 htb rate 100mbit ceil 100mbit 2>/dev/null || true
  tc qdisc replace dev "$LAN_IF" parent 1:999 handle 1999: fq_codel 2>/dev/null || true
  tc qdisc replace dev "$WAN_IF" parent 1:999 handle 2999: fq_codel 2>/dev/null || true
}

authorize_ip() {
  local class_id
  class_id="$(echo "$IP" | awk -F. '{print $4}')"
  tc class replace dev "$WAN_IF" parent 1: classid 1:"$class_id" htb rate "$RATE_UP" ceil "$RATE_UP"
  tc class replace dev "$LAN_IF" parent 1: classid 1:"$class_id" htb rate "$RATE_DOWN" ceil "$RATE_DOWN"
  tc qdisc replace dev "$WAN_IF" parent 1:"$class_id" handle "${class_id}1": fq_codel 2>/dev/null || true
  tc qdisc replace dev "$LAN_IF" parent 1:"$class_id" handle "${class_id}2": fq_codel 2>/dev/null || true
  tc filter replace dev "$WAN_IF" protocol ip parent 1: prio 1 u32 match ip src "$IP"/32 flowid 1:"$class_id"
  tc filter replace dev "$LAN_IF" protocol ip parent 1: prio 1 u32 match ip dst "$IP"/32 flowid 1:"$class_id"
}

revoke_ip() {
  local class_id
  class_id="$(echo "$IP" | awk -F. '{print $4}')"
  tc filter delete dev "$WAN_IF" protocol ip parent 1: prio 1 u32 match ip src "$IP"/32 flowid 1:"$class_id" 2>/dev/null || true
  tc filter delete dev "$LAN_IF" protocol ip parent 1: prio 1 u32 match ip dst "$IP"/32 flowid 1:"$class_id" 2>/dev/null || true
  tc qdisc delete dev "$WAN_IF" parent 1:"$class_id" handle "${class_id}1": fq_codel 2>/dev/null || true
  tc qdisc delete dev "$LAN_IF" parent 1:"$class_id" handle "${class_id}2": fq_codel 2>/dev/null || true
  tc class delete dev "$WAN_IF" classid 1:"$class_id" 2>/dev/null || true
  tc class delete dev "$LAN_IF" classid 1:"$class_id" 2>/dev/null || true
}

case "$ACTION" in
  authorize)
    ensure_root
    authorize_ip
    ;;
  revoke)
    ensure_root
    revoke_ip
    ;;
  *)
    echo "Usage: $0 authorize <ip> <up> <down> | revoke <ip>"
    exit 1
    ;;
esac
