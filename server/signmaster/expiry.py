"""Content that is about to stop showing, has just stopped, or is waiting for approval.

Used by the dashboard's "Coming down soon" panel, the daily summary (one or two lines) and the
Monday digest notification (``notify.weekly_digest``)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Layout, MediaAsset, Playlist, PlaylistItem, Schedule
from .notify import Message


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _uses(db: Session) -> tuple[dict[int, list[str]], dict[int, list[str]]]:
    """Where each media item and layout is used: playlist and schedule names."""
    media: dict[int, list[str]] = {}
    layouts: dict[int, list[str]] = {}
    names = {p.id: p.name for p in db.scalars(select(Playlist).where(Playlist.deleted_at.is_(None)))}
    for it in db.scalars(select(PlaylistItem)):
        if it.playlist_id not in names:
            continue
        target = media if it.item_type == "media" else layouts
        ref = it.media_id if it.item_type == "media" else it.layout_id
        if ref is not None:
            target.setdefault(ref, []).append(f"playlist {names.get(it.playlist_id, it.playlist_id)}")
    for s in db.scalars(select(Schedule).where(Schedule.enabled.is_(True))):
        if s.media_id:
            media.setdefault(s.media_id, []).append(f"schedule {s.name}")
        if s.layout_id:
            layouts.setdefault(s.layout_id, []).append(f"schedule {s.name}")
    return media, layouts


def report(db: Session, now: datetime | None = None, ahead_days: int = 7, back_days: int = 7) -> dict[str, list[dict[str, Any]]]:
    now = now or datetime.now(timezone.utc)
    soon, gone = now + timedelta(days=ahead_days), now - timedelta(days=back_days)
    mu, lu = _uses(db)
    upcoming: list[dict[str, Any]] = []
    expired: list[dict[str, Any]] = []
    for kind, model, uses in (("media", MediaAsset, mu), ("layout", Layout, lu)):
        q = select(model).where(model.expires_at.is_not(None), model.deleted_at.is_(None))
        if kind == "layout":
            q = q.where(Layout.is_template.is_(False))
        for obj in db.scalars(q):
            at = _aware(obj.expires_at)
            row = {"kind": kind, "id": obj.id, "name": obj.name, "at": at.isoformat(), "used_in": uses.get(obj.id, [])[:5]}
            if now < at <= soon:
                upcoming.append(row)
            elif gone <= at <= now:
                expired.append(row)
    today = now.date()
    for s in db.scalars(select(Schedule).where(Schedule.enabled.is_(True), Schedule.end_date.is_not(None))):
        if today <= s.end_date <= (now + timedelta(days=ahead_days)).date():
            upcoming.append({"kind": "schedule", "id": s.id, "name": s.name, "at": s.end_date.isoformat(), "used_in": []})
    pending = []
    for kind, model in (("media", MediaAsset), ("layout", Layout), ("playlist", Playlist)):
        for obj in db.scalars(select(model).where(model.approval_status == "pending", model.deleted_at.is_(None))):
            pending.append({"kind": kind, "id": obj.id, "name": obj.name,
                            "since": (obj.updated_at or obj.created_at).isoformat() if hasattr(obj, "updated_at") else None})
    upcoming.sort(key=lambda r: r["at"])
    expired.sort(key=lambda r: r["at"], reverse=True)
    return {"upcoming": upcoming, "expired": expired, "pending": pending}


def _names(rows: list[dict[str, Any]], n: int = 6) -> str:
    out = ", ".join(r["name"] for r in rows[:n])
    return out + (f" and {len(rows) - n} more" if len(rows) > n else "")


def summary_lines(db: Session, now: datetime) -> list[str]:
    """Extra lines for the daily summary: what stops in the next day, and what's waiting."""
    r = report(db, now, ahead_days=1, back_days=0)
    lines = []
    if r["upcoming"]:
        lines.append(f"Stopping in the next day: {_names(r['upcoming'])}.")
    if r["pending"]:
        n = len(r["pending"])
        lines.append(f"{n} item{'s' if n != 1 else ''} waiting for approval.")
    return lines


def digest(db: Session, now: datetime, link: str | None) -> Message | None:
    """The Monday digest. None when there's nothing to say, so nobody gets an empty email."""
    r = report(db, now)
    if not (r["upcoming"] or r["expired"] or r["pending"]):
        return None
    lines: list[str] = []
    if r["upcoming"]:
        lines.append(f"Stopping in the next 7 days ({len(r['upcoming'])}):")
        for row in r["upcoming"][:15]:
            when = row["at"][:10]
            lines.append(f"  {row['name']} ({row['kind']}), {when}")
    if r["expired"]:
        still = [x for x in r["expired"] if x["used_in"]]
        lines.append(f"Stopped in the last 7 days ({len(r['expired'])}):")
        for row in r["expired"][:15]:
            extra = f", still in {', '.join(row['used_in'][:2])}" if row["used_in"] else ""
            lines.append(f"  {row['name']} ({row['kind']}){extra}")
        if still:
            lines.append("Expired items still in playlists or schedules are skipped. Remove them or set a new date.")
    if r["pending"]:
        lines.append(f"Waiting for approval ({len(r['pending'])}): {_names(r['pending'], 10)}.")
    level = "warning" if r["pending"] or r["upcoming"] else "info"
    return Message("This week: content ending and waiting for approval", lines, level, link)
