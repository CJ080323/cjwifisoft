#!/bin/sh
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PROJECT_ROOT="$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)"
APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
ENV_FILE="$APP_ROOT/instance/pisowifi.env"
PYTHON_VENDOR="$APP_ROOT/.python"
PORTAL_IP="${PISO_PORTAL_IP:-10.0.0.1}"
PORTAL_PORT="${PISO_PORTAL_PORT:-80}"

log() {
  printf '[INFO] %s\n' "$1"
}

warn() {
  printf '[WARN] %s\n' "$1"
}

die() {
  printf '[ERROR] %s\n' "$1" >&2
  exit 1
}

install_pkg_if_available() {
  pkg="$1"
  required="${2:-0}"

  if opkg status "$pkg" >/dev/null 2>&1; then
    return 0
  fi

  if opkg list "$pkg" 2>/dev/null | grep -q "^$pkg -"; then
    opkg install "$pkg"
    return 0
  fi

  if [ "$required" = "1" ]; then
    warn "OpenWrt package '$pkg' was not found in enabled feeds."
  else
    warn "Optional OpenWrt package '$pkg' was not found in enabled feeds; skipping."
  fi
}

require_command() {
  cmd="$1"
  hint="$2"
  command -v "$cmd" >/dev/null 2>&1 || die "Missing command '$cmd'. $hint"
}

random_hex() {
  bytes="$1"
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex "$bytes"
    return
  fi
  hexdump -v -n "$bytes" -e '1/1 "%02x"' /dev/urandom
}

random_password() {
  random_hex 10
}

upsert_env_value() {
  key="$1"
  value="$2"
  mkdir -p "$(dirname "$ENV_FILE")"
  touch "$ENV_FILE"
  if grep -q "^${key}=" "$ENV_FILE" 2>/dev/null; then
    sed -i "s#^${key}=.*#${key}=${value}#" "$ENV_FILE"
  else
    printf '%s=%s\n' "$key" "$value" >> "$ENV_FILE"
  fi
}

env_file_value() {
  key="$1"
  grep "^${key}=" "$ENV_FILE" 2>/dev/null | tail -n1 | cut -d= -f2- || true
}

ensure_runtime_secrets() {
  secret_key="$(env_file_value PISO_SECRET_KEY)"
  admin_password="$(env_file_value PISO_ADMIN_PASSWORD)"
  license_seed="$(env_file_value CJ_LICENSE_SEED)"
  legacy_license_seed="$(env_file_value PISO_LICENSE_SECRET)"

  if [ -z "$secret_key" ] || [ "$secret_key" = "replace-with-random-secret" ] || [ "$secret_key" = "change-me-in-production" ]; then
    upsert_env_value PISO_SECRET_KEY "$(random_hex 32)"
    log "Generated secure PISO_SECRET_KEY"
  fi

  if [ -z "$admin_password" ] || [ "$admin_password" = "replace-with-strong-admin-password" ] || [ "$admin_password" = "admin123" ]; then
    upsert_env_value PISO_ADMIN_PASSWORD cjwifisoft
    log "Set default PISO_ADMIN_PASSWORD to cjwifisoft"
  fi

  if [ -z "$license_seed" ] && [ -n "$legacy_license_seed" ] && [ "$legacy_license_seed" != "replace-with-long-random-license-secret" ] && [ "$legacy_license_seed" != "080323wvffcil23ucjmarialyn" ]; then
    upsert_env_value CJ_LICENSE_SEED "$legacy_license_seed"
    license_seed="$legacy_license_seed"
    log "Migrated legacy PISO_LICENSE_SECRET to CJ_LICENSE_SEED"
  fi

  if [ -z "$license_seed" ] || [ "$license_seed" = "replace-with-long-random-license-secret" ] || [ "$license_seed" = "080323wvffcil23ucjmarialyn" ]; then
    upsert_env_value CJ_LICENSE_SEED "$(random_hex 32)"
    log "Generated secure CJ_LICENSE_SEED"
  fi
}

ensure_openwrt_env() {
  upsert_env_value PISO_APP_ROOT "$APP_ROOT"
  upsert_env_value PISO_DATABASE "$APP_ROOT/instance/piso.db"
  upsert_env_value PISO_SERVICE_BACKEND openwrt
  upsert_env_value PISO_PYTHON_BIN /usr/bin/python3
  upsert_env_value PISO_PORTAL_IP "$PORTAL_IP"
  upsert_env_value PISO_PORTAL_PORT "$PORTAL_PORT"
  upsert_env_value PISO_DNSMASQ_CONFIG /etc/dnsmasq.d/pisowifi.conf
  upsert_env_value PISO_DNSMASQ_LEASE_FILE /tmp/dhcp.leases
  upsert_env_value PISO_LOG_DIR /var/log/piso_wifi
  upsert_env_value PISO_GUNICORN_WORKERS "${PISO_GUNICORN_WORKERS:-2}"
  upsert_env_value PISO_IPTABLES_RULES ""
  upsert_env_value PISO_SYSCTL_FILE ""
}

