import shutil
import subprocess
from pathlib import Path

from app.db import execute_db, log_audit, query_db
from .firewall import revoke_device


def block_device(mac_address: str, reason: str, minutes: int = 30) -> None:
    device = query_db("SELECT ip_address FROM devices WHERE mac_address = ?", (mac_address,), one=True)
    execute_db(
        """
        UPDATE devices
        SET auth_state = 'blocked', blocked_until = datetime('now', '+' || ? || ' minutes'),
            block_reason = ?, active_token = NULL
        WHERE mac_address = ?
        """,
        (minutes, reason, mac_address),
    )
    if device and device["ip_address"]:
        revoke_device(mac_address, device["ip_address"])
    log_audit("admin", "block_device", f"{mac_address} reason={reason} minutes={minutes}")


def unblock_expired_devices() -> int:
    return execute_db(
        """
        UPDATE devices
        SET blocked_until = NULL, block_reason = NULL,
            auth_state = CASE WHEN active_token IS NULL THEN 'blocked' ELSE auth_state END
        WHERE blocked_until IS NOT NULL AND datetime(blocked_until) <= datetime('now')
        """
    )


def add_device_minutes(mac_address: str, minutes: int) -> None:
    execute_db(
        "UPDATE devices SET credit_minutes = credit_minutes + ? WHERE mac_address = ?",
        (minutes, mac_address),
    )
    log_audit("admin", "add_time", f"{mac_address} minutes={minutes}")


def restart_system() -> None:
    log_audit("admin", "restart_system", "System restart requested")
    if Path("/etc/openwrt_release").exists() and shutil.which("reboot"):
        subprocess.Popen(["reboot"])
        return
    subprocess.Popen(["shutdown", "-r", "+1", "Piso WiFi admin restart requested"])
