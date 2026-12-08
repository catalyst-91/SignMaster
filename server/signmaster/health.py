"""Player health: turns heartbeat metrics into issues and alerts.

Each heartbeat carries storage figures and an optional ``health`` block measured by the player:
frames per second, long main-thread tasks, memory use, video stalls, playback errors and how long
the screen has been showing nothing while it should be playing. Issues found here are stored on the
player (``status.health``) for the dashboard and raise one alert per issue kind; the alert resolves
itself when a later heartbeat no longer shows the problem.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .events import hub
from .models import Alert, Player
from .store import get_setting

KINDS = ("storage_low", "storage_full", "performance_poor", "memory_high", "playback_stalled",
         "not_playing", "playback_errors", "download_failing")


def _gb(n: float) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e8 else f"{n / 1e6:.0f} MB"


def evaluate(status: dict[str, Any], thresholds: dict[str, Any]) -> list[dict[str, Any]]:
    """Return a list of {kind, severity, message} for the reported status."""
    t = {"storage_low_pct": 10, "storage_low_bytes": 1_000_000_000, "fps_low": 20, "stall_seconds": 30,
         "not_playing_seconds": 120, "memory_high_pct": 90, **(thresholds or {})}
    issues: list[dict[str, Any]] = []
    total, free = status.get("storage_total"), status.get("storage_free")
    if isinstance(total, (int, float)) and isinstance(free, (int, float)) and total > 0:
        pct = free / total * 100
        if free < 200_000_000 or pct < 2:
            issues.append({"kind": "storage_full", "severity": "error",
                           "message": f"Storage is almost full ({_gb(free)} free of {_gb(total)}). New content cannot be downloaded."})
        elif pct < t["storage_low_pct"] or free < t["storage_low_bytes"]:
            issues.append({"kind": "storage_low", "severity": "warning",
                           "message": f"Storage is getting full ({_gb(free)} free, {pct:.0f}%). Remove unused content or add storage."})
    h = status.get("health") or {}
    fps = h.get("fps")
    if isinstance(fps, (int, float)) and 0 < fps < t["fps_low"]:
        issues.append({"kind": "performance_poor", "severity": "warning",
                       "message": f"The player is struggling: {fps:.0f} frames per second"
                                  + (f", {h['long_tasks']} slow tasks in the last minute" if h.get("long_tasks") else "")
                                  + ". Content may be too heavy for this device."})
    used, limit = h.get("memory_used"), h.get("memory_limit")
    if isinstance(used, (int, float)) and isinstance(limit, (int, float)) and limit > 0 and used / limit * 100 >= t["memory_high_pct"]:
        issues.append({"kind": "memory_high", "severity": "warning",
                       "message": f"Memory use is high ({used / limit * 100:.0f}%). The player may restart or skip content."})
    stall = h.get("stall_seconds")
    if isinstance(stall, (int, float)) and stall >= t["stall_seconds"]:
        issues.append({"kind": "playback_stalled", "severity": "error",
                       "message": f"Video has been frozen for {stall:.0f} seconds"
                                  + (f" on '{h['stalled_item']}'" if h.get("stalled_item") else "") + "."})
    idle = h.get("not_playing_seconds")
    if isinstance(idle, (int, float)) and idle >= t["not_playing_seconds"]:
        issues.append({"kind": "not_playing", "severity": "error",
                       "message": f"Nothing has played for {idle / 60:.0f} minutes although content is scheduled"
                                  + (f": {h['not_playing_reason']}" if h.get("not_playing_reason") else "") + "."})
    errs = h.get("playback_errors")
    if isinstance(errs, (int, float)) and errs >= 3:
        issues.append({"kind": "playback_errors", "severity": "warning",
                       "message": f"{int(errs)} items failed to play in the last interval"
                                  + (f" (last: {h['last_error']})" if h.get("last_error") else "") + "."})
    dl = status.get("download") or {}
    if isinstance(dl.get("failures"), (int, float)) and dl["failures"] >= 3:
        issues.append({"kind": "download_failing", "severity": "warning",
                       "message": f"Content downloads keep failing ({int(dl['failures'])} attempts)"
                                  + (f": {dl['last_error']}" if dl.get("last_error") else "") + "."})
    return issues


def apply(db: Session, player: Player, status: dict[str, Any]) -> list[dict[str, Any]]:
    issues = evaluate(status, get_setting(db, "health") or {})
    now = datetime.now(timezone.utc)
    found = {i["kind"]: i for i in issues}
    open_alerts = {a.kind: a for a in db.scalars(select(Alert).where(
        Alert.player_id == player.id, Alert.kind.in_(KINDS), Alert.resolved.is_(False)))}
    for kind, issue in found.items():
        if kind in open_alerts:
            open_alerts[kind].message = f"{player.name}: {issue['message']}"
            continue
        db.add(Alert(severity=issue["severity"], kind=kind, player_id=player.id, message=f"{player.name}: {issue['message']}"))
        hub.emit("alert.raised", {"player_id": player.id, "kind": kind, "message": issue["message"]})
    for kind, a in open_alerts.items():
        if kind not in found:
            a.resolved, a.resolved_at = True, now
    return issues


def summary(issues: list[dict[str, Any]]) -> str:
    if not issues:
        return "healthy"
    return "error" if any(i["severity"] == "error" for i in issues) else "warning"
