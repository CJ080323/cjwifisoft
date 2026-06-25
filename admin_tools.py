#!/bin/bash
set -u

APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
ENV_FILE="${PISO_ENV_FILE:-$APP_ROOT/instance/pisowifi.env}"
PORTAL_IP="${PISO_PORTAL_IP:-10.0.0.1}"
PORTAL_PORT="${PISO_PORTAL_PORT:-80}"

PASS_COUNT=0
WARN_COUNT=0
FAIL_COUNT=0

say_pass() {
  PASS_COUNT=$((PASS_COUNT + 1))
  printf '[PASS] %s\n' "$1"
}

say_warn() {
  WARN_COUNT=$((WARN_COUNT + 1))
  printf '[WARN] %s\n' "$1"
}

say_fail() {
  FAIL_COUNT=$((FAIL_COUNT + 1))
  printf '[FAIL] %s\n' "$1"
}

check_command() {
  local cmd="$1"
  if command -v "$cmd" >/dev/null 2>&1; then
    say_pass "Command available: $cmd"
  else
    say_fail "Missing command: $cmd"
  fi
}

check_service_active() {
  local unit="$1"
  if systemctl is-active --quiet "$unit"; then
    say_pass "Service active: $unit"
  else
    say_fail "Service not active: $unit"
  fi
}

check_service_enabled() {
  local unit="$1"
  if systemctl is-enabled --quiet "$unit"; then
    say_pass "Service enabled: $unit"
  else
    say_warn "Service not enabled at boot: $unit"
  fi
}

check_endpoint_status() {
  local path="$1"
  local expected="$2"
  local url="http://${PORTAL_IP}:${PORTAL_PORT}${path}"
  local status
  status="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$url" 2>/dev/null || true)"
  if [[ "$status" == "$expected" ]]; then
    say_pass "Endpoint ${path} returned HTTP ${status}"
  elif [[ -z "$status" || "$status" == "000" ]]; then
    say_fail "Endpoint ${path} unreachable"
  else
    say_warn "Endpoint ${path} returned HTTP ${status} (expected ${expected})"
  fi
}

check_iptables_chain() {
  local chain="$1"
  if iptables -S "$chain" >/dev/null 2>&1; then
    say_pass "iptables chain exists: $chain"
  else
    say_warn "iptables chain missing: $chain"
  fi
}

check_env_equals() {
  local key="$1"
  local expected="$2"
  local actual="${!key-}"
  if [[ "$actual" == "$expected" ]]; then
    say_pass "Environment ${key}=${expected}"
  elif [[ -z "$actual" ]]; then
    say_fail "Environment ${key} is not set (expected ${expected})"
  else
    say_fail "Environment ${key}=${actual} (expected ${expected})"
  fi
}

check_env_absent() {
  local key="$1"
  if [[ -z "${!key+x}" ]]; then
    say_pass "Legacy environment absent: $key"
  else
    say_fail "Legacy environment still set: ${key}=${!key}"
  fi
}

printf 'CJ Piso Wifi Post-Install Verifier\n'
printf 'App root: %s\n' "$APP_ROOT"
printf 'Env file: %s\n' "$ENV_FILE"
printf 'Portal target: http://%s:%s\n\n' "$PORTAL_IP" "$PORTAL_PORT"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$ENV_FILE"
  set +a
  PORTAL_IP="${PISO_PORTAL_IP:-$PORTAL_IP}"
  PORTAL_PORT="${PISO_PORTAL_PORT:-$PORTAL_PORT}"
  say_pass "Loaded environment file: $ENV_FILE"
else
  say_warn "Environment file not found: $ENV_FILE"
fi

printf '\n[1/7] Command checks\n'
check_command dnsmasq
check_command iptables
check_command tc
check_command systemctl
check_command curl

printf '\n[2/7] File and app checks\n'
if [[ -x "$APP_ROOT/.venv/bin/gunicorn" ]]; then
  say_pass "Gunicorn found at $APP_ROOT/.venv/bin/gunicorn"
else
  say_fail "Gunicorn not found at $APP_ROOT/.venv/bin/gunicorn"
fi

if [[ -f "$APP_ROOT/instance/piso.db" ]]; then
  say_pass "Database found: $APP_ROOT/instance/piso.db"
else
  say_fail "Database missing: $APP_ROOT/instance/piso.db"
fi

printf '\n[3/7] Runtime configuration checks\n'
check_env_equals PISO_COIN_BOARD_PIN 3
check_env_equals PISO_RELAY_BOARD_PIN 5
check_env_absent PISO_COIN_GPIO_LINE
check_env_absent PISO_RELAY_GPIO_LINE
check_env_absent PISO_COIN_BEEP_GPIO_LINE

printf '\n[4/7] Service active checks\n'
check_service_active dnsmasq
check_service_active piso-network.service
check_service_active piso-firewall.service
check_service_active piso-device-monitor.service
check_service_active piso-portal.service
check_service_active piso-session.service
check_service_active piso-coin.service

printf '\n[5/7] Service boot-enable checks\n'
check_service_enabled dnsmasq
check_service_enabled piso-network.service
check_service_enabled piso-firewall.service
check_service_enabled piso-device-monitor.service
check_service_enabled piso-portal.service
check_service_enabled piso-session.service
check_service_enabled piso-coin.service

printf '\n[6/7] Firewall and shaping checks\n'
check_iptables_chain FORWARD
check_iptables_chain PREROUTING
if tc qdisc show >/dev/null 2>&1; then
  say_pass "tc is responding"
else
  say_fail "tc qdisc query failed"
fi

printf '\n[7/7] Captive endpoint checks\n'
check_endpoint_status "/" "200"
check_endpoint_status "/generate_204" "302"
check_endpoint_status "/hotspot-detect.html" "302"
check_endpoint_status "/ncsi.txt" "302"
check_endpoint_status "/connecttest.txt" "302"

printf '\nSummary: %s pass, %s warn, %s fail\n' "$PASS_COUNT" "$WARN_COUNT" "$FAIL_COUNT"
if [[ "$FAIL_COUNT" -gt 0 ]]; then
  exit 1
fi
exit 0
