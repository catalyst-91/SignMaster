"""Screen walls: one layout across several players, such as three portrait screens above a
fast-food counter. A wall owns its players' tile settings, orientation, a sync group (so they
change content together) and a player group (to schedule content to the whole wall)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..events import hub
from ..manifest import content_changed
from ..models import DeviceCommand, Layout, Player, PlayerGroup, PlayerGroupMember, ScreenWall, SyncGroup
from .common import get_or_404, iso

router = APIRouter(prefix="/walls", tags=["walls"])
ORIENTATIONS = ("landscape", "portrait", "landscape_flipped", "portrait_flipped")


class Tile(BaseModel):
    row: int = Field(ge=0, le=15)
    col: int = Field(ge=0, le=15)
    player_id: str | None = None


class WallIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    site_id: int | None = None
    rows: int = Field(default=1, ge=1, le=16)
    cols: int = Field(default=3, ge=1, le=16)
    orientation: str = "portrait"
    screen_w: int = Field(default=1080, ge=320, le=8192)
    screen_h: int = Field(default=1920, ge=320, le=8192)
    bezel_h_px: int = Field(default=0, ge=0, le=500)
    bezel_v_px: int = Field(default=0, ge=0, le=500)
    tiles: list[Tile] = []


def canvas(w: ScreenWall) -> tuple[int, int]:
    """Layout size that fills the wall exactly: every screen plus the gaps hidden by the frames."""
    return (w.cols * w.screen_w + (w.cols - 1) * w.bezel_h_px, w.rows * w.screen_h + (w.rows - 1) * w.bezel_v_px)


def ser(db: Session, w: ScreenWall) -> dict[str, Any]:
    cw, ch = canvas(w)
    names = {p.id: p for p in db.scalars(select(Player).where(Player.id.in_([t.get("player_id") for t in w.tiles or []
                                                                          if t.get("player_id")])))}
    from .common import player_online
    tiles = []
    for t in w.tiles or []:
        p = names.get(t.get("player_id"))
        tiles.append({**t, "player_name": p.name if p else None, "online": player_online(p) if p else False})
    return {"id": w.id, "name": w.name, "site_id": w.site_id, "rows": w.rows, "cols": w.cols, "orientation": w.orientation,
            "screen_w": w.screen_w, "screen_h": w.screen_h, "bezel_h_px": w.bezel_h_px, "bezel_v_px": w.bezel_v_px,
            "tiles": tiles, "group_id": w.group_id, "sync_group_id": w.sync_group_id, "canvas_w": cw, "canvas_h": ch,
            "created_at": iso(w.created_at)}


def _check(db: Session, body: WallIn, wall_id: int | None) -> list[dict[str, Any]]:
    if body.orientation not in ORIENTATIONS:
        raise HTTPException(422, f"orientation must be one of {', '.join(ORIENTATIONS)}")
    seen_pos, seen_player, tiles = set(), set(), []
    for t in body.tiles:
        if t.row >= body.rows or t.col >= body.cols:
            raise HTTPException(422, f"Screen at row {t.row + 1}, column {t.col + 1} is outside the wall")
        if (t.row, t.col) in seen_pos:
            raise HTTPException(422, "Two screens are in the same position")
        seen_pos.add((t.row, t.col))
        if t.player_id:
            if t.player_id in seen_player:
                raise HTTPException(422, "A player can only be one screen of the wall")
            seen_player.add(t.player_id)
            p = db.get(Player, t.player_id)
            if p is None or p.revoked_at is not None:
                raise HTTPException(422, "Unknown player")
            other = (p.wall or {}).get("wall_id")
            if other and other != wall_id and db.get(ScreenWall, other):
                raise HTTPException(409, f"{p.name} is already part of another wall")
        tiles.append(t.model_dump())
    return tiles


def _apply(db: Session, w: ScreenWall, previous: set[str]) -> None:
    if w.sync_group_id is None or db.get(SyncGroup, w.sync_group_id) is None:
        sg = SyncGroup(name=f"{w.name} (wall)")
        db.add(sg)
        db.flush()
        w.sync_group_id = sg.id
    if w.group_id is None or db.get(PlayerGroup, w.group_id) is None:
        g = PlayerGroup(name=w.name, site_id=w.site_id, description="Screens of a screen wall")
        db.add(g)
        db.flush()
        w.group_id = g.id
    else:
        g = db.get(PlayerGroup, w.group_id)
        g.name, g.site_id = w.name, w.site_id
    members = {t["player_id"]: t for t in w.tiles if t.get("player_id")}
    for pid, t in members.items():
        p = db.get(Player, pid)
        p.wall = {"enabled": True, "mode": "multi_player", "rows": w.rows, "cols": w.cols, "row": t["row"], "col": t["col"],
                  "bezel_h_px": w.bezel_h_px, "bezel_v_px": w.bezel_v_px, "wall_id": w.id}
        p.orientation = w.orientation
        p.sync_group_id = w.sync_group_id
    for pid in previous - set(members):
        p = db.get(Player, pid)
        if p and (p.wall or {}).get("wall_id") == w.id:
            p.wall = {}
            if p.sync_group_id == w.sync_group_id:
                p.sync_group_id = None
    db.execute(delete(PlayerGroupMember).where(PlayerGroupMember.group_id == w.group_id))
    for pid in members:
        db.add(PlayerGroupMember(group_id=w.group_id, player_id=pid))


def _members(w: ScreenWall) -> set[str]:
    return {t["player_id"] for t in w.tiles or [] if t.get("player_id")}


@router.get("")
def list_walls(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    return [ser(db, w) for w in db.scalars(select(ScreenWall).order_by(ScreenWall.name)) if actor.can_site(w.site_id)]


@router.post("", status_code=201)
def create_wall(body: WallIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    w = ScreenWall(**body.model_dump(exclude={"tiles"}), tiles=[])
    db.add(w)
    db.flush()
    w.tiles = _check(db, body, w.id)
    _apply(db, w, set())
    audit(db, actor, "wall.create", "screen_wall", w.id, {"name": w.name, "screens": len(_members(w))})
    db.commit()
    content_changed(db)
    return ser(db, w)


@router.put("/{wid}")
def update_wall(wid: int, body: WallIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    w = get_or_404(db, ScreenWall, wid, "Wall")
    previous = _members(w)
    tiles = _check(db, body, w.id)
    for k, v in body.model_dump(exclude={"tiles"}).items():
        setattr(w, k, v)
    w.tiles = tiles
    _apply(db, w, previous)
    audit(db, actor, "wall.update", "screen_wall", w.id, {"name": w.name, "screens": len(_members(w))})
    db.commit()
    content_changed(db)
    return ser(db, w)


@router.delete("/{wid}")
def delete_wall(wid: int, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    w = get_or_404(db, ScreenWall, wid, "Wall")
    w.tiles = []
    _apply(db, w, _members(get_or_404(db, ScreenWall, wid, "Wall")) | {p.id for p in db.scalars(
        select(Player)) if (p.wall or {}).get("wall_id") == wid})
    for model, oid in ((SyncGroup, w.sync_group_id), (PlayerGroup, w.group_id)):
        obj = db.get(model, oid) if oid else None
        if obj:
            db.delete(obj)
    audit(db, actor, "wall.delete", "screen_wall", w.id, {"name": w.name})
    db.delete(w)
    db.commit()
    content_changed(db)
    return {"ok": True}


@router.post("/{wid}/identify")
def identify(wid: int, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    """Show each screen's position (for example "Screen 2 of 3") so installers can check the order."""
    w = get_or_404(db, ScreenWall, wid, "Wall")
    total = w.rows * w.cols
    n = 0
    for t in w.tiles or []:
        if not t.get("player_id"):
            continue
        label = f"{w.name}: screen {t['row'] * w.cols + t['col'] + 1} of {total}"
        if w.rows > 1:
            label += f" (row {t['row'] + 1}, column {t['col'] + 1})"
        cmd = DeviceCommand(player_id=t["player_id"], command="identify", payload={"text": label})
        db.add(cmd)
        db.flush()
        if hub.is_connected(t["player_id"]):
            cmd.status = "sent"
            hub.notify_player(t["player_id"], {"type": "command", "id": cmd.id, "command": "identify", "payload": cmd.payload})
        n += 1
    audit(db, actor, "wall.identify", "screen_wall", w.id)
    db.commit()
    return {"sent": n}


class WallLayoutIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)


@router.post("/{wid}/layout", status_code=201)
def new_layout(wid: int, body: WallLayoutIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    """A blank layout the exact size of the wall, with screen guides shown in the Studio."""
    from .content import _initial_approval, ser_layout
    w = get_or_404(db, ScreenWall, wid, "Wall")
    cw, ch = canvas(w)
    lay = Layout(name=body.name or f"{w.name} layout", width=cw, height=ch, approval_status=_initial_approval(db, actor),
                 document={"background": {"type": "solid", "color": "#1b1838"}, "elements": [],
                           "wall_guides": {"rows": w.rows, "cols": w.cols, "screen_w": w.screen_w, "screen_h": w.screen_h,
                                           "bezel_h_px": w.bezel_h_px, "bezel_v_px": w.bezel_v_px}})
    db.add(lay)
    db.flush()
    audit(db, actor, "layout.create", "layout", lay.id, {"name": lay.name, "wall": w.id})
    db.commit()
    return ser_layout(lay)
