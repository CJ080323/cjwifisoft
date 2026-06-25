#!/bin/bash
set -euo pipefail

APP_ROOT="/opt/pisowifi"
VENV="$APP_ROOT/.venv"
APP_USER="pisowifi"
PORTAL_IP="${PISO_PORTAL_IP:-10.0.0.1}"
PORTAL_PORT="${PISO_PORTAL_PORT:-80}"
ENV_FILE="$APP_ROOT/instance/pisowifi.env"

STEP=0

log() {
  printf '[INFO] %s\n' "$1"
}

warn() {
  printf '[WARN] %s\n' "$1"
}

random_hex() {
  local bytes="$1"
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex "$bytes"
    return
  fi
  if [[ -r /dev/urandom ]]; then
    od -An -N "$bytes" -tx1 /dev/urandom | tr -d ' \n'
    return
  fi
  "$VENV/bin/python" - <<PY
import secrets
print(secrets.token_hex($bytes))
PY
}

random_password() {
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -base64 24 | tr -d '=+/' | cut -c1-20
    return
  fi
  "$VENV/bin/python" - <<'PY'
import secrets
import string
alphabet = string.ascii_letters + string.digits + "-_"
print("".join(secrets.choice(alphabet) for _ in range(20)))
PY
}

section() {
  STEP=$((STEP + 1))
  printf '\n[%02d] %s\n' "$STEP" "$1"
}

fail() {
  printf '\n[ERROR] Installation failed near line %s.\n' "$1" >&2
  printf '[ERROR] Review the messages above, fix the issue, and rerun: sudo bash install.sh\n' >&2
}

trap 'fail $LINENO' ERR

apt_package_exists() {
  local candidate
  candidate="$(apt-cache policy "$1" 2>/dev/null | awk '/Candidate:/ {print $2; exit}')"
  [[ -n "$candidate" && "$candidate" != "(none)" ]]
}

sync_project_files() {
  tar \
    --exclude='./.git' \
    --exclude='./instance' \
    --exclude='./__pycache__' \
    --exclude='./app/__pycache__' \
    --exclude='./scripts/__pycache__' \
    -cf - . | tar -xf - -C "$APP_ROOT"
}

upsert_env_value() {
  local key="$1"
  local value="$2"
  if grep -q "^${key}=" "$ENV_FILE" 2>/dev/null; then
    sed -i "s#^${key}=.*#${key}=${value}#" "$ENV_FILE"
  else
    printf '%s=%s\n' "$key" "$value" >> "$ENV_FILE"
  fi
}

env_file_value() {
  local key="$1"
  grep "^${key}=" "$ENV_FILE" 2>/dev/null | tail -n1 | cut -d= -f2- || true
}

ensure_runtime_secrets() {
  mkdir -p "$(dirname "$ENV_FILE")"
  touch "$ENV_FILE"

  local current_secret_key current_admin_password current_license_seed current_license_secret_legacy
  current_secret_key="$(grep '^PISO_SECRET_KEY=' "$ENV_FILE" 2>/dev/null | head -n1 | cut -d= -f2- || true)"
  current_admin_password="$(grep '^PISO_ADMIN_PASSWORD=' "$ENV_FILE" 2>/dev/null | head -n1 | cut -d= -f2- || true)"
  current_license_seed="$(grep '^CJ_LICENSE_SEED=' "$ENV_FILE" 2>/dev/null | head -n1 | cut -d= -f2- || true)"
  current_license_secret_legacy="$(grep '^PISO_LICENSE_SECRET=' "$ENV_FILE" 2>/dev/null | head -n1 | cut -d= -f2- || true)"

  if [[ -z "$current_secret_key" || "$current_secret_key" == "replace-with-random-secret" || "$current_secret_key" == "change-me-in-production" ]]; then
    upsert_env_value "PISO_SECRET_KEY" "$(random_hex 32)"
    log "Generated secure PISO_SECRET_KEY"
  fi
  if [[ -z "$current_admin_password" || "$current_admin_password" == "replace-with-strong-admin-password" || "$current_admin_password" == "admin123" ]]; then
    upsert_env_value "PISO_ADMIN_PASSWORD" "cjwifisoft"
    log "Set default PISO_ADMIN_PASSWORD to cjwifisoft"
  fi
  if [[ -z "$current_license_seed" && -n "$current_license_secret_legacy" && "$current_license_secret_legacy" != "replace-with-long-random-license-secret" && "$current_license_secret_legacy" != "080323wvffcil23ucjmarialyn" ]]; then
    upsert_env_value "CJ_LICENSE_SEED" "$current_license_secret_legacy"
    log "Migrated legacy PISO_LICENSE_SECRET to CJ_LICENSE_SEED"
    current_license_seed="$current_license_secret_legacy"
  fi
  if [[ -z "$current_license_seed" || "$current_license_seed" == "replace-with-long-random-license-secret" || "$current_license_seed" == "080323wvffcil23ucjmarialyn" ]]; then
    upsert_env_value "CJ_LICENSE_SEED" "$(random_hex 32)"
    log "Generated secure CJ_LICENSE_SEED"
  fi
}

