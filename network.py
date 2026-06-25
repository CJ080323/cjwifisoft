import os
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"
SCRIPTS_DIR = BASE_DIR / "scripts"
STATIC_DIR = BASE_DIR / "app" / "static"
LOG_DIR = Path(os.environ.get("PISO_LOG_DIR", "/var/log/piso_wifi"))

ORANGE_PI_ONE_BOARD_PIN_TO_GPIO_LINE = {
    3: 12,
    5: 11,
}


def env_bool(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip() in {"1", "true", "TRUE", "yes", "YES"}


def gpio_line_from_board_pin(board_pin_env: str, gpio_line_env: str, default_board_pin: int) -> int:
    board_pin = os.environ.get(board_pin_env)
    if board_pin not in (None, ""):
        parsed_board_pin = int(board_pin)
        return ORANGE_PI_ONE_BOARD_PIN_TO_GPIO_LINE.get(parsed_board_pin, parsed_board_pin)
    explicit_line = os.environ.get(gpio_line_env)
    if explicit_line not in (None, ""):
        return int(explicit_line)
    return ORANGE_PI_ONE_BOARD_PIN_TO_GPIO_LINE.get(default_board_pin, default_board_pin)


@dataclass
class AppConfig:
    SECRET_KEY: str = field(default_factory=lambda: os.environ.get("PISO_SECRET_KEY", "change-me-in-production"))
    DATABASE: str = field(default_factory=lambda: os.environ.get("PISO_DATABASE", str(INSTANCE_DIR / "piso.db")))
    PORTAL_IP: str = field(default_factory=lambda: os.environ.get("PISO_PORTAL_IP", "10.0.0.1"))
    PORTAL_PORT: int = field(default_factory=lambda: int(os.environ.get("PISO_PORTAL_PORT", "80")))
    LAN_INTERFACE: str = field(default_factory=lambda: os.environ.get("PISO_LAN_INTERFACE", "eth1"))
    WAN_INTERFACE: str = field(default_factory=lambda: os.environ.get("PISO_WAN_INTERFACE", "eth0"))
    DHCP_RANGE_START: str = field(default_factory=lambda: os.environ.get("PISO_DHCP_RANGE_START", "10.0.0.10"))
    DHCP_RANGE_END: str = field(default_factory=lambda: os.environ.get("PISO_DHCP_RANGE_END", "10.0.0.200"))
    DEFAULT_RATE_UP: str = field(default_factory=lambda: os.environ.get("PISO_DEFAULT_RATE_UP", "2mbit"))
    DEFAULT_RATE_DOWN: str = field(default_factory=lambda: os.environ.get("PISO_DEFAULT_RATE_DOWN", "4mbit"))
    PAUSE_GRACE_SECONDS: int = field(default_factory=lambda: int(os.environ.get("PISO_PAUSE_GRACE_SECONDS", "43200")))
    COIN_GPIO_CHIP: str = field(default_factory=lambda: os.environ.get("PISO_COIN_GPIO_CHIP", "/dev/gpiochip0"))
    COIN_BOARD_PIN: int = field(default_factory=lambda: int(os.environ.get("PISO_COIN_BOARD_PIN", "3")))
    COIN_GPIO_LINE: int = field(default_factory=lambda: gpio_line_from_board_pin("PISO_COIN_BOARD_PIN", "PISO_COIN_GPIO_LINE", 3))
    RELAY_BOARD_PIN: int = field(default_factory=lambda: int(os.environ.get("PISO_RELAY_BOARD_PIN", "5")))
    RELAY_GPIO_CHIP: str = field(
        default_factory=lambda: os.environ.get(
            "PISO_RELAY_GPIO_CHIP",
            os.environ.get("PISO_COIN_BEEP_GPIO_CHIP", os.environ.get("PISO_COIN_GPIO_CHIP", "/dev/gpiochip0")),
        )
    )
    RELAY_GPIO_LINE: int = field(default_factory=lambda: gpio_line_from_board_pin("PISO_RELAY_BOARD_PIN", "PISO_RELAY_GPIO_LINE", 5))
    RELAY_PULSE_SECONDS: float = field(default_factory=lambda: float(os.environ.get("PISO_RELAY_PULSE_SECONDS", os.environ.get("PISO_COIN_BEEP_DURATION_SECONDS", "0.08"))))
    RELAY_ACTIVE_VALUE: int = field(default_factory=lambda: int(os.environ.get("PISO_RELAY_ACTIVE_VALUE", os.environ.get("PISO_COIN_BEEP_ACTIVE_VALUE", "1"))))
    COIN_PULSE_VALUE: int = field(default_factory=lambda: int(os.environ.get("PISO_COIN_PULSE_VALUE", "1")))
    COIN_DEBOUNCE_MS: int = field(default_factory=lambda: int(os.environ.get("PISO_COIN_DEBOUNCE_MS", "150")))
    COIN_SESSION_WINDOW_SECONDS: int = field(default_factory=lambda: int(os.environ.get("PISO_COIN_SESSION_WINDOW_SECONDS", "90")))
    COIN_MAX_PULSES_PER_SECOND: int = field(default_factory=lambda: int(os.environ.get("PISO_COIN_MAX_PULSES_PER_SECOND", "12")))
    COIN_FALLBACK_FILE: str = field(default_factory=lambda: os.environ.get("PISO_COIN_FALLBACK_FILE", str(INSTANCE_DIR / "coin-events.log")))
    ADMIN_DEFAULT_USERNAME: str = field(default_factory=lambda: os.environ.get("PISO_ADMIN_USERNAME", "admin"))
    ADMIN_DEFAULT_PASSWORD: str = field(default_factory=lambda: os.environ.get("PISO_ADMIN_PASSWORD", "cjwifisoft"))
    IPTABLES_SCRIPT: str = field(default_factory=lambda: os.environ.get("PISO_IPTABLES_SCRIPT", str(SCRIPTS_DIR / "portal-iptables.sh")))
    TC_SCRIPT: str = field(default_factory=lambda: os.environ.get("PISO_TC_SCRIPT", str(SCRIPTS_DIR / "portal-tc.sh")))
    WATCHDOG_SCRIPT: str = field(default_factory=lambda: os.environ.get("PISO_WATCHDOG_SCRIPT", str(SCRIPTS_DIR / "watchdog.py")))
    SESSION_TOKEN_BYTES: int = field(default_factory=lambda: int(os.environ.get("PISO_SESSION_TOKEN_BYTES", "24")))
    ADMIN_LOGIN_WINDOW_SECONDS: int = field(default_factory=lambda: int(os.environ.get("PISO_ADMIN_LOGIN_WINDOW_SECONDS", "60")))
    ADMIN_LOGIN_MAX_ATTEMPTS: int = field(default_factory=lambda: int(os.environ.get("PISO_ADMIN_LOGIN_MAX_ATTEMPTS", "5")))
    LOG_DIR: str = field(default_factory=lambda: str(Path(os.environ.get("PISO_LOG_DIR", "/var/log/piso_wifi"))))
    BRANDING_UPLOAD_DIR: str = field(default_factory=lambda: os.environ.get("PISO_BRANDING_UPLOAD_DIR", str(STATIC_DIR / "uploads" / "branding")))
    MAX_CONTENT_LENGTH: int = field(default_factory=lambda: int(os.environ.get("PISO_MAX_UPLOAD_BYTES", str(8 * 1024 * 1024))))
    DNSMASQ_LEASE_FILE: str = field(default_factory=lambda: os.environ.get("PISO_DNSMASQ_LEASE_FILE", "/var/lib/misc/dnsmasq.leases"))
    LICENSE_SIGNING_SECRET: str = field(default_factory=lambda: os.environ.get("CJ_LICENSE_SEED", os.environ.get("PISO_LICENSE_SECRET", "change-me-license-secret")))
    TRUST_PROXY_HEADERS: bool = field(default_factory=lambda: env_bool("PISO_TRUST_PROXY_HEADERS"))
    ALLOW_INSECURE_DEFAULTS: bool = field(default_factory=lambda: env_bool("PISO_ALLOW_INSECURE_DEFAULTS"))
    SESSION_COOKIE_HTTPONLY: bool = True
    SESSION_COOKIE_SAMESITE: str = "Lax"
    SESSION_COOKIE_SECURE: bool = field(default_factory=lambda: env_bool("PISO_SESSION_COOKIE_SECURE"))
    PERMANENT_SESSION_LIFETIME: timedelta = field(
        default_factory=lambda: timedelta(seconds=int(os.environ.get("PISO_SESSION_LIFETIME_SECONDS", "43200")))
    )
    REQUIRE_ADMIN_HTTPS: bool = field(default_factory=lambda: env_bool("PISO_REQUIRE_ADMIN_HTTPS"))
    HSTS_ENABLED: bool = field(default_factory=lambda: env_bool("PISO_HSTS_ENABLED"))
