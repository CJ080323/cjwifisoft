from datetime import date, datetime, timedelta
from functools import wraps
import json

from flask import Blueprint, Response, current_app, flash, redirect, render_template, request, session as browser_session, url_for

from .db import execute_db, log_audit, query_db
from .services.admin_tools import add_device_minutes, block_device, restart_system
from .services.branding import get_portal_branding, save_brand_asset
from .services.coins import consume_minutes
from .services.license import activate_license, license_status
from .services.network import detect_client_ip, ensure_device, get_coin_target, lookup_mac, portal_url, set_coin_target
from .services.pricing import get_pricing_rows
from .services.security import client_ip, login_attempts_exceeded, parse_positive_int, record_login_attempt, sanitize_voucher_code, verify_password
from .services.session_utils import remaining_minutes
from .services.system_metrics import get_bandwidth_snapshot
from .services.sessions import add_time_to_session, create_session, current_session_for_mac, end_session, heartbeat_session, pause_session, resume_session
from .services.vouchers import create_vouchers, redeem_voucher


portal_bp = Blueprint("portal", __name__)
admin_bp = Blueprint("admin", __name__)


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not browser_session.get("admin_user"):
            return redirect(url_for("admin.login"))
        return fn(*args, **kwargs)
    return wrapper


def resolve_client():
    ip_address = detect_client_ip(request)
    mac_address = lookup_mac(ip_address) or "00:00:00:00:00:00"
    hostname = request.args.get("hostname", "")
    device_id = ensure_device(mac_address, ip_address, hostname)
    return device_id, mac_address, ip_address


def portal_context():
    site_name = query_db("SELECT value FROM settings WHERE key = 'site_name'", one=True)["value"]
    notice = query_db("SELECT value FROM settings WHERE key = 'portal_notice'", one=True)["value"]
    pricing = get_pricing_rows()
    plans = query_db("SELECT * FROM plans WHERE is_active = 1 ORDER BY price ASC")
    return {"site_name": site_name, "portal_notice": notice, "pricing_rows": pricing, "plans": plans}


def system_status():
    return {
        "wan": current_app.config["WAN_INTERFACE"],
        "lan": current_app.config["LAN_INTERFACE"],
        "portal_ip": current_app.config["PORTAL_IP"],
    }


def captive_or_status():
    _, mac_address, ip_address = resolve_client()
    device = query_db("SELECT * FROM devices WHERE mac_address = ?", (mac_address,), one=True)
    current = current_session_for_mac(mac_address)
    if current and current["state"] in ("active", "paused"):
        if current["state"] == "active":
            heartbeat_session(current["token"], mac_address, ip_address)
        return render_template("status.html", client_mac=mac_address, client_ip=ip_address, session=current, device=device, **portal_context())
    return render_template("portal.html", client_mac=mac_address, client_ip=ip_address, device=device, coin_target=get_coin_target(), **portal_context())


@portal_bp.route("/")
@portal_bp.route("/login")
def index():
    return captive_or_status()


@portal_bp.route("/insert-coin")
def insert_coin():
    _, mac_address, ip_address = resolve_client()
    device = query_db("SELECT * FROM devices WHERE mac_address = ?", (mac_address,), one=True)
    active_target = get_coin_target()
    if active_target and active_target != mac_address:
        flash("Coin slot is currently in use by another device. Please wait a moment and try again.", "warning")
        return redirect(url_for("portal.index"))
    set_coin_target(mac_address)
    flash("Coin slot linked to this device. Insert coins now.", "info")
    return render_template(
        "insert_coin.html",
        client_mac=mac_address,
        client_ip=ip_address,
        device=device,
        coin_target=mac_address,
        started_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        **portal_context(),
    )


