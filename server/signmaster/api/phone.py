"""One request with everything the phone app's home screen needs.

The phone app only reads from here; its buttons use the same endpoints as the dashboard
(broadcasts, player commands, condition switches, approvals), with the same permissions.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import Actor, require
from ..emergency import ser as ser_broadcast
from ..models import Alert, Condition, EmergencyBroadcast, Layout, MediaAsset, Player, Playlist, Site
from .common import iso, player_online
from .emergency import PRESETS

router = APIRouter(prefix="/phone", tags=["phone"])


@router.get("/summary")
def summary(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    sites = {s.id: s.name for s in db.scalars(select(Site).order_by(Site.name)) if actor.can_site(s.id)}
    alerts: dict[str, list[str]] = {}
    for a in db.scalars(select(Alert).where(Alert.resolved.is_(False), Alert.player_id.is_not(None))):
        alerts.setdefault(a.player_id, []).append(a.message.split(": ", 1)[-1])

    players, online, total, screens = [], 0, 0, []
    showing: dict[tuple, dict] = {}
    for p in db.scalars(select(Player).where(Player.revoked_at.is_(None), Player.credential_hash.is_not(None))
                        .order_by(Player.name)):
        if not actor.can_site(p.site_id):
            continue
        total += 1
        screens.append({"id": p.id, "name": p.name, "site_id": p.site_id})
        t = p.takeover or None
        if t and t.get("until", "") > now.isoformat():
            g = showing.setdefault((t["type"], t["id"], t["until"]), {**t, "players": []})
            g["players"].append({"id": p.id, "name": p.name})
        up = player_online(p)
        online += up
        if not up or p.id in alerts:
            players.append({"id": p.id, "name": p.name, "site": sites.get(p.site_id), "online": up,
                            "last_seen": iso(p.last_heartbeat_at), "problems": alerts.get(p.id, [])[:3],
                            "has_screenshot": bool(p.screenshot_path), "screenshot_at": iso(p.screenshot_at)})
    players.sort(key=lambda r: (r["online"], r["name"].lower()))

    broadcasts = [ser_broadcast(b) for b in db.scalars(select(EmergencyBroadcast).where(EmergencyBroadcast.cleared_at.is_(None))
                                                       .order_by(EmergencyBroadcast.id.desc()))]
    broadcasts = [b for b in broadcasts if b["active"]]

    switches = []
    if actor.can("schedules.read"):
        switches = [{"id": c.id, "name": c.name, "state": c.state, "on_until": iso(c.on_until)}
                    for c in db.scalars(select(Condition).where(Condition.kind == "switch").order_by(Condition.name))]

    pending = []
    if actor.can("content.approve"):
        for kind, model in (("media", MediaAsset), ("layout", Layout), ("playlist", Playlist)):
            for o in db.scalars(select(model).where(model.approval_status == "pending", model.deleted_at.is_(None)).order_by(model.id.desc()).limit(30)):
                thumb = None
                if kind == "media" and o.thumbnail_path:
                    thumb = f"/api/v1/media/{o.id}/thumbnail?v={o.version}"
                elif kind == "layout" and o.thumbnail:
                    thumb = o.thumbnail
                pending.append({"kind": kind, "id": o.id, "name": o.name, "thumbnail": thumb,
                                "since": iso(getattr(o, "updated_at", None) or o.created_at)})

    return {
        "now": iso(now),
        "can": {"broadcast": actor.can("display.control"), "commands": actor.can("display.control"),
                "upload": actor.can("media.write"), "schedule": actor.can("schedules.write"),
                "reboot": actor.can("players.manage"), "switches": actor.can("schedules.write"),
                "approve": actor.can("content.approve")},
        "players": {"total": total, "online": online, "attention": players[:50]},
        "broadcasts": broadcasts,
        "presets": PRESETS if actor.can("display.control") else [],
        "sites": [{"id": k, "name": v} for k, v in sites.items()],
        "switches": switches,
        "showing": sorted(showing.values(), key=lambda g: g["until"]),
        "screens": screens if actor.can("display.control") or actor.can("schedules.write") else [],
        "pending": pending,
    }


class PublishIn(BaseModel):
    """Put files just uploaded from a phone on screens: now for a while, or on the schedule."""
    media_ids: list[int] = Field(min_length=1, max_length=200)
    name: str = Field(default="", max_length=200)
    seconds: int = Field(default=10, ge=1, le=3600)  # each picture, page or slide; videos play to the end
    action: Literal["show_now", "schedule"]
    player_ids: list[str] = []
    all_players: bool = False
    minutes: int = Field(default=30, ge=1, le=24 * 60)  # show_now
    start_date: date | None = None  # schedule; today when left out
    end_date: date | None = None
    start_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days_of_week: str = "0123456"
    priority: int = Field(default=20, ge=0, le=1000)


def _publish_content(db: Session, actor: Actor, body: PublishIn) -> tuple[str, int, str]:
    """One file plays as itself; several, or a PDF or presentation, become a playlist. Returns (type, id, name)."""
    from .. import trash
    from ..models import PlaylistItem
    from ..store import get_setting
    from .common import get_or_404

    files: list[MediaAsset] = []
    for mid in body.media_ids:
        m = get_or_404(db, MediaAsset, mid, "Media")
        if not trash.is_alive(m):
            raise HTTPException(404, f"{m.name} has been deleted")
        if m.status == "error":
            raise HTTPException(422, f"{m.name} couldn't be processed: {m.error or 'unknown error'}")
        if m.status != "ready":
            raise HTTPException(409, f"{m.name} is still being processed. Try again in a moment.")
        if m.kind in ("pdf", "presentation"):
            pages = [db.get(MediaAsset, i) for i in (m.meta or {}).get("page_ids") or []]
            files += [p for p in pages if p is not None and trash.is_alive(p)]
        elif m.kind in ("image", "video", "html"):
            files.append(m)
        else:
            raise HTTPException(422, f"{m.name} can't be shown on a screen")
    if not files:
        raise HTTPException(422, "There's nothing in these files to show")
    if body.action == "show_now" and get_setting(db, "require_approval"):
        waiting = [f.name for f in files if f.approval_status != "approved"]
        if waiting:
            raise HTTPException(409, f"{waiting[0]} is waiting for approval, so it can't be shown yet. "
                                     "Put it on the schedule instead and it plays once it's approved.")
    name = body.name.strip() or (files[0].name if len(body.media_ids) == 1 else f"From my phone, {datetime.now():%d %b %H:%M}")
    if len(files) == 1:
        return "media", files[0].id, name
    pending = any(f.approval_status != "approved" for f in files)
    pl = Playlist(name=name, approval_status="pending" if pending else "approved")
    db.add(pl)
    db.flush()
    for i, f in enumerate(files):
        db.add(PlaylistItem(playlist_id=pl.id, position=i, item_type="media", media_id=f.id,
                            duration_ms=None if f.kind == "video" else body.seconds * 1000, transition="fade", fit="contain"))
    db.flush()
    return "playlist", pl.id, name


@router.post("/publish")
def publish(body: PublishIn, actor: Actor = Depends(require("media.write")), db: Session = Depends(get_db)):
    from .players import ShowNowIn, show_now
    from .schedules import ScheduleIn, create_schedule

    if body.action == "show_now" and not actor.can("display.control"):
        raise HTTPException(403, "You can upload, but not change what screens are showing")
    if body.action == "schedule" and not actor.can("schedules.write"):
        raise HTTPException(403, "You can upload, but not change the schedule")
    if not body.player_ids and not body.all_players:
        raise HTTPException(422, "Choose at least one screen")
    kind, cid, name = _publish_content(db, actor, body)
    if body.action == "show_now":
        r = show_now(ShowNowIn(player_ids=body.player_ids, all_players=body.all_players, content_type=kind,
                               content_id=cid, minutes=body.minutes), actor, db)
        return {"action": "show_now", "content_type": kind, "content_id": cid, "name": name, **r}
    player_ids = body.player_ids
    if body.all_players:
        player_ids = [p.id for p in db.scalars(select(Player).where(Player.revoked_at.is_(None))) if actor.can_site(p.site_id)]
    sched = create_schedule(ScheduleIn(
        name=name, content_type=kind, **{f"{kind}_id": cid}, start_date=body.start_date or date.today(),
        end_date=body.end_date, start_time=body.start_time, end_time=body.end_time, days_of_week=body.days_of_week,
        priority=body.priority, player_ids=player_ids), actor, db)
    return {"action": "schedule", "content_type": kind, "content_id": cid, "name": name, "schedule_id": sched["id"],
            "conflicts": sched.get("conflicts") or []}
