import sqlite3
from pathlib import Path
from typing import Any

from flask import current_app, g

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admin_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pricing (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    coin_value INTEGER NOT NULL UNIQUE,
    minutes INTEGER NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    price INTEGER NOT NULL,
    minutes INTEGER NOT NULL,
    rate_up TEXT NOT NULL,
    rate_down TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS vouchers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    plan_id INTEGER NOT NULL,
    minutes_total INTEGER NOT NULL,
    minutes_remaining INTEGER NOT NULL,
    price INTEGER NOT NULL,
    is_used INTEGER NOT NULL DEFAULT 0,
    bound_mac TEXT,
    expires_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    redeemed_at TEXT,
    FOREIGN KEY (plan_id) REFERENCES plans(id)
);

CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mac_address TEXT NOT NULL UNIQUE,
    ip_address TEXT,
    hostname TEXT,
    first_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_portal_at TEXT,
    active_token TEXT,
    voucher_id INTEGER,
    credit_cents INTEGER NOT NULL DEFAULT 0,
    credit_minutes INTEGER NOT NULL DEFAULT 0,
    auth_state TEXT NOT NULL DEFAULT 'blocked',
    blocked_until TEXT,
    block_reason TEXT,
    notes TEXT,
    FOREIGN KEY (voucher_id) REFERENCES vouchers(id)
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id INTEGER NOT NULL,
    voucher_id INTEGER,
    token TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL DEFAULT 'active',
    start_time TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    end_time TEXT,
    last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    minutes_total INTEGER NOT NULL,
    minutes_remaining INTEGER NOT NULL DEFAULT 0,
    pause_started_at TEXT,
    pause_remaining_seconds INTEGER,
    ip_address TEXT,
    mac_address TEXT NOT NULL,
    rate_up TEXT NOT NULL,
    rate_down TEXT NOT NULL,
    source TEXT NOT NULL,
    FOREIGN KEY (device_id) REFERENCES devices(id),
    FOREIGN KEY (voucher_id) REFERENCES vouchers(id)
);

CREATE TABLE IF NOT EXISTS device_observations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mac_address TEXT NOT NULL,
    ip_address TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS coin_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mac_address TEXT,
    cents INTEGER NOT NULL,
    minutes_awarded INTEGER NOT NULL DEFAULT 0,
    pulse_count INTEGER NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS login_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL,
    ip_address TEXT NOT NULL,
    success INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_sessions_token ON sessions(token);
CREATE INDEX IF NOT EXISTS idx_sessions_mac ON sessions(mac_address);
CREATE INDEX IF NOT EXISTS idx_sessions_end_time ON sessions(end_time);
CREATE INDEX IF NOT EXISTS idx_devices_mac ON devices(mac_address);
CREATE INDEX IF NOT EXISTS idx_devices_last_seen ON devices(last_seen);
CREATE INDEX IF NOT EXISTS idx_login_attempts_created_at ON login_attempts(created_at);
CREATE INDEX IF NOT EXISTS idx_login_attempts_user_ip ON login_attempts(username, ip_address);
CREATE INDEX IF NOT EXISTS idx_observations_mac_created ON device_observations(mac_address, created_at);
"""


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        database_path = Path(current_app.config["DATABASE"])
        database_path.parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(database_path)
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(_: Any = None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def query_db(query: str, args: tuple[Any, ...] = (), one: bool = False):
    cur = get_db().execute(query, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute_db(query: str, args: tuple[Any, ...] = ()) -> int:
    db = get_db()
    cur = db.execute(query, args)
    db.commit()
    return cur.lastrowid


def init_db(app) -> None:
    with app.app_context():
        db = get_db()
        db.executescript(SCHEMA)
        migrate_existing_schema()
        seed_defaults()
        db.commit()


def migrate_existing_schema() -> None:
    ensure_column("devices", "credit_minutes", "INTEGER NOT NULL DEFAULT 0")
    ensure_column("devices", "blocked_until", "TEXT")
    ensure_column("devices", "block_reason", "TEXT")
    ensure_column("sessions", "pause_remaining_seconds", "INTEGER")
    ensure_column("coin_events", "minutes_awarded", "INTEGER NOT NULL DEFAULT 0")


def ensure_column(table: str, column: str, definition: str) -> None:
    cols = {row["name"] for row in query_db(f"PRAGMA table_info({table})")}
    if column not in cols:
        execute_db(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def seed_defaults() -> None:
    defaults = {
        "site_name": "CJ Piso Wifi",
        "portal_notice": "Insert coin or enter voucher to unlock internet access.",
        "coin_target_mac": "",
        "coin_target_expires_at": "",
        "max_users": "50",
        "default_coin_rate_up": "1mbit",
        "default_coin_rate_down": "2mbit",
        "duplicate_mac_block_minutes": "5",
        "license_payload": "",
        "license_signature": "",
        "portal_logo_path": "",
        "portal_background_path": "",
    }
    for key, value in defaults.items():
        execute_db("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value))

    if not query_db("SELECT id FROM pricing LIMIT 1", one=True):
        for coin_value, minutes in ((1, 5), (5, 30), (10, 60)):
            execute_db(
                "INSERT OR IGNORE INTO pricing (coin_value, minutes) VALUES (?, ?)",
                (coin_value, minutes),
            )

    if not query_db("SELECT id FROM plans LIMIT 1", one=True):
        plans = [
            ("Voucher 30", 10, 30, "2mbit", "4mbit"),
            ("Voucher 60", 20, 60, "4mbit", "8mbit"),
            ("Voucher 180", 50, 180, "6mbit", "12mbit"),
        ]
        for plan in plans:
            execute_db(
                """
                INSERT OR IGNORE INTO plans (name, price, minutes, rate_up, rate_down)
                VALUES (?, ?, ?, ?, ?)
                """,
                plan,
            )

    if not query_db("SELECT id FROM admin_users LIMIT 1", one=True):
        from app.services.security import hash_password
        execute_db(
            """
            INSERT OR IGNORE INTO admin_users (username, password_hash)
            VALUES (?, ?)
            """,
            (
                current_app.config["ADMIN_DEFAULT_USERNAME"],
                hash_password(current_app.config["ADMIN_DEFAULT_PASSWORD"]),
            ),
        )


def log_audit(actor: str, action: str, details: str) -> None:
    execute_db(
        "INSERT INTO audit_log (actor, action, details) VALUES (?, ?, ?)",
        (actor, action, details),
    )
    from app.services.security import structured_log
    structured_log("audit", actor=actor, action=action, details=details)
