"""Runtime settings persisted in the database (editable from the dashboard)."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .models import Setting

DEFAULTS: dict[str, Any] = {
    "server_name": "SIGNMASTER",
    "auto_publish": True,          # publish manifests immediately when content changes
    "require_approval": False,     # exclude unapproved content from manifests
    "default_timezone": "Australia/Brisbane",
    "holiday_region": "AU-QLD",
    "idle_message": "SIGNMASTER",
    "weather_provider": "open-meteo",
    "backup_encrypt_password_set": False,
    "storage_quota_mb": 0,         # 0 = unlimited
    "setup_complete": False,
}


def get_setting(db: Session, key: str) -> Any:
    row = db.get(Setting, key)
    if row is None:
        return DEFAULTS.get(key)
    return row.value


def set_setting(db: Session, key: str, value: Any) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=value))
    else:
        row.value = value


def all_settings(db: Session) -> dict[str, Any]:
    out = dict(DEFAULTS)
    for row in db.query(Setting).all():
        out[row.key] = row.value
    return out