ensure_gpio_config() {
  mkdir -p "$(dirname "$ENV_FILE")"
  touch "$ENV_FILE"

  local coin_board_pin relay_board_pin legacy_coin_line legacy_relay_line
  coin_board_pin="$(env_file_value "PISO_COIN_BOARD_PIN")"
  relay_board_pin="$(env_file_value "PISO_RELAY_BOARD_PIN")"
  legacy_coin_line="$(env_file_value "PISO_COIN_GPIO_LINE")"
  legacy_relay_line="$(env_file_value "PISO_RELAY_GPIO_LINE")"

  if [[ -z "$coin_board_pin" ]]; then
    case "$legacy_coin_line" in
      3|12) coin_board_pin="3" ;;
      *) coin_board_pin="${PISO_COIN_BOARD_PIN:-3}" ;;
    esac
  fi
  if [[ -z "$relay_board_pin" ]]; then
    case "$legacy_relay_line" in
      5|11) relay_board_pin="5" ;;
      *) relay_board_pin="${PISO_RELAY_BOARD_PIN:-5}" ;;
    esac
  fi

  sed -i \
    -e '/^PISO_COIN_GPIO_LINE=/d' \
    -e '/^PISO_RELAY_GPIO_LINE=/d' \
    -e '/^PISO_COIN_BEEP_GPIO_CHIP=/d' \
    -e '/^PISO_COIN_BEEP_GPIO_LINE=/d' \
    -e '/^PISO_COIN_BEEP_DURATION_SECONDS=/d' \
    -e '/^PISO_COIN_BEEP_ACTIVE_VALUE=/d' \
    "$ENV_FILE"

  upsert_env_value "PISO_COIN_GPIO_CHIP" "${PISO_COIN_GPIO_CHIP:-/dev/gpiochip0}"
  upsert_env_value "PISO_COIN_BOARD_PIN" "$coin_board_pin"
  upsert_env_value "PISO_RELAY_GPIO_CHIP" "${PISO_RELAY_GPIO_CHIP:-/dev/gpiochip0}"
  upsert_env_value "PISO_RELAY_BOARD_PIN" "$relay_board_pin"
  upsert_env_value "PISO_RELAY_PULSE_SECONDS" "${PISO_RELAY_PULSE_SECONDS:-0.08}"
  upsert_env_value "PISO_RELAY_ACTIVE_VALUE" "${PISO_RELAY_ACTIVE_VALUE:-1}"
  log "Configured coin input on board pin $coin_board_pin and relay on board pin $relay_board_pin"
}

section "Starting CJ Piso Wifi installation"
log "Application root: $APP_ROOT"
log "Application user: $APP_USER"
log "Portal bind address: $PORTAL_IP:$PORTAL_PORT"
log "This installer will copy the project, install dependencies, register services, and configure networking."

section "Updating package lists"
log "Running apt-get update"
apt-get update

section "Installing system packages"
log "Installing Python, build tools, SQLite, GPIO, dnsmasq, iptables, traffic control, and service dependencies"
BASE_PACKAGES=(
  python3
  python3-venv
  python3-pip
  python3-dev
  build-essential
  pkg-config
  rustc
  cargo
  sqlite3
  dnsmasq
  iptables
  iproute2
  iptables-persistent
  logrotate
)

PACKAGES_TO_INSTALL=()

for package in "${BASE_PACKAGES[@]}"; do
  if apt_package_exists "$package"; then
    PACKAGES_TO_INSTALL+=("$package")
  else
    warn "Required package '$package' is not available in the current apt sources; skipping it."
  fi
done

if apt_package_exists "libgpiod3"; then
  PACKAGES_TO_INSTALL+=("libgpiod3")
elif apt_package_exists "libgpiod2"; then
  PACKAGES_TO_INSTALL+=("libgpiod2")
else
  warn "No libgpiod runtime package with an installation candidate was found; GPIO support may be unavailable until it is installed manually."
fi

for package in libgpiod-dev gpiod; do
  if apt_package_exists "$package"; then
    PACKAGES_TO_INSTALL+=("$package")
  else
    warn "Optional GPIO package '$package' is not available on this distro; skipping it."
  fi
done

if [[ "${#PACKAGES_TO_INSTALL[@]}" -eq 0 ]]; then
  printf '[ERROR] No installable packages were found in apt sources.\n' >&2
  exit 1
fi

log "Installing packages: ${PACKAGES_TO_INSTALL[*]}"
DEBIAN_FRONTEND=noninteractive apt-get install -y "${PACKAGES_TO_INSTALL[@]}"

section "Preparing application user and directories"
if id -u "$APP_USER" >/dev/null 2>&1; then
  log "System user '$APP_USER' already exists"
else
  log "Creating system user '$APP_USER'"
  useradd --system --create-home --home-dir "$APP_ROOT" --shell /usr/sbin/nologin "$APP_USER"
