"""Server profiles (primary + secondary address per player, for failover and later cloud moves) and
per-player local display controls: on-screen lock, PIN, and pushing settings to a screen."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import fleet
from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..manifest import content_changed, publish_player
from ..models import Player, ServerProfile, Site
from .common import get_or_404

router = APIRouter(tags=["fleet"])


def _url(v: str | None) -> str | None:
    if v is None or v == "":
        return None
    v = v.strip().rstrip("/")
    if not fleet.URL_RE.match(v):
        raise ValueError("must be an http:// or https:// address, e.g. https://signs.example.com")
    return v


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    primary_url: str
    secondary_url: str | None = None
    environment: Literal["local", "cloud", "staging"] = "local"
    site_id: int | None = None
    is_default: bool = False
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("primary_url")
    @classmethod
    def _p(cls, v: str) -> str:
        out = _url(v)
        if not out:
            raise ValueError("a primary address is required")
        return out

    @field_validator("secondary_url")
    @classmethod
    def _s(cls, v: str | None) -> str | None:
        return _url(v)


@router.get("/system/server-profiles")
def list_profiles(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    return [fleet.profile_dict(p) for p in db.scalars(select(ServerProfile).order_by(ServerProfile.name))]


def _save(db: Session, p: ServerProfile, body: ProfileIn) -> None:
    if body.site_id is not None and not db.get(Site, body.site_id):
        raise HTTPException(422, "Unknown site")
    if body.secondary_url and body.secondary_url == body.primary_url:
        raise HTTPException(422, "The secondary address must differ from the primary")
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    if body.is_default:
        for other in db.scalars(select(ServerProfile).where(ServerProfile.is_default.is_(True))):
            if other is not p:
                other.is_default = False


@router.post("/system/server-profiles", status_code=201)
def create_profile(body: ProfileIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    p = ServerProfile()
    with db.no_autoflush:
        _save(db, p, body)
    db.add(p)
    db.flush()
    audit(db, actor, "server_profile.create", "server_profile", str(p.id), body.model_dump())
    db.commit()
    content_changed(db)
    return fleet.profile_dict(p)


@router.put("/system/server-profiles/{pid}")
def update_profile(pid: int, body: ProfileIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    p = get_or_404(db, ServerProfile, pid, "Server profile")
    _save(db, p, body)
    audit(db, actor, "server_profile.update", "server_profile", str(p.id), body.model_dump())
    db.commit()
    content_changed(db)
    return fleet.profile_dict(p)


@router.delete("/system/server-profiles/{pid}", status_code=204)
def delete_profile(pid: int, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    p = get_or_404(db, ServerProfile, pid, "Server profile")
    for pl in db.scalars(select(Player)):
        if (pl.options or {}).get("server_profile_id") == pid:
            pl.options = {k: v for k, v in pl.options.items() if k != "server_profile_id"}
    db.delete(p)
    audit(db, actor, "server_profile.delete", "server_profile", str(pid), {})
    db.commit()
    content_changed(db)


class LocalIn(BaseModel):
    locked: bool | None = None
    pin: str | None = Field(default=None, pattern=r"^\d{4,8}$")  # 4-8 digits; "" not allowed, use reset_pin
    reset_pin: bool = False
    push: dict[str, Any] | None = None  # settings to apply on the screen now
    clear_push: bool = False


@router.get("/players/{player_id}/local")
def get_local(player_id: str, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    if not actor.can_site(p.site_id):
        raise HTTPException(404, "Player not found")
    loc = (p.options or {}).get("local") or {}
    return {"locked": bool(loc.get("locked")), "custom_pin": bool(loc.get("pin_hash")),
            "default_pin_hint": "last 4 characters of the player ID", "push": loc.get("push"),
            "reported": (p.status or {}).get("local_display"), "server_url": (p.status or {}).get("server_url"),
            "autostart": (p.status or {}).get("autostart")}


@router.put("/players/{player_id}/local")
def set_local(player_id: str, body: LocalIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    """Lock or unlock on-screen changes, set the setup PIN, or push settings to the screen. A push is
    applied once (by revision) even when the screen is locked: the lock only stops changes made on
    the screen itself."""
    p = get_or_404(db, Player, player_id, "Player")
    if not actor.can_site(p.site_id):
        raise HTTPException(404, "Player not found")
    opts = dict(p.options or {})
    loc = dict(opts.get("local") or {})
    detail: dict[str, Any] = {}
    if body.locked is not None:
        loc["locked"] = detail["locked"] = body.locked
    if body.pin:
        loc["pin_hash"] = fleet.pin_hash(body.pin)
        detail["pin"] = "changed"
    if body.reset_pin:
        loc.pop("pin_hash", None)
        detail["pin"] = "reset to default"
    if body.push is not None:
        settings = fleet.clean_local(body.push)
        if not settings:
            raise HTTPException(422, "Nothing to push: give orientation, fit, safe, text_scale or resolution")
        rev = int((loc.get("push") or {}).get("rev") or 0) + 1
        loc["push"] = {"rev": rev, "settings": settings}
        detail["push"] = settings
    if body.clear_push:
        loc.pop("push", None)
        detail["push"] = None
    opts["local"] = loc
    p.options = opts
    audit(db, actor, "player.local_display", "player", p.id, detail)
    db.commit()
    publish_player(db, p, note="local display settings")
    db.commit()
    return get_local(player_id, actor, db)