@portal_bp.route("/connect/coin", methods=["POST"])
def connect_with_coin():
    device_id, mac_address, ip_address = resolve_client()
    minutes = consume_minutes(mac_address)
    if minutes <= 0:
        flash("No credited minutes yet. Insert coin first.", "danger")
        return redirect(url_for("portal.index"))
    rate_up = query_db("SELECT value FROM settings WHERE key = 'default_coin_rate_up'", one=True)["value"]
    rate_down = query_db("SELECT value FROM settings WHERE key = 'default_coin_rate_down'", one=True)["value"]
    token = create_session(device_id, mac_address, ip_address, minutes, rate_up, rate_down, "coin")
    browser_session["portal_token"] = token
    flash(f"Internet access unlocked for {minutes} minutes.", "success")
    return redirect(url_for("portal.status"))


@portal_bp.route("/connect/voucher", methods=["POST"])
def connect_with_voucher():
    device_id, mac_address, ip_address = resolve_client()
    voucher_code = sanitize_voucher_code(request.form.get("voucher_code"))
    if not voucher_code:
        flash("Enter a valid voucher code.", "danger")
        return redirect(url_for("portal.index"))
    voucher, error = redeem_voucher(voucher_code, mac_address)
    if error:
        flash(error, "danger")
        return redirect(url_for("portal.index"))
    plan = query_db("SELECT * FROM plans WHERE id = ?", (voucher["plan_id"],), one=True)
    execute_db("UPDATE devices SET voucher_id = ? WHERE id = ?", (voucher["id"], device_id))
    token = create_session(device_id, mac_address, ip_address, voucher["minutes_remaining"], plan["rate_up"], plan["rate_down"], "voucher", voucher["id"])
    browser_session["portal_token"] = token
    flash("Voucher accepted. You are now online.", "success")
    return redirect(url_for("portal.status"))


@portal_bp.route("/session")
@portal_bp.route("/status")
def status():
    _, mac_address, ip_address = resolve_client()
    token = browser_session.get("portal_token", "")
    current = heartbeat_session(token, mac_address, ip_address)
    if not current:
        browser_session.pop("portal_token", None)
        flash("Session not found. Please connect again.", "danger")
        return redirect(url_for("portal.index"))
    device = query_db("SELECT * FROM devices WHERE mac_address = ?", (mac_address,), one=True)
    return render_template("status.html", client_mac=mac_address, client_ip=ip_address, session=current, device=device, **portal_context())


@portal_bp.route("/pause", methods=["POST"])
def pause():
    _, mac_address, _ = resolve_client()
    current = current_session_for_mac(mac_address)
    if current and current["state"] == "active":
        pause_session(current["id"])
        flash("Session paused.", "warning")
    return redirect(url_for("portal.index"))


@portal_bp.route("/resume", methods=["POST"])
def resume():
    _, mac_address, _ = resolve_client()
    current = current_session_for_mac(mac_address)
    if current and current["state"] == "paused":
        resume_session(current["id"])
        flash("Session resumed.", "success")
    return redirect(url_for("portal.index"))


@portal_bp.route("/logout", methods=["POST"])
def logout():
    _, mac_address, _ = resolve_client()
    current = current_session_for_mac(mac_address)
    if current:
        end_session(current["id"], "closed")
    browser_session.pop("portal_token", None)
    flash("Session ended.", "info")
    return redirect(url_for("portal.index"))


def is_authorized_probe(mac_address: str, ip_address: str):
    current = current_session_for_mac(mac_address)
    if current and current["state"] == "active" and remaining_minutes(current) > 0:
        heartbeat_session(current["token"], mac_address, ip_address)
        return current
    return None


def captive_redirect(mac_address: str):
    return redirect(portal_url("/"), code=302)


def captive_response(kind: str = "android"):
    _, mac_address, ip_address = resolve_client()
    current = is_authorized_probe(mac_address, ip_address)
    if current:
        if kind == "android":
            return Response(status=204)
        if kind == "apple":
            return Response("<HTML><HEAD><TITLE>Success</TITLE></HEAD><BODY>Success</BODY></HTML>", status=200, mimetype="text/html")
        if kind == "windows_ncsi":
            return Response("Microsoft NCSI", status=200, mimetype="text/plain")
        if kind == "windows_connecttest":
            return Response("Microsoft Connect Test", status=200, mimetype="text/plain")
        if kind == "generic":
            return Response("Success", status=200, mimetype="text/plain")
    return captive_redirect(mac_address)


