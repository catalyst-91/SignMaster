"""One request with everything the phone app's home screen needs.

The phone app only reads from here; its buttons use the same endpoints as the dashboard
(broadcasts, player commands, condition switches, approvals), with the same permissions.
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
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
                "reboot": actor.can("players.manage"), "switches": actor.can("schedules.write"),
                "approve": actor.can("content.approve")},
        "players": {"total": total, "online": online, "attention": players[:50]},
        "broadcasts": broadcasts,
        "presets": PRESETS if actor.can("display.control") else [],
        "sites": [{"id": k, "name": v} for k, v in sites.items()],
        "switches": switches,
        "showing": sorted(showing.values(), key=lambda g: g["until"]),
        "screens": screens if actor.can("display.control") else [],
        "pending": pending,
    }
