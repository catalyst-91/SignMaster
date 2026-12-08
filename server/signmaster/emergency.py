"""Emergency broadcasts: which messages apply to a player right now."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import EmergencyBroadcast, Player, PlayerGroupMember


def is_active(b: EmergencyBroadcast, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    return b.cleared_at is None and b.starts_at <= now and (b.ends_at is None or b.ends_at > now)


def targets(db: Session, b: EmergencyBroadcast, player: Player) -> bool:
    ids = [str(i) for i in (b.target_ids or [])]
    if b.scope == "all":
        return True
    if b.scope == "players":
        return player.id in ids
    if b.scope == "sites":
        return player.site_id is not None and str(player.site_id) in ids
    if b.scope == "groups":
        gids = {str(g) for g in db.scalars(select(PlayerGroupMember.group_id).where(PlayerGroupMember.player_id == player.id))}
        return bool(gids & set(ids))
    return False


def ser(b: EmergencyBroadcast) -> dict[str, Any]:
    return {"id": b.id, "title": b.title, "message": b.message, "level": b.level, "scope": b.scope,
            "target_ids": b.target_ids or [], "style": b.style or {},
            "starts_at": b.starts_at.isoformat() if b.starts_at else None,
            "ends_at": b.ends_at.isoformat() if b.ends_at else None,
            "ends_ms": int(b.ends_at.timestamp() * 1000) if b.ends_at else None,
            "cleared_at": b.cleared_at.isoformat() if b.cleared_at else None,
            "created_at": b.created_at.isoformat() if b.created_at else None, "active": is_active(b)}


def active_broadcasts_for(db: Session, player: Player) -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(EmergencyBroadcast).where(EmergencyBroadcast.cleared_at.is_(None))
                      .order_by(EmergencyBroadcast.id.desc()))
    return [ser(b) for b in rows if is_active(b, now) and targets(db, b, player)]


def affected_players(db: Session, b: EmergencyBroadcast) -> list[Player]:
    return [p for p in db.scalars(select(Player).where(Player.revoked_at.is_(None))) if targets(db, b, p)]
