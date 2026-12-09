"""Conditions for conditional schedules: weather, data values, switches and sensors."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import conditions as cond
from ..audit import audit
from ..db import get_db
from ..deps import Actor, client_ip, require
from ..models import Condition, DataSource, Schedule
from ..ratelimit import limiter
from ..security import new_token, token_hash
from .common import get_or_404, iso

router = APIRouter(tags=["conditions"])


class ConditionIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str
    config: dict[str, Any] = {}


def _clean(db: Session, body: ConditionIn) -> dict[str, Any]:
    if body.kind not in cond.KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(cond.KINDS)}")
    c = body.config or {}
    out: dict[str, Any] = {}
    if body.kind in ("weather", "data"):
        ds = db.get(DataSource, c.get("datasource_id")) if c.get("datasource_id") else None
        if ds is None:
            raise HTTPException(422, "Choose a data source")
        if body.kind == "weather" and ds.kind != "weather":
            raise HTTPException(422, "Choose a weather data source")
        out["datasource_id"] = ds.id
    if body.kind == "weather":
        if c.get("test") not in cond.WEATHER_TESTS:
            raise HTTPException(422, "Choose what to check")
        out["test"] = c["test"]
        if c["test"] in cond.NEEDS_NUMBER:
            if cond._num(c.get("value")) is None:
                raise HTTPException(422, "Enter a number to compare with")
            out["value"] = cond._num(c.get("value"))
    if body.kind in ("data", "sensor"):
        if c.get("op", "eq") not in cond.OPS:
            raise HTTPException(422, "Choose how to compare")
        out["op"] = c.get("op", "eq")
        if out["op"] not in ("empty", "not_empty"):
            v = c.get("value")
            if v is None or str(v).strip() == "":
                raise HTTPException(422, "Enter a value to compare with")
            out["value"] = str(v).strip()[:200]
    if body.kind == "data":
        if not str(c.get("path") or "").strip():
            raise HTTPException(422, "Choose which value to check")
        out["path"] = str(c["path"]).strip()[:300]
    if body.kind == "switch" and c.get("auto_off_minutes"):
        m = cond._num(c.get("auto_off_minutes"))
        if m is None or not 1 <= m <= 60 * 24 * 7:
            raise HTTPException(422, "Turn off after must be between 1 minute and 7 days")
        out["auto_off_minutes"] = int(m)
    if body.kind == "sensor" and c.get("stale_minutes"):
        m = cond._num(c.get("stale_minutes"))
        if m is None or not 1 <= m <= 60 * 24 * 7:
            raise HTTPException(422, "Readings count as missing after 1 minute to 7 days")
        out["stale_minutes"] = int(m)
    return out


def ser(db: Session, c: Condition) -> dict[str, Any]:
    used = [{"id": s.id, "name": s.name, "negate": s.condition_negate}
            for s in db.scalars(select(Schedule).where(Schedule.condition_id == c.id).order_by(Schedule.name))]
    return {"id": c.id, "name": c.name, "kind": c.kind, "config": c.config or {}, "state": c.state, "value": c.value,
            "error": c.error, "has_link": bool(c.hook_hash), "on_until": iso(c.on_until), "reading_at": iso(c.reading_at),
            "changed_at": iso(c.changed_at), "history": c.history or [], "schedules": used,
            "link_path": "/api/v1/condition-hooks/" if c.kind in ("switch", "sensor") else None}


def _new_link(c: Condition) -> str:
    token = new_token("smc_", 24)
    c.hook_hash = token_hash(token)
    return token


@router.get("/conditions/meta")
def meta(actor: Actor = Depends(require("schedules.read"))):
    return {"kinds": list(cond.KINDS), "weather_tests": cond.WEATHER_TESTS, "ops": cond.OPS,
            "needs_number": sorted(cond.NEEDS_NUMBER)}


@router.get("/conditions")
def list_conditions(actor: Actor = Depends(require("schedules.read")), db: Session = Depends(get_db)):
    return [ser(db, c) for c in db.scalars(select(Condition).order_by(Condition.name))]


@router.get("/conditions/fields/{ds_id}")
def fields(ds_id: int, actor: Actor = Depends(require("schedules.read")), db: Session = Depends(get_db)):
    """Values a data condition can check, with what each one is right now."""
    ds = get_or_404(db, DataSource, ds_id, "Data source")
    return [{"path": p, "sample": cond.describe_value(v)} for p, v in cond.paths(ds.cached_data)]


@router.post("/conditions", status_code=201)
def create(body: ConditionIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    c = Condition(name=body.name.strip(), kind=body.kind, config=_clean(db, body), history=[])
    db.add(c)
    db.flush()
    token = _new_link(c) if c.kind in ("switch", "sensor") else None
    if c.kind == "switch":
        c.state, c.value = False, "Off"
    cond.refresh(db, c, why="created")
    audit(db, actor, "condition.create", "condition", c.id, {"name": c.name, "kind": c.kind})
    db.commit()
    cond.broadcast(db)
    return {**ser(db, c), **({"token": token} if token else {})}


@router.put("/conditions/{cid}")
def update(cid: int, body: ConditionIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    c = get_or_404(db, Condition, cid, "Condition")
    if body.kind != c.kind:
        raise HTTPException(422, "A condition's kind can't be changed. Make a new one instead.")
    c.name, c.config = body.name.strip(), _clean(db, body)
    cond.refresh(db, c, why="edited")
    audit(db, actor, "condition.update", "condition", c.id, {"name": c.name})
    db.commit()
    cond.broadcast(db)
    return ser(db, c)


@router.delete("/conditions/{cid}")
def delete(cid: int, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    c = get_or_404(db, Condition, cid, "Condition")
    used = list(db.scalars(select(Schedule.name).where(Schedule.condition_id == c.id)))
    if used:
        raise HTTPException(409, f"Used by {', '.join(used[:5])}{'…' if len(used) > 5 else ''}. "
                                 "Remove it from those schedules first.")
    audit(db, actor, "condition.delete", "condition", c.id, {"name": c.name})
    db.delete(c)
    db.commit()
    cond.broadcast(db)
    return {"ok": True}


class SetIn(BaseModel):
    state: bool
    minutes: float | None = Field(default=None, ge=1, le=60 * 24 * 7)


@router.post("/conditions/{cid}/set")
def set_state(cid: int, body: SetIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    """Turn a switch on or off from the dashboard."""
    c = get_or_404(db, Condition, cid, "Condition")
    if c.kind != "switch":
        raise HTTPException(422, "Only switches can be turned on and off by hand")
    cond.set_switch(db, c, body.state, body.minutes, datetime.now(timezone.utc), f"turned {'on' if body.state else 'off'} by {actor.name}")
    audit(db, actor, "condition.set", "condition", c.id, {"state": body.state})
    db.commit()
    cond.broadcast(db)
    return ser(db, c)


@router.post("/conditions/{cid}/link")
def new_link(cid: int, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    """Make a new private link. The old one stops working."""
    c = get_or_404(db, Condition, cid, "Condition")
    if c.kind not in ("switch", "sensor"):
        raise HTTPException(422, "Only switches and sensors have a link")
    token = _new_link(c)
    audit(db, actor, "condition.link", "condition", c.id)
    db.commit()
    return {"token": token}


@router.post("/condition-hooks/{token}")
async def hook(token: str, request: Request, db: Session = Depends(get_db)):
    """For buttons, tills, booking systems, home-automation hubs and sensors. No sign-in: the link
    itself is the secret. Switches take ``{"state": "on"|"off"|"toggle", "minutes": 30}``; sensors take
    ``{"value": 23.5}``. Query parameters work too (``?state=on`` or ``?value=23.5``) for devices that
    can't send a body."""
    if not limiter.hit(f"condhook:{client_ip(request)}", 120, 60):
        raise HTTPException(429, "Too many requests")
    c = db.scalar(select(Condition).where(Condition.hook_hash == token_hash(token))) if token.startswith("smc_") else None
    if c is None:
        raise HTTPException(404, "Unknown link")
    body: dict[str, Any] = dict(request.query_params)
    if (request.headers.get("content-type") or "").startswith("application/json"):
        try:
            j = await request.json()
        except ValueError:
            raise HTTPException(400, "Body isn't valid JSON")
        if isinstance(j, dict):
            body.update(j)
        else:
            body["value"] = j
    now = datetime.now(timezone.utc)
    if c.kind == "switch":
        raw = body.get("state", "toggle")
        if isinstance(raw, bool):
            state: bool | str = raw
        else:
            r = str(raw).strip().lower()
            if r in ("on", "true", "1", "yes"):
                state = True
            elif r in ("off", "false", "0", "no"):
                state = False
            elif r == "toggle":
                state = "toggle"
            else:
                raise HTTPException(422, "state must be on, off or toggle")
        minutes = cond._num(body.get("minutes")) if body.get("minutes") not in (None, "") else None
        if minutes is not None and not 1 <= minutes <= 60 * 24 * 7:
            raise HTTPException(422, "minutes must be between 1 and 10080")
        cond.set_switch(db, c, state, minutes, now, "link")
    else:
        if "value" not in body:
            raise HTTPException(422, "Send a value")
        cond.set_reading(db, c, body["value"], now, "reading")
    db.commit()
    cond.broadcast(db)
    return {"ok": True, "state": c.state, "value": c.value}
