"""Monitoring, proof-of-playback reports, audit log, alerts and multiview wall."""
from __future__ import annotations

import csv
import io
import shutil
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..deps import Actor, require
from ..models import Alert, AuditLog, Layout, MediaAsset, PlaybackEvent, Player, PlayerGroupMember, Playlist
from .common import content_name, get_or_404, iso, player_online, ser_player

router = APIRouter(tags=["operations"])


@router.get("/monitoring/overview")
def overview(actor: Actor = Depends(require("monitoring.read")), db: Session = Depends(get_db)):
    players = [p for p in db.scalars(select(Player).where(Player.revoked_at.is_(None))) if actor.can_site(p.site_id)]
    online = [p for p in players if player_online(p)]
    s = get_settings()
    disk = shutil.disk_usage(s.media_path)
    media_bytes = db.scalar(select(func.coalesce(func.sum(MediaAsset.size), 0))) or 0
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    plays = db.scalar(select(func.count(PlaybackEvent.id)).where(PlaybackEvent.started_at >= since)) or 0
    states = {"ACTIVE": 0, "BLACKOUT": 0, "DISPLAY_OFF": 0}
    for p in online:
        st = (p.status or {}).get("display_state")
        if st in states:
            states[st] += 1
    return {
        "players_total": len(players), "players_online": len(online), "players_offline": len(players) - len(online),
        "display_states": states, "media_count": db.scalar(select(func.count(MediaAsset.id))) or 0,
        "media_bytes": media_bytes, "disk_total": disk.total, "disk_free": disk.free, "plays_24h": plays,
        "open_alerts": db.scalar(select(func.count(Alert.id)).where(Alert.resolved.is_(False))) or 0,
        "out_of_date": sum(1 for p in players if (p.status or {}).get("manifest_version") and
                           p.active_manifest_version != (p.status or {}).get("manifest_version")),
    }


@router.get("/monitoring/wall")
def multiview(group_id: int | None = None, actor: Actor = Depends(require("monitoring.read")), db: Session = Depends(get_db)):
    """Data for the multiview wall: each player's reported current item, state, and latest screenshot."""
    stmt = select(Player).where(Player.revoked_at.is_(None)).order_by(Player.name)
    if group_id:
        stmt = stmt.join(PlayerGroupMember, PlayerGroupMember.player_id == Player.id).where(PlayerGroupMember.group_id == group_id)
    out = []
    for p in db.scalars(stmt):
        if not actor.can_site(p.site_id):
            continue
        d = ser_player(p)
        st = p.status or {}
        cur = dict(st.get("current") or {})
        if not cur.get("name"):
            cur["name"] = content_name(db, cur)
        thumb = None
        if cur.get("media_id"):
            m = db.get(MediaAsset, cur["media_id"])
            if m and m.thumbnail_path:
                thumb = f"/api/v1/media/{m.id}/thumbnail?v={m.version}"
        d.update({"current": cur, "current_thumbnail": thumb,
                  "screenshot_url": f"/api/v1/players/{p.id}/screenshot?t={int(p.screenshot_at.timestamp())}" if p.screenshot_at else None})
        out.append(d)
    return out


@router.get("/alerts")
def alerts(include_resolved: bool = False, actor: Actor = Depends(require("monitoring.read")), db: Session = Depends(get_db)):
    stmt = select(Alert).order_by(Alert.id.desc()).limit(500)
    if not include_resolved:
        stmt = stmt.where(Alert.resolved.is_(False))
    return [{"id": a.id, "severity": a.severity, "kind": a.kind, "player_id": a.player_id, "message": a.message,
             "resolved": a.resolved, "created_at": iso(a.created_at), "resolved_at": iso(a.resolved_at)}
            for a in db.scalars(stmt)]


@router.post("/alerts/{aid}/resolve")
def resolve_alert(aid: int, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    a = get_or_404(db, Alert, aid, "Alert")
    a.resolved, a.resolved_at = True, datetime.now(timezone.utc)
    db.commit()
    return {"ok": True}


def _pop_query(db: Session, start: datetime, end: datetime, player_id: str | None, media_id: int | None):
    stmt = select(PlaybackEvent, Player.name).join(Player, Player.id == PlaybackEvent.player_id) \
        .where(PlaybackEvent.started_at >= start, PlaybackEvent.started_at < end).order_by(PlaybackEvent.started_at)
    if player_id:
        stmt = stmt.where(PlaybackEvent.player_id == player_id)
    if media_id:
        stmt = stmt.where(PlaybackEvent.media_id == media_id)
    return db.execute(stmt).all()


@router.get("/reports/playback")
def playback_report(start: datetime, end: datetime, player_id: str | None = None, media_id: int | None = None,
                    actor: Actor = Depends(require("reports.read")), db: Session = Depends(get_db)):
    """Aggregated proof-of-playback. All rows are player-confirmed events (evidence='confirmed');
    scheduled-but-unconfirmed playback is never included."""
    rows = _pop_query(db, start, end, player_id, media_id)
    by_content: dict[str, dict] = {}
    by_player: dict[str, dict] = {}
    for e, pname in rows:
        key = f"{e.content_type}:{e.media_id or e.layout_id}"
        c = by_content.setdefault(key, {"content_type": e.content_type, "media_id": e.media_id, "layout_id": e.layout_id,
                                        "name": e.content_name, "plays": 0, "completed": 0, "total_ms": 0, "players": set()})
        c["plays"] += 1
        c["completed"] += int(e.completed)
        c["total_ms"] += e.duration_ms
        c["players"].add(e.player_id)
        pp = by_player.setdefault(e.player_id, {"player_id": e.player_id, "name": pname, "plays": 0, "total_ms": 0})
        pp["plays"] += 1
        pp["total_ms"] += e.duration_ms
    for c in by_content.values():
        c["players"] = len(c["players"])
    return {"start": start.isoformat(), "end": end.isoformat(), "evidence": "confirmed", "total_plays": len(rows),
            "by_content": sorted(by_content.values(), key=lambda x: -x["plays"]),
            "by_player": sorted(by_player.values(), key=lambda x: -x["plays"])}


@router.get("/reports/playback.csv")
def playback_csv(start: datetime, end: datetime, player_id: str | None = None, media_id: int | None = None,
                 actor: Actor = Depends(require("reports.read")), db: Session = Depends(get_db)):
    rows = _pop_query(db, start, end, player_id, media_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["started_at_utc", "player_id", "player_name", "content_type", "media_id", "layout_id", "playlist_id",
                "schedule_id", "content_name", "duration_ms", "completed", "evidence"])
    for e, pname in rows:
        w.writerow([e.started_at.isoformat(), e.player_id, pname, e.content_type, e.media_id, e.layout_id,
                    e.playlist_id, e.schedule_id, e.content_name, e.duration_ms, e.completed, e.evidence])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=proof-of-play.csv"})


@router.get("/audit")
def audit_log(limit: int = 200, action: str | None = None, actor: Actor = Depends(require("users.manage")),
              db: Session = Depends(get_db)):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 2000))
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    return [{"id": a.id, "at": iso(a.at), "actor_type": a.actor_type, "actor_name": a.actor_name, "action": a.action,
             "target_type": a.target_type, "target_id": a.target_id, "detail": a.detail, "ip": a.ip}
            for a in db.scalars(stmt)]
