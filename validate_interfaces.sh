#!/usr/bin/env python3
import os
import shlex
import sys
from pathlib import Path

ROOT = os.environ.get("PISO_APP_ROOT", "/opt/pisowifi")
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import create_app
from app.services.network import configure_gateway, detect_interfaces, recover_network, restart_network


app = create_app()


def read_env_file(env_file: str) -> dict[str, str]:
    path = Path(env_file)
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key] = value
    return values


def write_env_file(env_file: str, detected: dict[str, str], app_root: str) -> None:
    path = Path(env_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    values = read_env_file(env_file)
    values.update(
        {
            "PISO_APP_ROOT": app_root,
            "PISO_DATABASE": f"{app_root}/instance/piso.db",
            "PISO_PORTAL_IP": os.environ.get("PISO_PORTAL_IP", values.get("PISO_PORTAL_IP", "10.0.0.1")),
            "PISO_PORTAL_PORT": os.environ.get("PISO_PORTAL_PORT", values.get("PISO_PORTAL_PORT", "80")),
            "PISO_DHCP_RANGE_START": os.environ.get("PISO_DHCP_RANGE_START", values.get("PISO_DHCP_RANGE_START", "10.0.0.10")),
            "PISO_DHCP_RANGE_END": os.environ.get("PISO_DHCP_RANGE_END", values.get("PISO_DHCP_RANGE_END", "10.0.0.200")),
            "PISO_WAN_INTERFACE": detected["wan_interface"],
            "PISO_LAN_INTERFACE": detected["lan_interface"],
            "PISO_IPTABLES_SCRIPT": f"{app_root}/scripts/portal-iptables.sh",
            "PISO_TC_SCRIPT": f"{app_root}/scripts/portal-tc.sh",
        }
    )
    temp_path = path.with_suffix(path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as handle:
        for key in sorted(values):
            handle.write(f"{key}={values[key]}\n")
    temp_path.replace(path)


def print_shell_assignment(key: str, value: str) -> None:
    print(f"{key}={shlex.quote(value)}")


def main() -> int:
    action = sys.argv[1] if len(sys.argv) > 1 else "detect"
    env_file = os.environ.get("PISO_ENV_FILE", f"{ROOT}/instance/pisowifi.env")

    with app.app_context():
        if action == "detect":
            detected = detect_interfaces(env_file=env_file)
            print_shell_assignment("WAN_INTERFACE", detected["wan_interface"])
            print_shell_assignment("LAN_INTERFACE", detected["lan_interface"])
            return 0

        if action == "configure":
            detected = detect_interfaces(env_file=env_file)
            configure_gateway(
                detected["wan_interface"],
                detected["lan_interface"],
                gateway_ip=f"{os.environ.get('PISO_PORTAL_IP', '10.0.0.1')}/24",
                portal_ip=os.environ.get("PISO_PORTAL_IP", "10.0.0.1"),
                portal_port=int(os.environ.get("PISO_PORTAL_PORT", "80")),
            )
            write_env_file(env_file, detected, ROOT)
            print_shell_assignment("WAN_INTERFACE", detected["wan_interface"])
            print_shell_assignment("LAN_INTERFACE", detected["lan_interface"])
            return 0

        if action == "restart":
            restart_network()
            return 0

        if action == "recover":
            detected = recover_network(env_file=env_file)
            write_env_file(env_file, detected, ROOT)
            print_shell_assignment("WAN_INTERFACE", detected["wan_interface"])
            print_shell_assignment("LAN_INTERFACE", detected["lan_interface"])
            return 0

    print(f"Unknown action: {action}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
