from pathlib import Path
from uuid import uuid4

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.db import query_db


DEFAULT_LOGO_PATH = "img/logo-small.png"
DEFAULT_BACKGROUND_PATH = "img/bg.jpg"
UPLOAD_PREFIX = "uploads/branding/"
ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def get_portal_branding() -> dict[str, str]:
    logo_row = query_db("SELECT value FROM settings WHERE key = 'portal_logo_path'", one=True)
    background_row = query_db("SELECT value FROM settings WHERE key = 'portal_background_path'", one=True)
    logo_path = (logo_row["value"] if logo_row else "").strip() or DEFAULT_LOGO_PATH
    background_path = (background_row["value"] if background_row else "").strip() or DEFAULT_BACKGROUND_PATH
    return {"logo_path": logo_path, "background_path": background_path}


def save_brand_asset(upload: FileStorage | None, asset_name: str, previous_path: str = "") -> str:
    if not upload or not upload.filename:
        return previous_path

    suffix = Path(secure_filename(upload.filename)).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise ValueError(f"Unsupported file type. Allowed: {allowed}")

    upload_dir = Path(current_app.config["BRANDING_UPLOAD_DIR"])
    upload_dir.mkdir(parents=True, exist_ok=True)

    relative_path = f"{UPLOAD_PREFIX}{asset_name}-{uuid4().hex}{suffix}"
    destination = Path(current_app.static_folder) / relative_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    upload.save(destination)

    if previous_path.startswith(UPLOAD_PREFIX):
        old_file = Path(current_app.static_folder) / previous_path
        try:
            old_file.unlink(missing_ok=True)
        except OSError:
            pass

    return relative_path
