"""Quick search (Ctrl+K): find screens, content, schedules and sites by name."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import trash
from ..db import get_db
from ..deps import Actor, current_actor
from ..models import Layout, MediaAsset, Player, PlayerGroup, Playlist, Schedule, Site

router = APIRouter(tags=["search"])
PER_KIND = 6


@router.get("/search")
def search(q: str = Query("", max_length=100), actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    q = q.strip()
    if not q:
        return {"results": []}
    like = f"%{q.replace('%', '').replace('_', '')}%"
    out: list[dict[str, Any]] = []

    def add(kind: str, perm: str, stmt, row) -> None:
        if not actor.can(perm):
            return
        n = 0
        for o in db.scalars(stmt.limit(PER_KIND * 4)):
            if hasattr(o, "site_id") and not actor.can_site(o.site_id):
                continue
            out.append({"kind": kind, **row(o)})
            n += 1
            if n == PER_KIND:
                break

    add("player", "players.read", select(Player).where(or_(Player.name.ilike(like), Player.id.ilike(like))).order_by(Player.name),
        lambda p: {"id": p.id, "name": p.name, "detail": p.platform or "", "to": f"/players?open={p.id}"})
    add("layout", "content.read",
        select(Layout).where(Layout.name.ilike(like), trash.alive(Layout), Layout.is_template.is_(False)).order_by(Layout.updated_at.desc()),
        lambda o: {"id": o.id, "name": o.name, "detail": f"{o.width} × {o.height}", "to": f"/studio/{o.id}"})
    add("playlist", "content.read", select(Playlist).where(Playlist.name.ilike(like), trash.alive(Playlist)).order_by(Playlist.name),
        lambda o: {"id": o.id, "name": o.name, "detail": f"{len(o.items)} items", "to": f"/playlists?open={o.id}"})
    add("media", "media.read",
        select(MediaAsset).where(or_(MediaAsset.name.ilike(like), MediaAsset.original_name.ilike(like)), trash.alive(MediaAsset))
        .order_by(MediaAsset.created_at.desc()),
        lambda o: {"id": o.id, "name": o.name, "detail": o.kind, "to": f"/media?open={o.id}",
                   "thumbnail": f"/api/v1/media/{o.id}/thumbnail?v={o.version}" if o.thumbnail_path else None})
    add("schedule", "schedules.read", select(Schedule).where(Schedule.name.ilike(like)).order_by(Schedule.name),
        lambda o: {"id": o.id, "name": o.name, "detail": "On" if o.enabled else "Off", "to": f"/schedule?open={o.id}"})
    add("site", "players.read", select(Site).where(Site.name.ilike(like)).order_by(Site.name),
        lambda o: {"id": o.id, "name": o.name, "detail": "", "to": "/sites"})
    add("group", "players.read", select(PlayerGroup).where(PlayerGroup.name.ilike(like)).order_by(PlayerGroup.name),
        lambda o: {"id": o.id, "name": o.name, "detail": "Group", "to": "/sites"})
    return {"results": out}