fi

log "Ensuring application directory exists"
mkdir -p "$APP_ROOT"
log "Ensuring log directory exists at /var/log/piso_wifi"
mkdir -p /var/log/piso_wifi
log "Ensuring runtime instance directory exists"
mkdir -p "$APP_ROOT/instance"
log "Copying project files to $APP_ROOT without overwriting live database and environment files"
sync_project_files
if [[ -f "$APP_ROOT/instance/piso.db" ]]; then
  log "Preserving existing runtime database at $APP_ROOT/instance/piso.db"
elif [[ -f "./instance/piso.db" ]]; then
  log "No runtime database found yet; seeding from repository copy"
  install -m 0644 "./instance/piso.db" "$APP_ROOT/instance/piso.db"
fi
log "Setting ownership for application and log files"
chown -R "$APP_USER":"$APP_USER" "$APP_ROOT"
chown -R "$APP_USER":"$APP_USER" /var/log/piso_wifi

section "Creating Python virtual environment"
log "Creating virtual environment at $VENV"
python3 -m venv "$VENV"
log "Upgrading pip, setuptools, and wheel"
"$VENV/bin/pip" install --upgrade pip setuptools wheel
log "Installing Python requirements from requirements.txt"
"$VENV/bin/pip" install -r "$APP_ROOT/requirements.txt"

section "Installing service and logrotate files"
log "Registering systemd units"
install -m 0644 "$APP_ROOT/systemd/piso-portal.service" /etc/systemd/system/piso-portal.service
install -m 0644 "$APP_ROOT/systemd/piso-session.service" /etc/systemd/system/piso-session.service
install -m 0644 "$APP_ROOT/systemd/piso-coin.service" /etc/systemd/system/piso-coin.service
install -m 0644 "$APP_ROOT/systemd/piso-network.service" /etc/systemd/system/piso-network.service
install -m 0644 "$APP_ROOT/systemd/piso-firewall.service" /etc/systemd/system/piso-firewall.service
install -m 0644 "$APP_ROOT/systemd/piso-device-monitor.service" /etc/systemd/system/piso-device-monitor.service
install -m 0644 "$APP_ROOT/systemd/piso-soak-test.service" /etc/systemd/system/piso-soak-test.service
install -m 0644 "$APP_ROOT/systemd/piso-soak-test.timer" /etc/systemd/system/piso-soak-test.timer
install -m 0644 "$APP_ROOT/config/logrotate-pisowifi" /etc/logrotate.d/pisowifi

log "Marking bundled scripts as executable"
chmod +x "$APP_ROOT/scripts/"*.sh
chmod +x "$APP_ROOT/scripts/"*.py

section "Enabling required services"
log "Reloading systemd daemon"
systemctl daemon-reload
log "Enabling dnsmasq and Piso Wifi services"
systemctl enable dnsmasq
systemctl enable piso-network.service
systemctl enable piso-firewall.service
systemctl enable piso-device-monitor.service
systemctl enable piso-portal.service
systemctl enable piso-session.service
systemctl enable piso-coin.service
log "Soak test timer is installed but disabled by default"

section "Disabling conflicting services"
log "Disabling services that commonly interfere with captive portal operation"
systemctl disable --now bluetooth >/dev/null 2>&1 || true
systemctl disable --now avahi-daemon >/dev/null 2>&1 || true
systemctl disable --now cups >/dev/null 2>&1 || true
systemctl disable --now nginx >/dev/null 2>&1 || true
systemctl disable --now apache2 >/dev/null 2>&1 || true

section "Securing runtime environment"
ensure_runtime_secrets
ensure_gpio_config
section "Bootstrapping network configuration"
log "Detecting WAN/LAN interfaces and writing environment settings"
PISO_APP_ROOT="$APP_ROOT" PISO_PORTAL_IP="$PORTAL_IP" PISO_PORTAL_PORT="$PORTAL_PORT" "$APP_ROOT/scripts/network-bootstrap.sh"
log "Loading generated environment from $APP_ROOT/instance/pisowifi.env"
set -a
. "$APP_ROOT/instance/pisowifi.env"
set +a

section "Restarting active services"
log "Restarting dnsmasq and Piso Wifi runtime services"
systemctl restart dnsmasq
systemctl restart piso-network.service
systemctl restart piso-firewall.service
systemctl restart piso-device-monitor.service
systemctl restart piso-portal.service
systemctl restart piso-session.service
systemctl restart piso-coin.service

section "Installation complete"
log "Admin username: ${PISO_ADMIN_USERNAME:-admin}"
log "Admin password: admin/cjwifisoft unless overridden in $ENV_FILE"
log "Detected WAN interface: $PISO_WAN_INTERFACE"
log "Detected LAN interface: $PISO_LAN_INTERFACE"
log "LAN gateway IP: $PORTAL_IP/24"
log "Portal URL: http://$PORTAL_IP:$PORTAL_PORT/"
log "Next step: connect the detected LAN interface to your access point and disable DHCP on the AP"
