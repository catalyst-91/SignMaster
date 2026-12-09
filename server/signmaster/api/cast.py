"""Screen sharing endpoints: staff turn it on, guests join with the code, and the browser and the
player swap WebRTC setup messages through here. See cast.py."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import cast as castmod
from ..audit import audit
from ..cast import relay
from ..db import get_db
from ..deps import Actor, client_ip, current_device, require
from ..events import hub
from ..manifest import publish_player
from ..models import Player
from ..ratelimit import limiter
from .common import get_or_404

router = APIRouter(tags=["screen sharing"])
MAX_SIGNAL = 64_000
GUEST_TYPES = {"offer", "candidate", "bye"}
PLAYER_TYPES = {"answer", "candidate", "bye", "error", "playing"}


def _status(p: Player) -> dict[str, Any]:
    cfg = p.cast or {}
    on = castmod.active(cfg)
    s = relay.for_player(p.id) if on else None
    return {"player_id": p.id, "name": p.name, "enabled": on, "code": cfg.get("code") if on else None,
            "until": cfg.get("until") if on else None, "show_code": bool(cfg.get("show_code")), "airplay": bool(cfg.get("airplay", True)),
            "join_path": "/cast", "online": p.id in hub.players,
            "guest": {"name": s.guest, "seconds": int(__import__("time").monotonic() - s.started)} if s else None,
            "airplay_available": bool((p.capabilities or {}).get("airplay"))}


class CastIn(BaseModel):
    enabled: bool
    minutes: int = Field(60, ge=0, le=720)  # 0 = until turned off
    show_code: bool = False
    airplay: bool = True
    new_code: bool = False
    keep_until: bool = False  # changing options while on: keep the current end time


@router.post("/players/{player_id}/cast")
def set_cast(player_id: str, body: CastIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    if not actor.can_site(p.site_id):
        raise HTTPException(403, "Not allowed for this site")
    cur = p.cast or {}
    if body.enabled:
        code = cur.get("code") if castmod.active(cur) and not body.new_code else None
        if not code:
            taken = {(x.cast or {}).get("code") for x in db.scalars(select(Player).where(Player.cast.is_not(None)))}
            code = castmod.new_code({c for c in taken if c})
        if body.keep_until and castmod.active(cur):
            until = cur.get("until")
        else:
            until = (datetime.now(timezone.utc) + timedelta(minutes=body.minutes)).isoformat() if body.minutes else None
        p.cast = {"enabled": True, "code": code, "until": until, "show_code": body.show_code, "airplay": body.airplay, "by": actor.name}
        if body.new_code:
            relay.end_player(p.id, "new code")
    else:
        p.cast = None
        relay.end_player(p.id, "turned off")
    audit(db, actor, "player.cast", "player", p.id, {"enabled": body.enabled, "minutes": body.minutes, "show_code": body.show_code})
    publish_player(db, p, note="screen sharing " + ("on" if body.enabled else "off"))
    db.commit()
    hub.emit("cast", {"player_id": p.id, "enabled": body.enabled})
    return _status(p)


@router.get("/cast/screens")
def cast_screens(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Player).where(Player.cast.is_not(None))).all()
    return [_status(p) for p in rows if castmod.active(p.cast) and actor.can_site(p.site_id)]


@router.get("/players/{player_id}/cast")
def get_cast(player_id: str, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    return _status(get_or_404(db, Player, player_id, "Player"))


# ------------------------------------------------------------------ guests (no sign-in)
class JoinIn(BaseModel):
    code: str = Field(min_length=6, max_length=12)
    name: str = Field("", max_length=60)


@router.post("/cast/join")
def join(body: JoinIn, request: Request, db: Session = Depends(get_db)):
    if not limiter.hit(f"cast-join:{client_ip(request)}", 10, 60):
        raise HTTPException(429, "Too many tries. Wait a minute and try again.")
    code = "".join(ch for ch in body.code if ch.isdigit())
    p = next((x for x in db.scalars(select(Player).where(Player.cast.is_not(None)))
              if castmod.active(x.cast) and (x.cast or {}).get("code") == code), None)
    if p is None:
        raise HTTPException(404, "That code isn't right, or sharing has been turned off. Check the code with staff.")
    if p.id not in hub.players:
        raise HTTPException(409, f"{p.name} isn't connected right now. Ask staff to check the screen.")
    busy = relay.for_player(p.id)
    if busy:
        raise HTTPException(409, f"Someone else is sharing to {p.name}. Ask them to stop first.")
    s = relay.start(p.id, p.name, (body.name or "").strip() or "A guest")
    audit(db, None, "player.cast_join", "player", p.id, {"guest": s.guest})
    db.commit()
    hub.emit("cast_join", {"player_id": p.id, "guest": s.guest})
    return {"session": s.id, "token": s.token, "screen": p.name}


class SignalIn(BaseModel):
    token: str
    msg: dict[str, Any]


def _check(msg: dict[str, Any], allowed: set[str]) -> None:
    if msg.get("type") not in allowed or len(json.dumps(msg)) > MAX_SIGNAL:
        raise HTTPException(422, "Bad message")


@router.post("/cast/s/{sid}/signal")
def guest_signal(sid: str, body: SignalIn, request: Request):
    if not limiter.hit(f"cast-sig:{sid}", 300, 60):
        raise HTTPException(429, "Too many messages")
    s = relay.get(sid, body.token)
    if s is None:
        raise HTTPException(404, "This sharing session has ended")
    _check(body.msg, GUEST_TYPES)
    if body.msg["type"] == "bye":
        relay.end(sid, "guest stopped")
        return {"ok": True}
    relay.to_player(s, body.msg)
    return {"ok": True}


@router.get("/cast/s/{sid}/poll")
def guest_poll(sid: str, token: str = Query(...), since: int = Query(0, ge=0)):
    relay.expire()
    s = relay.get(sid, token)
    if s is None:
        return {"ended": True, "messages": []}
    return {"ended": False, "messages": relay.poll(s, since)}


# ------------------------------------------------------------------ the player's side
class DeviceSignalIn(BaseModel):
    msg: dict[str, Any]


@router.post("/device/cast/{sid}/signal")
def device_signal(sid: str, body: DeviceSignalIn, player: Player = Depends(current_device)):
    s = relay.get(sid)
    if s is None or s.player_id != player.id:
        raise HTTPException(404, "No such session")
    _check(body.msg, PLAYER_TYPES)
    relay.to_guest_push(s, body.msg)
    if body.msg["type"] == "playing":
        hub.emit("cast_playing", {"player_id": player.id, "guest": s.guest})
    if body.msg["type"] in ("bye", "error"):
        relay.end(sid, body.msg["type"])
    return {"ok": True}


@router.get("/device/qr.svg")
def device_qr(data: str = Query("", max_length=500), player: Player = Depends(current_device)):
    """A QR code for the player to show (the sharing link), so it needn't draw one itself."""
    from fastapi.responses import Response
    from ..manifest import _qr_svg
    return Response(_qr_svg(data), media_type="image/svg+xml")


def clear_finished(db: Session) -> int:
    """Turn sharing off on screens whose time is up (players also stop by themselves)."""
    n = 0
    for p in db.scalars(select(Player).where(Player.cast.is_not(None))).all():
        if not castmod.active(p.cast):
            p.cast = None
            relay.end_player(p.id, "time up")
            publish_player(db, p, note="screen sharing ended")
            n += 1
    if n:
        db.commit()
    relay.expire()
    return n
