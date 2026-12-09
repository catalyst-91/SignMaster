"""Outbound alert channels: email, Microsoft Teams, Slack and SMS."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import notify
from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..models import NotifyChannel, NotifyLog
from ..secretbox import SECRET_KEYS
from .common import get_or_404, iso

router = APIRouter(prefix="/notifications", tags=["notifications"])
MASK = "********"


def _mask(cfg: dict[str, Any]) -> dict[str, Any]:
    return {k: (MASK if k in SECRET_KEYS and v else v) for k, v in (cfg or {}).items()}


def _merge(old: dict[str, Any] | None, new: dict[str, Any]) -> dict[str, Any]:
    return {k: ((old or {}).get(k) if k in SECRET_KEYS and v == MASK else v) for k, v in new.items()}


def ser(ch: NotifyChannel) -> dict[str, Any]:
    return {"id": ch.id, "name": ch.name, "kind": ch.kind, "config": _mask(ch.config), "events": ch.events or [],
            "site_ids": ch.site_ids or [], "offline_minutes": ch.offline_minutes, "daily_hour": ch.daily_hour,
            "enabled": ch.enabled, "last_status": ch.last_status, "last_error": ch.last_error,
            "last_sent_at": iso(ch.last_sent_at), "created_at": iso(ch.created_at)}


class ChannelIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str
    config: dict[str, Any] = {}
    events: list[str] = []
    site_ids: list[int] = []
    offline_minutes: int = Field(default=10, ge=1, le=1440)
    daily_hour: int = Field(default=8, ge=0, le=23)
    enabled: bool = True


class ChannelPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    config: dict[str, Any] | None = None
    events: list[str] | None = None
    site_ids: list[int] | None = None
    offline_minutes: int | None = Field(default=None, ge=1, le=1440)
    daily_hour: int | None = Field(default=None, ge=0, le=23)
    enabled: bool | None = None


def _clean_config(kind: str, cfg: dict[str, Any]) -> dict[str, Any]:
    cfg = dict(cfg)
    if isinstance(cfg.get("to"), str):
        cfg["to"] = [x.strip() for x in cfg["to"].replace(";", ",").replace("\n", ",").split(",") if x.strip()]
    try:
        notify.validate_channel(kind, cfg)
    except notify.NotifyError as exc:
        raise HTTPException(422, str(exc))
    return cfg


def _check_events(events: list[str]) -> None:
    bad = [e for e in events if e not in notify.EVENTS]
    if bad:
        raise HTTPException(422, f"Unknown notices: {', '.join(bad)}")


@router.get("/meta")
def meta(actor: Actor = Depends(require("system.manage"))):
    return {"kinds": list(notify.KINDS), "events": list(notify.EVENTS)}


@router.get("/channels")
def list_channels(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    return [ser(c) for c in db.scalars(select(NotifyChannel).order_by(NotifyChannel.name))]


@router.post("/channels", status_code=201)
def create_channel(body: ChannelIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    _check_events(body.events)
    ch = NotifyChannel(name=body.name, kind=body.kind, config=_clean_config(body.kind, body.config), events=body.events,
                       site_ids=body.site_ids, offline_minutes=body.offline_minutes, daily_hour=body.daily_hour,
                       enabled=body.enabled)
    db.add(ch)
    db.flush()
    audit(db, actor, "notify.create", "notify_channel", ch.id, {"name": ch.name, "kind": ch.kind})
    db.commit()
    return ser(ch)


@router.patch("/channels/{cid}")
def update_channel(cid: int, body: ChannelPatch, actor: Actor = Depends(require("system.manage")),
                   db: Session = Depends(get_db)):
    ch = get_or_404(db, NotifyChannel, cid, "Channel")
    data = body.model_dump(exclude_unset=True)
    if "events" in data:
        _check_events(data["events"])
    if "config" in data:
        ch.config = _clean_config(ch.kind, _merge(ch.config, data.pop("config")))
    for k, v in data.items():
        setattr(ch, k, v)
    audit(db, actor, "notify.update", "notify_channel", ch.id, {k: v for k, v in data.items()})
    db.commit()
    return ser(ch)


@router.delete("/channels/{cid}")
def delete_channel(cid: int, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    ch = get_or_404(db, NotifyChannel, cid, "Channel")
    audit(db, actor, "notify.delete", "notify_channel", ch.id, {"name": ch.name})
    db.delete(ch)
    db.commit()
    return {"ok": True}


@router.post("/channels/{cid}/test")
def test_channel(cid: int, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    ch = get_or_404(db, NotifyChannel, cid, "Channel")
    entry = notify.deliver(db, ch, "test", notify.Message(
        "Test message from SIGNMASTER", [f"Alerts for '{ch.name}' will arrive here."], "info", notify._link(db, "/")))
    db.commit()
    if entry is None or not entry.ok:
        raise HTTPException(502, f"Couldn't send: {entry.error if entry else 'unknown error'}")
    return {"ok": True}


@router.post("/channels/{cid}/summary")
def send_summary_now(cid: int, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    """Send today's summary now, to see what it looks like."""
    from datetime import datetime, timezone
    ch = get_or_404(db, NotifyChannel, cid, "Channel")
    entry = notify.deliver(db, ch, "daily_summary", notify.daily_summary(db, ch, datetime.now(timezone.utc)))
    db.commit()
    if entry is None or not entry.ok:
        raise HTTPException(502, f"Couldn't send: {entry.error if entry else 'unknown error'}")
    return {"ok": True}


@router.get("/log")
def delivery_log(channel_id: int | None = None, limit: int = 50, actor: Actor = Depends(require("system.manage")),
                 db: Session = Depends(get_db)):
    q = select(NotifyLog).order_by(NotifyLog.id.desc()).limit(min(max(limit, 1), 500))
    if channel_id:
        q = q.where(NotifyLog.channel_id == channel_id)
    return [{"id": e.id, "channel_id": e.channel_id, "event": e.event, "title": e.title, "ok": e.ok, "error": e.error,
             "created_at": iso(e.created_at)} for e in db.scalars(q)]


class SmtpIn(BaseModel):
    host: str | None = Field(default=None, max_length=255)
    port: int | None = Field(default=None, ge=1, le=65535)
    security: str | None = None
    username: str | None = Field(default=None, max_length=255)
    password: str | None = Field(default=None, max_length=500)
    from_addr: str | None = Field(default=None, max_length=320)


@router.get("/smtp")
def get_smtp(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    return notify.public_smtp(notify.load_smtp(db))


@router.put("/smtp")
def put_smtp(body: SmtpIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    try:
        out = notify.save_smtp(db, body.model_dump(exclude_none=True))
    except notify.NotifyError as exc:
        raise HTTPException(422, str(exc))
    audit(db, actor, "settings.smtp", "settings", None, {k: v for k, v in body.model_dump(exclude_none=True).items()
                                                          if k != "password"})
    db.commit()
    return out
