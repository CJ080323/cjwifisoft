#!/bin/sh /etc/rc.common

START=93
STOP=18
USE_PROCD=1

APP_ROOT="${PISO_APP_ROOT:-/opt/pisowifi}"
. "$APP_ROOT/openwrt/lib/piso-openwrt.sh"

start_service() {
  procd_open_instance
  procd_set_param command "$(piso_python_bin)" "$APP_ROOT/scripts/device_monitor_daemon.py"
  procd_set_param cwd "$APP_ROOT"
  piso_add_procd_env
  procd_set_param respawn 5 5 0
  procd_set_param stdout 1
  procd_set_param stderr 1
  procd_close_instance
}
