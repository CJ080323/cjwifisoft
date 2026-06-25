#!/bin/sh

piso_app_root() {
  printf '%s\n' "${PISO_APP_ROOT:-/opt/pisowifi}"
}

piso_env_file() {
  printf '%s\n' "${PISO_ENV_FILE:-$(piso_app_root)/instance/pisowifi.env}"
}

piso_env_value() {
  key="$1"
  default="$2"
  env_file="$(piso_env_file)"
  if [ -f "$env_file" ]; then
    value="$(awk -F= -v key="$key" '$1 == key { value = substr($0, length(key) + 2) } END { print value }' "$env_file")"
    if [ -n "$value" ]; then
      printf '%s\n' "$value"
      return
    fi
  fi
  printf '%s\n' "$default"
}

piso_add_procd_env() {
  root="$(piso_app_root)"
  env_file="$(piso_env_file)"
  python_bin="$(piso_env_value PISO_PYTHON_BIN /usr/bin/python3)"

  procd_set_param env PISO_APP_ROOT="$root"
  procd_set_param env PISO_DATABASE="$root/instance/piso.db"
  procd_set_param env PISO_SERVICE_BACKEND="openwrt"
  procd_set_param env PISO_PYTHON_BIN="$python_bin"
  procd_set_param env PYTHONPATH="$root/.python:$root:${PYTHONPATH:-}"

  [ -f "$env_file" ] || return 0
  while IFS= read -r line; do
    case "$line" in
      ""|\#*) continue ;;
      *=*) procd_set_param env "$line" ;;
    esac
  done < "$env_file"
}

piso_python_bin() {
  piso_env_value PISO_PYTHON_BIN /usr/bin/python3
}