@portal_bp.route("/generate_204")
@portal_bp.route("/gen_204")
def captive_android():
    return captive_response("android")


@portal_bp.route("/hotspot-detect.html")
@portal_bp.route("/library/test/success.html")
def captive_apple():
    return captive_response("apple")


@portal_bp.route("/ncsi.txt")
def captive_windows_ncsi():
    return captive_response("windows_ncsi")


@portal_bp.route("/connecttest.txt")
def captive_windows_connecttest():
    return captive_response("windows_connecttest")


@portal_bp.route("/redirect")
def captive_generic():
    return captive_response("generic")


@portal_bp.route("/api/device")
def api_device():
    _, mac_address, _ = resolve_client()
    device = query_db("SELECT * FROM devices WHERE mac_address = ?", (mac_address,), one=True)
    current = current_session_for_mac(mac_address)
    return {"device": dict(device) if device else {}, "session": current, "coin_target": get_coin_target()}


@portal_bp.route("/api/coin-status")
def api_coin_status():
    _, mac_address, _ = resolve_client()
    since = request.args.get("since", "")
    device = query_db("SELECT * FROM devices WHERE mac_address = ?", (mac_address,), one=True)
    coin_totals = query_db(
        """
        SELECT
            COALESCE(SUM(cents), 0) AS total_cents,
            COALESCE(SUM(minutes_awarded), 0) AS total_minutes,
            COUNT(*) AS total_coins
        FROM coin_events
        WHERE mac_address = ?
          AND (? = '' OR datetime(created_at) >= datetime(?))
        """,
        (mac_address, since, since),
        one=True,
    )
    return {
        "device": dict(device) if device else {},
        "coin_target": get_coin_target(),
        "coin_totals": dict(coin_totals) if coin_totals else {"total_cents": 0, "total_minutes": 0, "total_coins": 0},
    }


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()[:64]
        remote_ip = client_ip()
        if login_attempts_exceeded(username, remote_ip):
            flash("Too many login attempts. Try again later.", "danger")
            return render_template("admin/login.html"), 429
        user = query_db("SELECT * FROM admin_users WHERE username = ?", (username,), one=True)
        if user and verify_password(user["password_hash"], request.form.get("password", "")):
            browser_session.clear()
            browser_session.permanent = True
            browser_session["admin_user"] = user["username"]
            record_login_attempt(username, remote_ip, True)
            log_audit(user["username"], "admin_login", f"ip={remote_ip}")
            return redirect(url_for("admin.dashboard"))
        record_login_attempt(username, remote_ip, False)
        flash("Invalid admin credentials.", "danger")
    return render_template("admin/login.html")


@admin_bp.route("/logout")
def admin_logout():
    browser_session.clear()
    return redirect(url_for("admin.login"))


