from pathlib import Path

from flask import current_app

from app.db import execute_db, query_db
from .security import structured_log


def collect_arp_rows() -> list[dict[str, str]]:
    arp_file = Path("/proc/net/arp")
    rows: list[dict[str, str]] = []
    if not arp_file.exists():
        return rows
    for line in arp_file.read_text(encoding="utf-8").splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 4 and parts[3] != "00:00:00:00:00:00":
            rows.append({"ip_address": parts[0], "mac_address": parts[3].lower(), "hostname": ""})
    return rows


def collect_dnsmasq_leases() -> list[dict[str, str]]:
    lease_file = Path(current_app.config["DNSMASQ_LEASE_FILE"])
    rows: list[dict[str, str]] = []
    if not lease_file.exists():
        return rows
    for line in lease_file.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 4:
            rows.append({"ip_address": parts[2], "mac_address": parts[1].lower(), "hostname": parts[3] if parts[3] != "*" else ""})
    return rows


def upsert_device_snapshot(mac_address: str, ip_address: str, hostname: str, source: str) -> None:
    existing = query_db("SELECT id FROM devices WHERE mac_address = ?", (mac_address,), one=True)
    if existing:
        execute_db(
            """
            UPDATE devices
            SET ip_address = ?, hostname = COALESCE(NULLIF(?, ''), hostname), last_seen = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (ip_address, hostname, existing["id"]),
        )
    else:
        execute_db(
            """
            INSERT INTO devices (mac_address, ip_address, hostname, auth_state)
            VALUES (?, ?, ?, 'blocked')
            """,
            (mac_address, ip_address, hostname),
        )
    execute_db(
        "INSERT INTO device_observations (mac_address, ip_address, source) VALUES (?, ?, ?)",
        (mac_address, ip_address, source),
    )


def detect_duplicate_macs(window_seconds: int = 300) -> dict[str, list[str]]:
    rows = query_db(
        """
        SELECT mac_address, GROUP_CONCAT(DISTINCT ip_address) AS ip_addresses
        FROM device_observations
        WHERE strftime('%s', 'now') - strftime('%s', created_at) <= ?
        GROUP BY mac_address
        HAVING COUNT(DISTINCT ip_address) > 1
        """,
        (window_seconds,),
    )
    duplicates: dict[str, list[str]] = {}
    for row in rows:
        duplicates[row["mac_address"]] = sorted(set((row["ip_addresses"] or "").split(",")))
    return duplicates


def monitor_devices() -> dict:
    observed = 0
    for row in collect_dnsmasq_leases():
        upsert_device_snapshot(row["mac_address"], row["ip_address"], row["hostname"], "dnsmasq")
        observed += 1
    for row in collect_arp_rows():
        upsert_device_snapshot(row["mac_address"], row["ip_address"], row["hostname"], "arp")
        observed += 1
    duplicates = detect_duplicate_macs()
    if observed:
        structured_log("device_scan", observed=observed)
    if duplicates:
        structured_log("device_duplicates_detected", count=len(duplicates), macs=",".join(sorted(duplicates.keys())))
    return {"observed": observed, "duplicate_macs": len(duplicates)}
