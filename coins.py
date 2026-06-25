#!/bin/bash
set -euo pipefail

APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
LOG_DIR="${PISO_SOAK_LOG_DIR:-$APP_ROOT/instance/logs}"
PORTAL_IP="${PISO_PORTAL_IP:-10.0.0.1}"
PORTAL_PORT="${PISO_PORTAL_PORT:-80}"
DURATION_HOURS="${PISO_SOAK_DURATION_HOURS:-48}"
INTERVAL_SECONDS="${PISO_SOAK_INTERVAL_SECONDS:-30}"
REQUEST_TIMEOUT_SECONDS="${PISO_SOAK_REQUEST_TIMEOUT_SECONDS:-4}"
SERVICES=(
  "dnsmasq"
  "piso-network.service"
  "piso-firewall.service"
  "piso-device-monitor.service"
  "piso-portal.service"
  "piso-session.service"
  "piso-coin.service"
)

STAMP="$(date +%Y%m%d-%H%M%S)"
LOG_FILE="$LOG_DIR/soak-test-${STAMP}.log"
SUMMARY_FILE="$LOG_DIR/soak-test-${STAMP}.summary"
RUN_SECONDS=$((DURATION_HOURS * 3600))
END_EPOCH=$(( $(date +%s) + RUN_SECONDS ))

PASS_COUNT=0
WARN_COUNT=0
FAIL_COUNT=0
ITERATION=0

mkdir -p "$LOG_DIR"

log_line() {
  local level="$1"
  local message="$2"
  local ts
  ts="$(date '+%Y-%m-%d %H:%M:%S')"
  printf '%s [%s] %s\n' "$ts" "$level" "$message" | tee -a "$LOG_FILE"
}

pass() {
  PASS_COUNT=$((PASS_COUNT + 1))
  log_line "PASS" "$1"
}

warn() {
  WARN_COUNT=$((WARN_COUNT + 1))
  log_line "WARN" "$1"
}

fail() {
  FAIL_COUNT=$((FAIL_COUNT + 1))
  log_line "FAIL" "$1"
}

check_command() {
  local cmd="$1"
  if command -v "$cmd" >/dev/null 2>&1; then
    pass "Command available: $cmd"
  else
    fail "Missing command: $cmd"
  fi
}

check_service() {
  local svc="$1"
  if systemctl is-active --quiet "$svc"; then
    pass "Service active: $svc"
  else
    fail "Service inactive: $svc"
  fi
}

check_http() {
  local path="$1"
  local expected="$2"
  local url="http://${PORTAL_IP}:${PORTAL_PORT}${path}"
  local status
  status="$(curl -s -o /dev/null -w '%{http_code}' --max-time "$REQUEST_TIMEOUT_SECONDS" "$url" 2>/dev/null || true)"
  if [[ "$status" == "$expected" ]]; then
    pass "HTTP ${status} ${path}"
  elif [[ -z "$status" || "$status" == "000" ]]; then
    fail "HTTP unreachable ${path}"
  else
    warn "HTTP ${status} ${path} (expected ${expected})"
  fi
}

check_api_json() {
  local path="$1"
  local required_key="$2"
  local url="http://${PORTAL_IP}:${PORTAL_PORT}${path}"
  local payload
  payload="$(curl -s --max-time "$REQUEST_TIMEOUT_SECONDS" "$url" 2>/dev/null || true)"
  if [[ -z "$payload" ]]; then
    fail "API empty response: ${path}"
    return
  fi
  if echo "$payload" | grep -q "\"${required_key}\""; then
    pass "API key present (${required_key}) in ${path}"
  else
    warn "API key missing (${required_key}) in ${path}"
  fi
}

if [[ -f "$APP_ROOT/instance/pisowifi.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  . "$APP_ROOT/instance/pisowifi.env"
  set +a
  PORTAL_IP="${PISO_PORTAL_IP:-$PORTAL_IP}"
  PORTAL_PORT="${PISO_PORTAL_PORT:-$PORTAL_PORT}"
fi

log_line "INFO" "Starting soak test"
log_line "INFO" "Duration hours: ${DURATION_HOURS}"
log_line "INFO" "Interval seconds: ${INTERVAL_SECONDS}"
log_line "INFO" "Portal target: http://${PORTAL_IP}:${PORTAL_PORT}"
log_line "INFO" "Log file: ${LOG_FILE}"

check_command curl
check_command systemctl
check_command iptables
check_command tc

while [[ "$(date +%s)" -lt "$END_EPOCH" ]]; do
  ITERATION=$((ITERATION + 1))
  log_line "INFO" "Iteration ${ITERATION} started"

  for svc in "${SERVICES[@]}"; do
    check_service "$svc"
  done

  check_http "/" "200"
  check_http "/generate_204" "302"
  check_http "/hotspot-detect.html" "302"
  check_http "/ncsi.txt" "302"
  check_http "/connecttest.txt" "302"

  check_api_json "/api/device" "device"
  check_api_json "/api/coin-status" "coin_totals"

  if tc qdisc show >/dev/null 2>&1; then
    pass "tc qdisc query ok"
  else
    fail "tc qdisc query failed"
  fi

  if iptables -S FORWARD >/dev/null 2>&1; then
    pass "iptables FORWARD query ok"
  else
    fail "iptables FORWARD query failed"
  fi

  sleep "$INTERVAL_SECONDS"
done

{
  echo "CJ Piso Wifi Soak Test Summary"
  echo "Started: $STAMP"
  echo "Duration (hours): $DURATION_HOURS"
  echo "Interval (seconds): $INTERVAL_SECONDS"
  echo "Pass: $PASS_COUNT"
  echo "Warn: $WARN_COUNT"
  echo "Fail: $FAIL_COUNT"
  echo "Log: $LOG_FILE"
} | tee "$SUMMARY_FILE"

log_line "INFO" "Summary written to $SUMMARY_FILE"

if [[ "$FAIL_COUNT" -gt 0 ]]; then
  exit 1
fi
exit 0
