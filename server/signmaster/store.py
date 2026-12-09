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
    # shown when nothing is scheduled and no fallback content exists (or always, when idle)
    "screensaver": {"mode": "clock", "media_ids": [], "rotate_s": 30, "show_name": False},
    "default_fallback": None,       # {"type": "playlist"|"layout"|"media", "id": N}
    # player health thresholds that raise alerts (see health.py)
    "health": {"storage_low_pct": 10, "storage_low_bytes": 1_000_000_000, "fps_low": 20,
               "stall_seconds": 30, "not_playing_seconds": 120, "memory_high_pct": 90},
    "touch_idle_return_s": 30,
    # automatic updates: server "auto" | "notify"; players "auto" | "off"; installs run between
    # window_start and window_end (hours, server time zone). See updates.py.
    # who must use two-factor sign-in: "none" | "admins" | "all" (single sign-on users are exempt;
    # their identity provider handles the second factor)
    "security": {"require_mfa": "none"},
    # this server's address as people reach it, for links in alert messages
    "public_url": "",
    "updates": {"check": True, "server": "auto", "players": "auto", "window_start": 2, "window_end": 5},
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
        if not row.key.startswith("_"):  # "_" keys hold server-private values (e.g. SSO client secret)
            out[row.key] = row.value
    return out
