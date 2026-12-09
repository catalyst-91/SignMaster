"""Recently deleted: media, layouts and playlists are kept for 30 days before they're removed.

While an item is in Recently deleted it doesn't appear in lists and players don't get it, but
nothing that refers to it is changed, so restoring it puts everything back as it was. Schedules and
playlist entries that use it are only removed when it's removed for good.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Layout, MediaAsset, Playlist

log = logging.getLogger("signmaster.trash")

KEEP_DAYS = 30
MODELS: dict[str, Any] = {"media": MediaAsset, "layout": Layout, "playlist": Playlist}


def alive(model):
    """SQL condition for items that aren't in Recently deleted."""
    return model.deleted_at.is_(None)


def is_alive(obj) -> bool:
    return obj is not None and getattr(obj, "deleted_at", None) is None


def soft_delete(obj, who: str) -> None:
    obj.deleted_at = datetime.now(timezone.utc)
    obj.deleted_by = who


def restore(obj) -> None:
    obj.deleted_at = None
    obj.deleted_by = None


def purge(db: Session, obj) -> list:
    """Remove an item for good. Returns media files to delete once the change is committed."""
    paths = []
    if isinstance(obj, MediaAsset):
        root = get_settings().media_path
        paths = [root / v.path for v in obj.variants]
        if obj.thumbnail_path:
            paths.append(root / obj.thumbnail_path)
        # Files are shared between assets with the same content.
        others = db.scalar(select(MediaAsset.id).where(MediaAsset.sha256 == obj.sha256, MediaAsset.id != obj.id).limit(1))
        if not others:
            paths.append(root / obj.path)
    db.delete(obj)
    return paths


def unlink(paths: list) -> None:
    for p in paths:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            log.warning("couldn't remove %s", p)


def listing(db: Session) -> list[dict[str, Any]]:
    out = []
    for kind, model in MODELS.items():
        for o in db.scalars(select(model).where(model.deleted_at.is_not(None))):
            thumb = None
            if kind == "media" and o.thumbnail_path:
                thumb = f"/api/v1/media/{o.id}/thumbnail?v={o.version}"
            elif kind == "layout":
                thumb = o.thumbnail
            out.append({"kind": kind, "id": o.id, "name": o.name, "thumbnail": thumb,
                        "deleted_at": o.deleted_at.isoformat(), "deleted_by": o.deleted_by,
                        "removed_at": (o.deleted_at + timedelta(days=KEEP_DAYS)).isoformat()})
    out.sort(key=lambda r: r["deleted_at"], reverse=True)
    return out


def purge_expired(db: Session, now: datetime | None = None) -> int:
    """Remove items that have been in Recently deleted for longer than KEEP_DAYS."""
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=KEEP_DAYS)
    paths, n = [], 0
    # playlists and layouts first, so media they referred to is no longer shared
    for model in (Playlist, Layout, MediaAsset):
        for o in db.scalars(select(model).where(model.deleted_at.is_not(None), model.deleted_at < cutoff)).all():
            paths += purge(db, o)
            n += 1
    if n:
        db.commit()
        unlink(paths)
        log.info("removed %d items from Recently deleted", n)
    return n
