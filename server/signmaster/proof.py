"""Proof of play you can check: each day's playback records are sealed into a block whose hash covers
every record and the previous day's block. Changing, adding or removing any sealed record breaks the
chain, and verify() says which day.

A record's fingerprint is SHA-256 over a fixed text form of player, content, start time and length,
so the check doesn't depend on database column order or JSON key order.
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import PlaybackEvent, ProofBlock

GENESIS = "0" * 64


def record_hash(e: PlaybackEvent) -> str:
    started = e.started_at if e.started_at.tzinfo else e.started_at.replace(tzinfo=timezone.utc)
    text = "|".join([e.player_id, e.content_type, str(e.media_id or ""), str(e.layout_id or ""), str(e.playlist_id or ""),
                     str(e.schedule_id or ""), started.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                     str(int(e.duration_ms or 0)), "1" if e.completed else "0"])
    return hashlib.sha256(text.encode()).hexdigest()


def merkle_root(hashes: list[str]) -> str:
    if not hashes:
        return hashlib.sha256(b"empty").hexdigest()
    level = list(hashes)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [hashlib.sha256((level[i] + level[i + 1]).encode()).hexdigest() for i in range(0, len(level), 2)]
    return level[0]


def block_hash(day: date, count: int, root: str, prev: str) -> str:
    return hashlib.sha256(f"{day.isoformat()}|{count}|{root}|{prev}".encode()).hexdigest()


def _events(db: Session, day: date) -> list[PlaybackEvent]:
    a = datetime.combine(day, time(), tzinfo=timezone.utc)
    return list(db.scalars(select(PlaybackEvent).where(PlaybackEvent.started_at >= a, PlaybackEvent.started_at < a + timedelta(days=1))
                           .order_by(PlaybackEvent.started_at, PlaybackEvent.id)))


def seal(db: Session, day: date) -> ProofBlock:
    """Seal one UTC day (idempotent: an existing block is returned unchanged)."""
    existing = db.scalar(select(ProofBlock).where(ProofBlock.day == day))
    if existing:
        return existing
    prev = db.scalar(select(ProofBlock).where(ProofBlock.day < day).order_by(ProofBlock.day.desc()).limit(1))
    hashes = [record_hash(e) for e in _events(db, day)]
    root = merkle_root(hashes)
    prev_hash = prev.block_hash if prev else GENESIS
    b = ProofBlock(day=day, count=len(hashes), root=root, prev_hash=prev_hash, block_hash=block_hash(day, len(hashes), root, prev_hash))
    db.add(b)
    db.flush()
    return b


def seal_through(db: Session, until: date) -> int:
    """Seal every unsealed day up to and including `until` that has playback records."""
    last = db.scalar(select(ProofBlock.day).order_by(ProofBlock.day.desc()).limit(1))
    first_ev = db.scalar(select(PlaybackEvent.started_at).order_by(PlaybackEvent.started_at).limit(1))
    if not first_ev:
        return 0
    d = (last + timedelta(days=1)) if last else first_ev.date()
    n = 0
    while d <= until:
        seal(db, d)
        n += 1
        d += timedelta(days=1)
    return n


def verify(db: Session) -> dict[str, Any]:
    """Recompute every block from the records in the database."""
    blocks = list(db.scalars(select(ProofBlock).order_by(ProofBlock.day)))
    prev = GENESIS
    for b in blocks:
        hashes = [record_hash(e) for e in _events(db, b.day)]
        root = merkle_root(hashes)
        if b.prev_hash != prev:
            return {"ok": False, "day": b.day.isoformat(), "problem": "the chain was re-linked: a block was removed or replaced"}
        if len(hashes) != b.count or root != b.root:
            return {"ok": False, "day": b.day.isoformat(),
                    "problem": f"playback records for this day changed after sealing ({b.count} sealed, {len(hashes)} now)"}
        if block_hash(b.day, b.count, b.root, b.prev_hash) != b.block_hash:
            return {"ok": False, "day": b.day.isoformat(), "problem": "the block itself was edited"}
        prev = b.block_hash
    return {"ok": True, "days": len(blocks), "head": prev, "records": sum(b.count for b in blocks)}


def receipt(db: Session, event: PlaybackEvent) -> dict[str, Any] | None:
    """Proof that one play is in a sealed day: the Merkle path from its hash to the day's root."""
    day = event.started_at.date()
    b = db.scalar(select(ProofBlock).where(ProofBlock.day == day))
    if not b:
        return None
    hashes = [record_hash(e) for e in _events(db, day)]
    me = record_hash(event)
    if me not in hashes:
        return None
    idx = hashes.index(me)
    path: list[dict[str, str]] = []
    level = list(hashes)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        sib = idx ^ 1
        path.append({"side": "left" if sib < idx else "right", "hash": level[sib]})
        level = [hashlib.sha256((level[i] + level[i + 1]).encode()).hexdigest() for i in range(0, len(level), 2)]
        idx //= 2
    return {"day": day.isoformat(), "record": me, "path": path, "root": b.root, "block": b.block_hash}


def check_receipt(r: dict[str, Any]) -> bool:
    h = r["record"]
    for step in r["path"]:
        h = hashlib.sha256(((step["hash"] + h) if step["side"] == "left" else (h + step["hash"])).encode()).hexdigest()
    return h == r["root"]
