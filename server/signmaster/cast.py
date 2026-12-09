"""Screen sharing: a guest on the same network shows their laptop screen on a player.

Staff turn it on for a screen and get a six-digit code. The guest opens /cast, enters the code and
shares their screen from the browser. The picture travels straight from the guest's browser to the
player over the local network (WebRTC); the server only passes the short setup messages between
them, held in memory. One guest at a time per screen.
"""
from __future__ import annotations

import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any

from .events import hub

SESSION_IDLE_S = 30      # a guest that stops checking in is disconnected
MAX_QUEUE = 200


def _now() -> datetime:
    return datetime.now(timezone.utc)


def active(cfg: dict[str, Any] | None) -> bool:
    if not cfg or not cfg.get("enabled"):
        return False
    until = cfg.get("until")
    return not until or datetime.fromisoformat(until) > _now()


def manifest_entry(player) -> dict[str, Any] | None:
    cfg = player.cast or None
    if not active(cfg):
        return None
    until = cfg.get("until")
    return {"enabled": True, "show_code": bool(cfg.get("show_code")),
            "code": cfg.get("code") if cfg.get("show_code") else None,
            "until_ms": int(datetime.fromisoformat(until).timestamp() * 1000) if until else None,
            "airplay": bool(cfg.get("airplay", True))}


def new_code(taken: set[str]) -> str:
    while True:
        c = f"{secrets.randbelow(1_000_000):06d}"
        if c not in taken:
            return c


class Session:
    def __init__(self, player_id: str, player_name: str, guest: str):
        self.id = secrets.token_urlsafe(12)
        self.token = secrets.token_urlsafe(24)
        self.player_id = player_id
        self.player_name = player_name
        self.guest = guest
        self.to_guest: list[dict[str, Any]] = []
        self.seq = 0
        self.started = time.monotonic()
        self.seen = time.monotonic()


class Relay:
    def __init__(self) -> None:
        self.sessions: dict[str, Session] = {}
        self.lock = threading.Lock()

    def for_player(self, player_id: str) -> Session | None:
        self.expire()
        return next((s for s in self.sessions.values() if s.player_id == player_id), None)

    def start(self, player_id: str, player_name: str, guest: str) -> Session:
        with self.lock:
            s = Session(player_id, player_name, guest)
            self.sessions[s.id] = s
            return s

    def get(self, sid: str, token: str | None = None) -> Session | None:
        s = self.sessions.get(sid)
        if s is None or (token is not None and not secrets.compare_digest(s.token, token)):
            return None
        return s

    def to_player(self, s: Session, msg: dict[str, Any]) -> None:
        s.seen = time.monotonic()
        hub.notify_player(s.player_id, {"type": "cast_signal", "session": s.id, "msg": msg})

    def to_guest_push(self, s: Session, msg: dict[str, Any]) -> None:
        with self.lock:
            s.seq += 1
            s.to_guest.append({"seq": s.seq, **msg})
            del s.to_guest[:-MAX_QUEUE]

    def poll(self, s: Session, since: int) -> list[dict[str, Any]]:
        s.seen = time.monotonic()
        return [m for m in s.to_guest if m["seq"] > since]

    def end(self, sid: str, reason: str = "ended") -> Session | None:
        with self.lock:
            s = self.sessions.pop(sid, None)
        if s:
            hub.notify_player(s.player_id, {"type": "cast_end", "session": s.id, "reason": reason})
            hub.emit("cast_end", {"player_id": s.player_id, "reason": reason})
        return s

    def end_player(self, player_id: str, reason: str) -> None:
        for s in [x for x in self.sessions.values() if x.player_id == player_id]:
            self.end(s.id, reason)

    def expire(self) -> None:
        now = time.monotonic()
        for s in [x for x in self.sessions.values() if now - x.seen > SESSION_IDLE_S]:
            self.end(s.id, "guest gone")


relay = Relay()