@admin_bp.route("/")
@admin_required
def dashboard():
    stats = {
        "active_sessions": query_db("SELECT COUNT(*) AS count FROM sessions WHERE state = 'active'", one=True)["count"],
        "known_devices": query_db("SELECT COUNT(*) AS count FROM devices", one=True)["count"],
        "daily_earnings": query_db("SELECT COALESCE(SUM(cents), 0) AS total FROM coin_events WHERE date(created_at) = date('now')", one=True)["total"],
        "total_coins": query_db("SELECT COUNT(*) AS count FROM coin_events", one=True)["count"],
    }
    sessions = query_db(
        """
        SELECT s.*, d.hostname, d.block_reason
        FROM sessions s
        JOIN devices d ON d.id = s.device_id
        WHERE s.state IN ('active', 'paused')
        ORDER BY s.last_seen DESC
        LIMIT 20
        """
    )
    devices = query_db("SELECT * FROM devices ORDER BY last_seen DESC LIMIT 20")
    pricing_rows = get_pricing_rows()
    audit_rows = query_db("SELECT * FROM audit_log ORDER BY id DESC LIMIT 20")
    sales_rows = query_db(
        """
        SELECT
            date(created_at) AS day,
            COALESCE(SUM(cents), 0) AS total_cents,
            COUNT(*) AS total_transactions,
            COALESCE(SUM(minutes_awarded), 0) AS total_minutes
        FROM coin_events
        WHERE date(created_at) >= date('now', '-13 days')
        GROUP BY date(created_at)
        ORDER BY day ASC
        """
    )
    sales_by_day = {row["day"]: row for row in sales_rows}
    start_day = date.today() - timedelta(days=13)
    sales_chart = []
    for offset in range(14):
        current_day = start_day + timedelta(days=offset)
        key = current_day.isoformat()
        row = sales_by_day.get(key)
        sales_chart.append(
            {
                "day": key,
                "label": current_day.strftime("%b %d"),
                "cents": row["total_cents"] if row else 0,
                "transactions": row["total_transactions"] if row else 0,
                "minutes": row["total_minutes"] if row else 0,
            }
        )
    weekly_sales_cents = sum(item["cents"] for item in sales_chart[-7:])
    weekly_sales_transactions = sum(item["transactions"] for item in sales_chart[-7:])
    best_sales_day = max(sales_chart, key=lambda item: item["cents"], default=None)
    return render_template(
        "admin/dashboard.html",
        stats=stats,
        sessions=sessions,
        devices=devices,
        pricing_rows=pricing_rows,
        audit_rows=audit_rows,
        system=system_status(),
        bandwidth=get_bandwidth_snapshot(),
        license_info=license_status(),
        sales_chart=sales_chart,
        sales_chart_json=json.dumps(sales_chart),
        weekly_sales_cents=weekly_sales_cents,
        weekly_sales_transactions=weekly_sales_transactions,
        best_sales_day=best_sales_day,
        current_time=datetime.now().strftime("%b %d, %Y %H:%M"),
        portal_settings={
            "site_name": query_db("SELECT value FROM settings WHERE key = 'site_name'", one=True)["value"],
            "portal_notice": query_db("SELECT value FROM settings WHERE key = 'portal_notice'", one=True)["value"],
        },
    )


@admin_bp.route("/license")
@admin_required
def license_page():
    return render_template("admin/license.html", license_info=license_status())


@admin_bp.route("/license", methods=["POST"])
@admin_required
def activate_license_route():
    actor = browser_session.get("admin_user", "local_admin")
    license_key = (request.form.get("license_key", "") or "").strip()
    if not license_key:
        flash("License key is required.", "danger")
        return redirect(url_for("admin.license_page"))
    success, message = activate_license(
        "",
        "",
        actor=actor,
        license_token=license_key,
    )
    flash(message, "success" if success else "danger")
    return redirect(url_for("admin.license_page"))


@admin_bp.route("/devices")
@admin_required
def devices():
    return render_template("admin/devices.html", devices=query_db("SELECT * FROM devices ORDER BY last_seen DESC"))


@admin_bp.route("/devices/<mac_address>/block", methods=["POST"])
@admin_required
def admin_block_device(mac_address: str):
    block_minutes = parse_positive_int(request.form.get("minutes"), 30, minimum=1, maximum=1440)
    block_device(mac_address, "admin_block", block_minutes)
    current = current_session_for_mac(mac_address)
    if current:
        end_session(current["id"], "blocked")
    flash("Device blocked.", "warning")
    return redirect(request.referrer or url_for("admin.devices"))


@admin_bp.route("/devices/<mac_address>/add-time", methods=["POST"])
@admin_required
def admin_add_device_time(mac_address: str):
    add_device_minutes(mac_address, parse_positive_int(request.form.get("minutes"), 15, minimum=1, maximum=1440))
    flash("Time added to device wallet.", "success")
    return redirect(request.referrer or url_for("admin.devices"))