sync_project_files() {
  mkdir -p "$APP_ROOT"
  if [ "$PROJECT_ROOT" = "$APP_ROOT" ]; then
    log "Project is already in $APP_ROOT; skipping file copy"
    return
  fi
  (
    cd "$PROJECT_ROOT"
    tar \
      --exclude='./.git' \
      --exclude='./instance' \
      --exclude='./.python' \
      --exclude='./.venv' \
      --exclude='./__pycache__' \
      --exclude='./app/__pycache__' \
      --exclude='./scripts/__pycache__' \
      --exclude='./deploy/out' \
      --exclude='./deploy/stage' \
      -cf - .
  ) | tar -xf - -C "$APP_ROOT"
}

python_import_check() {
  PYTHONPATH="$PYTHON_VENDOR:$APP_ROOT:${PYTHONPATH:-}" python3 - <<'PY'
import flask
import gunicorn
import werkzeug
print("python runtime ok")
PY
}

install_python_dependencies() {
  mkdir -p "$PYTHON_VENDOR"
  if python_import_check >/dev/null 2>&1; then
    log "Python runtime dependencies already import correctly"
    return
  fi

  log "Installing Python requirements into $PYTHON_VENDOR"
  if python3 -m pip install --no-cache-dir --target "$PYTHON_VENDOR" -r "$APP_ROOT/requirements-openwrt.txt"; then
    python_import_check >/dev/null 2>&1 || die "Python dependencies installed but import check failed."
    return
  fi

  warn "pip install failed; checking whether OpenWrt Python packages satisfy runtime imports."
  python_import_check >/dev/null 2>&1 || die "Install Python packages manually, then rerun: python3 -m pip install --target $PYTHON_VENDOR -r $APP_ROOT/requirements-openwrt.txt"
}

install_init_scripts() {
  for script in "$APP_ROOT"/openwrt/init.d/*; do
    name="$(basename "$script")"
    cp "$script" "/etc/init.d/$name"
    chmod 0755 "/etc/init.d/$name"
  done
}

enable_and_restart_services() {
  /etc/init.d/dnsmasq enable || true
  for service in piso-network piso-firewall piso-device-monitor piso-portal piso-session piso-coin; do
    "/etc/init.d/$service" enable
  done

  /etc/init.d/dnsmasq restart || true
  for service in piso-network piso-firewall piso-device-monitor piso-portal piso-session piso-coin; do
    "/etc/init.d/$service" restart
  done
}

if [ "$(id -u)" -ne 0 ]; then
  die "Run as root: sh openwrt/install.sh"
fi

[ -f /etc/openwrt_release ] || die "This installer is for OpenWrt. Use ./install.sh on Armbian/Debian."

log "Starting CJ Piso Wifi OpenWrt installation"
log "Application root: $APP_ROOT"
log "Portal bind address: $PORTAL_IP:$PORTAL_PORT"

log "Updating OpenWrt package lists"
opkg update

log "Installing OpenWrt runtime packages"
for pkg in bash python3 python3-pip python3-sqlite3 dnsmasq iptables iptables-mod-conntrack-extra iptables-mod-extra iptables-mod-ipopt kmod-ipt-conntrack kmod-ipt-nat kmod-sched-core tc ip-full curl ca-bundle; do
  install_pkg_if_available "$pkg" 1
done

for pkg in python3-flask python3-werkzeug python3-jinja2 python3-markupsafe python3-itsdangerous python3-click python3-blinker python3-gunicorn libgpiod gpiod; do
  install_pkg_if_available "$pkg" 0
done

require_command bash "Install the 'bash' package."
require_command python3 "Install the 'python3' package."
require_command iptables "Install the 'iptables' package and matching kernel modules."
require_command tc "Install the 'tc' package."

log "Copying project files to $APP_ROOT"
sync_project_files
mkdir -p "$APP_ROOT/instance" /var/log/piso_wifi /etc/dnsmasq.d

ensure_runtime_secrets
ensure_openwrt_env
install_python_dependencies

log "Running database migration/bootstrap"
PISO_APP_ROOT="$APP_ROOT" \
PISO_PYTHON_BIN=/usr/bin/python3 \
PYTHONPATH="$PYTHON_VENDOR:$APP_ROOT:${PYTHONPATH:-}" \
  bash "$APP_ROOT/scripts/db-migrate.sh"

log "Installing procd init scripts"
install_init_scripts

log "Bootstrapping OpenWrt network, dnsmasq, and firewall"
PISO_APP_ROOT="$APP_ROOT" \
PISO_SERVICE_BACKEND=openwrt \
PISO_PYTHON_BIN=/usr/bin/python3 \
PYTHONPATH="$PYTHON_VENDOR:$APP_ROOT:${PYTHONPATH:-}" \
  bash "$APP_ROOT/scripts/network-bootstrap.sh"

log "Enabling and restarting Piso Wifi services"
enable_and_restart_services

log "Installation complete"
log "Admin username: admin"
log "Admin password: admin/cjwifisoft unless overridden in $ENV_FILE"
log "Portal URL: http://$PORTAL_IP:$PORTAL_PORT/"
