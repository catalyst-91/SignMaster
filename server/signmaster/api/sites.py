"""Sites, player groups and sync groups."""
from __future__ import annotations

import time
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..manifest import content_changed
from ..models import Player, PlayerGroup, PlayerGroupMember, Site, SyncGroup
from .common import get_or_404, ser_group

router = APIRouter(tags=["sites"])


class SiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    timezone: str = "Australia/Brisbane"
    address: str | None = None
    notes: str | None = None
    options: dict[str, Any] | None = None  # wayfinding destinations etc; omitted = unchanged


def _tz(tz: str) -> None:
    try:
        ZoneInfo(tz)
    except Exception:
        raise HTTPException(422, f"Unknown timezone '{tz}'")


@router.get("/sites")
def list_sites(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    from ..peers import site_summary
    return [{"id": s.id, "name": s.name, "timezone": s.timezone, "address": s.address, "notes": s.notes,
             "options": s.options or {}, "sharing": site_summary(db, s)}
            for s in db.scalars(select(Site).order_by(Site.name)) if actor.can_site(s.id)]


@router.post("/sites", status_code=201)
def create_site(body: SiteIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    _tz(body.timezone)
    s = Site(**{**body.model_dump(), "options": body.options or {}})
    db.add(s)
    db.flush()
    audit(db, actor, "site.create", "site", s.id, body.model_dump())
    db.commit()
    return {"id": s.id, **body.model_dump()}


@router.put("/sites/{site_id}")
def update_site(site_id: int, body: SiteIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    _tz(body.timezone)
    s = get_or_404(db, Site, site_id, "Site")
    for k, v in body.model_dump(exclude_none=False).items():
        if k == "options" and v is None:
            continue
        setattr(s, k, v)
    audit(db, actor, "site.update", "site", s.id, body.model_dump())
    db.commit()
    content_changed(db)
    return {"id": s.id, **body.model_dump()}


@router.delete("/sites/{site_id}")
def delete_site(site_id: int, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    s = get_or_404(db, Site, site_id, "Site")
    audit(db, actor, "site.delete", "site", s.id, {"name": s.name})
    db.delete(s)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ groups
class GroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    site_id: int | None = None
    description: str | None = None
    player_ids: list[str] = []


def _members(db: Session, gid: int) -> list[str]:
    return list(db.scalars(select(PlayerGroupMember.player_id).where(PlayerGroupMember.group_id == gid)))


def _set_members(db: Session, gid: int, ids: list[str]) -> None:
    db.execute(delete(PlayerGroupMember).where(PlayerGroupMember.group_id == gid))
    for pid in dict.fromkeys(ids):
        if db.get(Player, pid) is None:
            raise HTTPException(422, f"Unknown player {pid}")
        db.add(PlayerGroupMember(player_id=pid, group_id=gid))


@router.get("/groups")
def list_groups(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    return [ser_group(g, _members(db, g.id)) for g in db.scalars(select(PlayerGroup).order_by(PlayerGroup.name))
            if actor.can_site(g.site_id)]


@router.post("/groups", status_code=201)
def create_group(body: GroupIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    g = PlayerGroup(name=body.name, site_id=body.site_id, description=body.description)
    db.add(g)
    db.flush()
    _set_members(db, g.id, body.player_ids)
    audit(db, actor, "group.create", "group", g.id, body.model_dump())
    db.commit()
    content_changed(db)
    return ser_group(g, _members(db, g.id))


@router.put("/groups/{group_id}")
def update_group(group_id: int, body: GroupIn, actor: Actor = Depends(require("players.manage")),
                 db: Session = Depends(get_db)):
    g = get_or_404(db, PlayerGroup, group_id, "Group")
    g.name, g.site_id, g.description = body.name, body.site_id, body.description
    _set_members(db, g.id, body.player_ids)
    audit(db, actor, "group.update", "group", g.id, body.model_dump())
    db.commit()
    content_changed(db)
    return ser_group(g, _members(db, g.id))


@router.delete("/groups/{group_id}")
def delete_group(group_id: int, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    g = get_or_404(db, PlayerGroup, group_id, "Group")
    audit(db, actor, "group.delete", "group", g.id, {"name": g.name})
    db.delete(g)
    db.commit()
    content_changed(db)
    return {"ok": True}


# -------------------------------------------------------------- sync groups
class SyncGroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    player_ids: list[str] = []


def _sync_out(db: Session, sg: SyncGroup) -> dict:
    ids = list(db.scalars(select(Player.id).where(Player.sync_group_id == sg.id)))
    return {"id": sg.id, "name": sg.name, "epoch_ms": sg.epoch_ms, "player_ids": ids}


@router.get("/sync-groups")
def list_sync(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    return [_sync_out(db, sg) for sg in db.scalars(select(SyncGroup).order_by(SyncGroup.name))]


@router.post("/sync-groups", status_code=201)
def create_sync(body: SyncGroupIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    # Epoch anchored to a whole minute so playlist cycles line up predictably across players.
    sg = SyncGroup(name=body.name, epoch_ms=(int(time.time()) // 60) * 60_000)
    db.add(sg)
    db.flush()
    _assign_sync(db, sg.id, body.player_ids)
    audit(db, actor, "syncgroup.create", "sync_group", sg.id, body.model_dump())
    db.commit()
    content_changed(db)
    return _sync_out(db, sg)


def _assign_sync(db: Session, sgid: int, ids: list[str]) -> None:
    for p in db.scalars(select(Player).where(Player.sync_group_id == sgid)):
        p.sync_group_id = None
    for pid in ids:
        p = get_or_404(db, Player, pid, "Player")
        p.sync_group_id = sgid


@router.put("/sync-groups/{sgid}")
def update_sync(sgid: int, body: SyncGroupIn, actor: Actor = Depends(require("players.manage")),
                db: Session = Depends(get_db)):
    sg = get_or_404(db, SyncGroup, sgid, "Sync group")
    sg.name = body.name
    _assign_sync(db, sg.id, body.player_ids)
    audit(db, actor, "syncgroup.update", "sync_group", sg.id, body.model_dump())
    db.commit()
    content_changed(db)
    return _sync_out(db, sg)


@router.delete("/sync-groups/{sgid}")
def delete_sync(sgid: int, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    sg = get_or_404(db, SyncGroup, sgid, "Sync group")
    _assign_sync(db, sg.id, [])
    db.delete(sg)
    audit(db, actor, "syncgroup.delete", "sync_group", sgid)
    db.commit()
    content_changed(db)
    return {"ok": True}
