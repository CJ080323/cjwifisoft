#!/usr/bin/env python3
import json
import os
import sqlite3
import time
from pathlib import Path

try:
    import gpiod
except ImportError:
    gpiod = None


ORANGE_PI_ONE_BOARD_PIN_TO_GPIO_LINE = {
    3: 12,
    5: 11,
}


def gpio_line_from_board_pin(board_pin_env: str, gpio_line_env: str, default_board_pin: int) -> int:
    board_pin = os.environ.get(board_pin_env)
    if board_pin not in (None, ""):
        parsed_board_pin = int(board_pin)
        return ORANGE_PI_ONE_BOARD_PIN_TO_GPIO_LINE.get(parsed_board_pin, parsed_board_pin)
    explicit_line = os.environ.get(gpio_line_env)
    if explicit_line not in (None, ""):
        return int(explicit_line)
    return ORANGE_PI_ONE_BOARD_PIN_TO_GPIO_LINE.get(default_board_pin, default_board_pin)


DATABASE = os.environ.get("PISO_DATABASE", "/opt/pisowifi/instance/piso.db")
GPIO_CHIP = os.environ.get("PISO_COIN_GPIO_CHIP", "/dev/gpiochip0")
GPIO_LINE = gpio_line_from_board_pin("PISO_COIN_BOARD_PIN", "PISO_COIN_GPIO_LINE", 3)
RELAY_GPIO_CHIP = os.environ.get("PISO_RELAY_GPIO_CHIP", os.environ.get("PISO_COIN_BEEP_GPIO_CHIP", GPIO_CHIP))
RELAY_GPIO_LINE = gpio_line_from_board_pin("PISO_RELAY_BOARD_PIN", "PISO_RELAY_GPIO_LINE", 5)
RELAY_PULSE_SECONDS = float(os.environ.get("PISO_RELAY_PULSE_SECONDS", os.environ.get("PISO_COIN_BEEP_DURATION_SECONDS", "0.08")))
RELAY_ACTIVE_VALUE = int(os.environ.get("PISO_RELAY_ACTIVE_VALUE", os.environ.get("PISO_COIN_BEEP_ACTIVE_VALUE", "1")))
COIN_VALUE = int(os.environ.get("PISO_COIN_VALUE", "1"))
DEBOUNCE_SECONDS = float(os.environ.get("PISO_COIN_DEBOUNCE_SECONDS", "0.15"))
BURST_TIMEOUT_SECONDS = float(os.environ.get("PISO_COIN_BURST_TIMEOUT_SECONDS", "0.35"))
PULSE_MAP = os.environ.get("PISO_COIN_PULSE_MAP", "1:1,5:5,10:10")
MAX_PULSES_PER_SECOND = int(os.environ.get("PISO_COIN_MAX_PULSES_PER_SECOND", "12"))
FALLBACK_FILE = os.environ.get("PISO_COIN_FALLBACK_FILE", "/opt/pisowifi/instance/coin-events.log")
LOG_DIR = Path(os.environ.get("PISO_LOG_DIR", "/var/log/piso_wifi"))


def parse_pulse_map() -> dict[int, int]:
    mapping: dict[int, int] = {}
    for item in PULSE_MAP.split(","):
        pulses, coin_value = item.split(":")
        mapping[int(pulses.strip())] = int(coin_value.strip())
    return mapping


PULSE_VALUE_MAP = parse_pulse_map()


def connect():
    con = sqlite3.connect(DATABASE)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL;")
    return con


def active_coin_target(con: sqlite3.Connection) -> str | None:
    row = con.execute(
        """
        SELECT
            MAX(CASE WHEN key = 'coin_target_mac' THEN value END) AS mac,
            MAX(CASE WHEN key = 'coin_target_expires_at' THEN value END) AS expires_at
        FROM settings
        WHERE key IN ('coin_target_mac', 'coin_target_expires_at')
        """
    ).fetchone()
    if not row or not row["mac"] or not row["expires_at"]:
        return None
    valid = con.execute("SELECT datetime('now') < datetime(?) AS ok", (row["expires_at"],)).fetchone()
    return row["mac"] if valid and valid["ok"] else None


def minutes_for_coin(con: sqlite3.Connection, coin_value: int) -> int:
    row = con.execute("SELECT minutes FROM pricing WHERE coin_value = ? AND is_active = 1", (coin_value,)).fetchone()
    return int(row["minutes"]) if row else 0


