from app.db import execute_db, query_db


def append_credit(mac_address: str, cents: int, minutes: int, pulse_count: int, source: str = "gpio") -> None:
    execute_db(
        """
        INSERT INTO coin_events (mac_address, cents, minutes_awarded, pulse_count, source)
        VALUES (?, ?, ?, ?, ?)
        """,
        (mac_address, cents, minutes, pulse_count, source),
    )
    if mac_address:
        execute_db(
            """
            UPDATE devices
            SET credit_cents = credit_cents + ?, credit_minutes = credit_minutes + ?
            WHERE mac_address = ?
            """,
            (cents, minutes, mac_address),
        )


def consume_minutes(mac_address: str) -> int:
    device = query_db(
        """
        SELECT credit_minutes FROM devices
        WHERE mac_address = ? AND (blocked_until IS NULL OR datetime(blocked_until) <= datetime('now'))
        """,
        (mac_address,),
        one=True,
    )
    if not device:
        return 0
    minutes = int(device["credit_minutes"] or 0)
    if minutes <= 0:
        return 0
    execute_db("UPDATE devices SET credit_minutes = 0 WHERE mac_address = ?", (mac_address,))
    return minutes
