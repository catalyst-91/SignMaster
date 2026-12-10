"""Fleet foundations sent to every player in its manifest:

* server profiles: which primary and secondary server addresses a player uses, so it fails over to
  the secondary by itself and a move to new hosting (another building or a cloud provider) is a
  profile change, not a player rebuild;
* local display settings: what an installer may change on the screen itself (orientation, sizing,
  safe area, text scale, resolution), the lock and PIN that protect it, a push from the dashboard,
  and the last settings the screen reported, so a replacement device comes up looking the same;
* launch on startup.

Precedence on the player (see player/src/local.ts): emergency and kill switch always win; then a
dashboard push; then on-screen settings unless locked; then the player's dashboard settings.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Player, ServerProfile

ORIENTATIONS = ("landscape", "portrait", "landscape_flipped", "portrait_flipped")
FITS = ("fit", "fill", "stretch", "custom")
URL_RE = re.compile(r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?(/[^\s]*)?$")


def pin_hash(pin: str) -> str:
    """SHA-256 of the PIN, salted with nothing secret: the PIN only keeps passers-by out of the
    on-screen setup, it is not a credential. The player compares hashes so the manifest never
    carries the PIN itself."""
    return hashlib.sha256(("signmaster-local:" + pin).encode()).hexdigest()


def clean_local(v: dict[str, Any] | None) -> dict[str, Any]:
    """Keep only known keys with sane values (from a heartbeat or a dashboard push)."""
    v = v or {}
    out: dict[str, Any] = {}
    if v.get("orientation") in ORIENTATIONS:
        out["orientation"] = v["orientation"]
    if v.get("fit") in FITS:
        out["fit"] = v["fit"]
    c = v.get("custom")
    if isinstance(c, dict):
        out["custom"] = {k: max(-50.0, min(50.0, float(c.get(k) or 0))) for k in ("x", "y")}
        out["custom"]["scale"] = max(0.25, min(4.0, float(c.get("scale") or 1)))
    s = v.get("safe")
    if isinstance(s, dict):
        out["safe"] = {k: max(0.0, min(25.0, float(s.get(k) or 0))) for k in ("top", "right", "bottom", "left")}
    if v.get("text_scale") is not None:
        out["text_scale"] = max(0.5, min(3.0, float(v["text_scale"])))
    r = v.get("resolution")
    if isinstance(r, str) and (r == "" or re.fullmatch(r"\d{3,5}x\d{3,5}", r)):
        out["resolution"] = r
    if "server_profile" in v and (v["server_profile"] is None or isinstance(v["server_profile"], int)):
        out["server_profile"] = v["server_profile"]
    if isinstance(v.get("autostart"), bool):
        out["autostart"] = v["autostart"]
    return out


def profile_dict(p: ServerProfile) -> dict[str, Any]:
    return {"id": p.id, "name": p.name, "primary_url": p.primary_url, "secondary_url": p.secondary_url,
            "environment": p.environment, "site_id": p.site_id, "is_default": p.is_default, "notes": p.notes}


def profile_for(db: Session, player: Player) -> ServerProfile | None:
    """Player's own choice, then its site's profile, then the default."""
    pid = (player.options or {}).get("server_profile_id")
    if pid:
        p = db.get(ServerProfile, int(pid))
        if p:
            return p
    if player.site_id:
        p = db.scalar(select(ServerProfile).where(ServerProfile.site_id == player.site_id).order_by(ServerProfile.id).limit(1))
        if p:
            return p
    return db.scalar(select(ServerProfile).where(ServerProfile.is_default.is_(True)).order_by(ServerProfile.id).limit(1))


def servers_block(db: Session, player: Player) -> dict[str, Any] | None:
    """None when no profiles exist: the player keeps using the address it was set up with."""
    profiles = db.scalars(select(ServerProfile).order_by(ServerProfile.name)).all()
    if not profiles:
        return None
    mine = profile_for(db, player)
    return {
        "profile_id": mine.id if mine else None,
        "urls": [u for u in ((mine.primary_url, mine.secondary_url) if mine else ()) if u],
        # every profile, for the on-screen dropdown (names and addresses are not secret)
        "profiles": [{"id": p.id, "name": p.name, "environment": p.environment,
                      "urls": [u for u in (p.primary_url, p.secondary_url) if u]} for p in profiles],
    }


def local_block(player: Player) -> dict[str, Any]:
    opts = player.options or {}
    loc = opts.get("local") or {}
    pin = loc.get("pin_hash") or pin_hash(player.id[-4:].upper())
    return {
        "locked": bool(loc.get("locked")),
        "pin_hash": pin,
        # pushed from the dashboard: applied once per revision, on-screen lock or not
        "push": loc.get("push") or None,
        # last settings the screen reported: a replacement device with none of its own adopts them
        "backup": clean_local((player.status or {}).get("local_display")) or None,
    }


def autostart(player: Player) -> bool:
    return bool((player.options or {}).get("autostart", True))
