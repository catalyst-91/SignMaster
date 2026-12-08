"""Emergency message system: instant full-screen or banner messages over all content."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..emergency import active_broadcasts_for, affected_players, ser
from ..events import hub
from ..models import EmergencyBroadcast
from .common import get_or_404

router = APIRouter(tags=["emergency"])

PRESETS = [
    {"key": "evacuate", "title": "Evacuate now", "level": "evacuation",
     "message": "Please leave the building by the nearest exit. Do not use the lifts.", "style": {"layout": "fullscreen", "flash": True}},
    {"key": "lockdown", "title": "Lockdown", "level": "critical",
     "message": "Stay where you are. Move away from doors and windows and follow staff instructions.", "style": {"layout": "fullscreen", "flash": True}},
    {"key": "shelter", "title": "Shelter in place", "level": "critical",
     "message": "Severe weather warning. Stay indoors and away from windows.", "style": {"layout": "fullscreen"}},
    {"key": "medical", "title": "Medical emergency", "level": "warning",
     "message": "First aid officers please respond. Keep the area clear.", "style": {"layout": "banner"}},
    {"key": "allclear", "title": "All clear", "level": "info",
     "message": "The emergency is over. Thank you for your cooperation.", "style": {"layout": "banner"}},
]


class BroadcastIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    message: str = Field(default="", max_length=2000)
    level: Literal["info", "warning", "critical", "evacuation"] = "warning"
    scope: Literal["all", "sites", "groups", "players"] = "all"
    target_ids: list[Any] = []
    style: dict[str, Any] = {}
    duration_minutes: int | None = Field(default=None, ge=1, le=7 * 24 * 60)


def _push(db: Session, b: EmergencyBroadcast) -> int:
    players = affected_players(db, b)
    for p in players:
        hub.notify_player(p.id, {"type": "emergency", "broadcasts": active_broadcasts_for(db, p)})
    return len(players)


@router.get("/broadcasts/presets")
def presets(actor: Actor = Depends(require("players.read"))):
    return PRESETS


@router.get("/broadcasts")
def list_broadcasts(include_cleared: bool = False, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    stmt = select(EmergencyBroadcast).order_by(EmergencyBroadcast.id.desc()).limit(100)
    rows = [ser(b) for b in db.scalars(stmt)]
    return rows if include_cleared else [r for r in rows if r["active"]]


@router.post("/broadcasts", status_code=201)
def create_broadcast(body: BroadcastIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    if body.scope != "all" and not body.target_ids:
        raise HTTPException(422, "Choose at least one target")
    now = datetime.now(timezone.utc)
    b = EmergencyBroadcast(title=body.title, message=body.message, level=body.level, scope=body.scope,
                           target_ids=body.target_ids, style=body.style, starts_at=now,
                           ends_at=now + timedelta(minutes=body.duration_minutes) if body.duration_minutes else None,
                           created_by=actor.id if actor.kind == "user" else None)
    db.add(b)
    db.flush()
    audit(db, actor, "emergency.activate", "emergency", b.id, body.model_dump())
    db.commit()
    n = _push(db, b)
    hub.emit("emergency.activated", {"id": b.id, "title": b.title, "level": b.level, "players": n})
    return {**ser(b), "players": n}


@router.post("/broadcasts/{bid}/clear")
def clear_broadcast(bid: int, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    b = get_or_404(db, EmergencyBroadcast, bid, "Broadcast")
    if b.cleared_at is None:
        b.cleared_at = datetime.now(timezone.utc)
        audit(db, actor, "emergency.clear", "emergency", b.id)
        db.commit()
        _push(db, b)
        hub.emit("emergency.cleared", {"id": b.id, "title": b.title})
    return ser(b)