@admin_bp.route("/pricing", methods=["POST"])
@admin_required
def pricing():
    rows = query_db("SELECT id FROM pricing ORDER BY coin_value ASC")
    for row in rows:
        coin_value = parse_positive_int(request.form.get(f"coin_value_{row['id']}"), 1, minimum=1, maximum=100)
        minutes = parse_positive_int(request.form.get(f"minutes_{row['id']}"), 5, minimum=1, maximum=10000)
        execute_db("UPDATE pricing SET coin_value = ?, minutes = ? WHERE id = ?", (coin_value, minutes, row["id"]))
    log_audit(browser_session["admin_user"], "update_pricing", "Pricing table updated")
    flash("Pricing updated.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/branding", methods=["POST"])
@admin_required
def branding():
    site_name = request.form.get("site_name", "").strip()[:120]
    portal_notice = request.form.get("portal_notice", "").strip()[:255]
    current_branding = get_portal_branding()

    try:
        logo_path = save_brand_asset(request.files.get("portal_logo"), "portal-logo", current_branding["logo_path"])
        background_path = save_brand_asset(request.files.get("portal_background"), "portal-background", current_branding["background_path"])
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("admin.dashboard"))

    if site_name:
        execute_db("UPDATE settings SET value = ? WHERE key = 'site_name'", (site_name,))
    if portal_notice:
        execute_db("UPDATE settings SET value = ? WHERE key = 'portal_notice'", (portal_notice,))
    execute_db("UPDATE settings SET value = ? WHERE key = 'portal_logo_path'", (logo_path,))
    execute_db("UPDATE settings SET value = ? WHERE key = 'portal_background_path'", (background_path,))
    log_audit(browser_session["admin_user"], "update_branding", f"site_name={site_name or 'unchanged'}")
    flash("Portal branding updated.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/vouchers", methods=["GET", "POST"])
@admin_required
def vouchers():
    if request.method == "POST":
        plan_id = parse_positive_int(request.form.get("plan_id"), 1, minimum=1, maximum=100000)
        count = parse_positive_int(request.form.get("count"), 1, minimum=1, maximum=500)
        create_vouchers(plan_id, count)
        flash("Voucher batch generated.", "success")
    plans = query_db("SELECT * FROM plans WHERE is_active = 1 ORDER BY price ASC")
    vouchers = query_db(
        """
        SELECT v.*, p.name AS plan_name
        FROM vouchers v
        JOIN plans p ON p.id = v.plan_id
        ORDER BY v.id DESC
        LIMIT 100
        """
    )
    return render_template("admin/vouchers.html", plans=plans, vouchers=vouchers)


@admin_bp.route("/sessions/<int:session_id>/pause", methods=["POST"])
@admin_required
def admin_pause_session(session_id: int):
    pause_session(session_id)
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/sessions/<int:session_id>/resume", methods=["POST"])
@admin_required
def admin_resume_session(session_id: int):
    resume_session(session_id)
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/sessions/<int:session_id>/terminate", methods=["POST"])
@admin_required
def admin_terminate_session(session_id: int):
    end_session(session_id, "terminated")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/sessions/<int:session_id>/add-time", methods=["POST"])
@admin_required
def admin_add_session_time(session_id: int):
    add_time_to_session(session_id, parse_positive_int(request.form.get("minutes"), 15, minimum=1, maximum=1440))
    flash("Session extended.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/logs")
@admin_required
def logs():
    audit_rows = query_db("SELECT * FROM audit_log ORDER BY id DESC LIMIT 200")
    coin_rows = query_db("SELECT * FROM coin_events ORDER BY id DESC LIMIT 100")
    return render_template("admin/logs.html", audit_rows=audit_rows, coin_rows=coin_rows)


@admin_bp.route("/restart", methods=["POST"])
@admin_required
def admin_restart():
    restart_system()
    flash("System services restart requested.", "warning")
    return redirect(url_for("admin.dashboard"))