def write_structured_log(event: str, **fields) -> None:
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with (LOG_DIR / "coin.log").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"event": event, **fields}, sort_keys=True) + "\n")
    except OSError:
        return


class RelayPulser:
    def pulse(self) -> None:
        return


class GpioRelayPulser(RelayPulser):
    def __init__(self, chip_name: str, line_number: int, duration_seconds: float, active_value: int) -> None:
        self._duration_seconds = max(duration_seconds, 0.01)
        self._active_value = 1 if active_value else 0
        self._inactive_value = 0 if self._active_value else 1
        self._chip = gpiod.Chip(chip_name)
        self._line = self._chip.get_line(line_number)
        self._line.request(consumer="cj-piso-relay", type=gpiod.LINE_REQ_DIR_OUT, default_vals=[self._inactive_value])

    def pulse(self) -> None:
        try:
            self._line.set_value(self._active_value)
            time.sleep(self._duration_seconds)
        finally:
            self._line.set_value(self._inactive_value)


def build_relay_pulser() -> RelayPulser:
    if gpiod is None:
        return RelayPulser()
    try:
        return GpioRelayPulser(RELAY_GPIO_CHIP, RELAY_GPIO_LINE, RELAY_PULSE_SECONDS, RELAY_ACTIVE_VALUE)
    except (OSError, ValueError) as exc:
        write_structured_log(
            "coin_relay_unavailable",
            gpio_chip=RELAY_GPIO_CHIP,
            gpio_line=RELAY_GPIO_LINE,
            error=str(exc),
        )
        return RelayPulser()


def record_credit(mac_address: str | None, coin_value: int, source: str, pulse_count: int) -> None:
    con = connect()
    minutes = minutes_for_coin(con, coin_value)
    cents = coin_value * 100
    con.execute(
        """
        INSERT INTO coin_events (mac_address, cents, minutes_awarded, pulse_count, source)
        VALUES (?, ?, ?, ?, ?)
        """,
        (mac_address, cents, minutes, pulse_count, source),
    )
    if mac_address:
        con.execute(
            """
            UPDATE devices
            SET credit_cents = credit_cents + ?, credit_minutes = credit_minutes + ?
            WHERE mac_address = ?
            """,
            (cents, minutes, mac_address),
        )
    con.commit()
    con.close()
    write_structured_log(
        "coin_inserted",
        mac_address=mac_address or "",
        coin_value=coin_value,
        minutes_awarded=minutes,
        pulse_count=pulse_count,
        source=source,
    )


def run_fallback() -> None:
    path = Path(FALLBACK_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=True)
    last_size = path.stat().st_size
    while True:
        current_size = path.stat().st_size
        if current_size > last_size:
            last_size = current_size
            con = connect()
            mac = active_coin_target(con)
            con.close()
            record_credit(mac, COIN_VALUE, "file", 1)
        time.sleep(1)


def run_gpio() -> None:
    relay = build_relay_pulser()
    chip = gpiod.Chip(GPIO_CHIP)
    line = chip.get_line(GPIO_LINE)
    line.request(consumer="cj-piso-coin", type=gpiod.LINE_REQ_EV_BOTH_EDGES)
    last_pulse = 0.0
    pulse_count = 0
    pulse_window_started = time.time()
    pulse_window_count = 0
    while True:
        if line.event_wait(sec=1):
            event = line.event_read()
            now = time.time()
            if now - pulse_window_started >= 1.0:
                pulse_window_started = now
                pulse_window_count = 0
            if event.type == gpiod.LineEvent.RISING_EDGE and (now - last_pulse) > DEBOUNCE_SECONDS:
                pulse_window_count += 1
                if pulse_window_count > MAX_PULSES_PER_SECOND:
                    pulse_count = 0
                    last_pulse = now
                    continue
                last_pulse = now
                pulse_count += 1
        if pulse_count and (time.time() - last_pulse) > BURST_TIMEOUT_SECONDS:
            coin_value = PULSE_VALUE_MAP.get(pulse_count, COIN_VALUE)
            con = connect()
            mac = active_coin_target(con)
            con.close()
            record_credit(mac, coin_value, "gpio", pulse_count)
            relay.pulse()
            pulse_count = 0


if __name__ == "__main__":
    if gpiod is None:
        run_fallback()
    else:
        run_gpio()
