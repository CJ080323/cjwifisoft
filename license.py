from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, url_for

from .config import AppConfig
from .db import close_db, init_db
from .routes import portal_bp, admin_bp
from .services.branding import get_portal_branding
from .services.license import license_status
from .services.security import cleanup_login_attempts, client_ip, configure_logging, is_admin_origin_allowed, issue_csrf_token, validate_csrf_token


def _enforce_secure_runtime(app: Flask) -> None:
    if app.config.get("ALLOW_INSECURE_DEFAULTS"):
        return
    insecure_values = {
        "PISO_SECRET_KEY": {"change-me-in-production"},
        "PISO_ADMIN_PASSWORD": {"replace-with-strong-admin-password", "admin123"},
        "CJ_LICENSE_SEED": {"change-me-license-secret", "080323wvffcil23ucjmarialyn"},
    }
    current_values = {
        "PISO_SECRET_KEY": app.config["SECRET_KEY"],
        "PISO_ADMIN_PASSWORD": app.config["ADMIN_DEFAULT_PASSWORD"],
        "CJ_LICENSE_SEED": app.config["LICENSE_SIGNING_SECRET"],
    }
    unsafe = [key for key, unsafe_defaults in insecure_values.items() if current_values[key] in unsafe_defaults]
    if unsafe:
        joined = ", ".join(unsafe)
        raise RuntimeError(f"Insecure default secrets are not allowed in runtime. Set secure values for: {joined}")


def create_app() -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(AppConfig())
    _enforce_secure_runtime(app)
    Path(app.config["BRANDING_UPLOAD_DIR"]).mkdir(parents=True, exist_ok=True)

    init_db(app)
    with app.app_context():
        configure_logging()
    app.teardown_appcontext(close_db)
    app.register_blueprint(portal_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")

    @app.context_processor
    def inject_csrf_token():
        branding = get_portal_branding()
        branding["logo_url"] = url_for("static", filename=branding["logo_path"])
        branding["background_url"] = url_for("static", filename=branding["background_path"])
        return {
            "csrf_token": issue_csrf_token,
            "license_status_info": license_status(),
            "portal_branding": branding,
        }

    @app.before_request
    def enforce_admin_origin():
        cleanup_login_attempts()
        is_admin_path = request.path.startswith("/admin")
        request_secure = request.is_secure
        if app.config.get("TRUST_PROXY_HEADERS"):
            proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
            if proto:
                request_secure = proto == "https"
        if is_admin_path and app.config.get("REQUIRE_ADMIN_HTTPS") and not request_secure:
            abort(403)
        if request.path.startswith("/admin") and not is_admin_origin_allowed(client_ip()):
            abort(403)
        if request.endpoint == "static":
            return None
        status = license_status()
        allowed_endpoints = {
            "admin.login",
            "admin.license_page",
            "admin.activate_license_route",
        }
        if not status["valid"] and request.endpoint not in allowed_endpoints:
            if request.path.startswith("/admin"):
                return redirect(url_for("admin.license_page"))
            return render_template("license_required.html", license_info=status), 403
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and not validate_csrf_token(request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")):
            abort(400)

    @app.after_request
    def apply_security_headers(response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.path.startswith("/admin"):
            response.headers["Cache-Control"] = "no-store, max-age=0"
        if app.config.get("HSTS_ENABLED"):
            request_secure = request.is_secure
            if app.config.get("TRUST_PROXY_HEADERS"):
                proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
                if proto:
                    request_secure = proto == "https"
            if request_secure:
                response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    return app
