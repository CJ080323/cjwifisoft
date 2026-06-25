#!/bin/sh /etc/rc.common

START=94
STOP=17
USE_PROCD=1

APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
. "$APP_ROOT/openwrt/lib/piso-openwrt.sh"

start_service() {
  port="$(piso_env_value PISO_PORTAL_PORT 80)"
  workers="$(piso_env_value PISO_GUNICORN_WORKERS 2)"

  procd_open_instance
  procd_set_param command "$(piso_python_bin)" -m gunicorn --workers "$workers" --bind "0.0.0.0:$port" run:app
  procd_set_param cwd "$APP_ROOT"
  piso_add_procd_env
  procd_set_param respawn 5 5 0
  procd_set_param stdout 1
  procd_set_param stderr 1
  procd_close_instance
}
