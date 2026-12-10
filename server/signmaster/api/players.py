"""Player management (administrators/editors). Each player is configured independently."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import Actor, require
from ..events import hub
from ..manifest import build_manifest, content_changed, player_group_ids, player_timezone, publish_player
from ..models import Deployment, DeviceCommand, Player, PlayerGroupMember, PlayerLog, Schedule
from ..conditions import states as condition_states
from ..schedule_engine import Rule, resolve, to_local
from .common import get_or_404, iso, ser_player, with_current_name

router = APIRouter(prefix="/players", tags=["players"])

ORIENTATIONS = {"landscape", "portrait", "landscape_flipped", "portrait_flipped"}
COMMANDS = {"reboot", "reload", "screenshot", "identify", "clear_cache", "collect_diagnostics", "update_app",
            "sync_now", "set_volume"}


class PlayerPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    site_id: int | None = None
    orientation: str | None = None
    resolution_override: str | None = Field(default=None, pattern=r"^(\d{3,5}x\d{3,5})?$")
    timezone: str | None = None
    default_playlist_id: int | None = None
    sync_group_id: int | None = None
    volume: int | None = Field(default=None, ge=0, le=100)
    maintenance: dict[str, Any] | None = None
    is_test_player: bool | None = None
    notes: str | None = None
    tags: list[str] | None = None
    wall: dict[str, Any] | None = None
    options: dict[str, Any] | None = None
    group_ids: list[int] | None = None


def _visible(actor: Actor, p: Player) -> None:
    if not actor.can_site(p.site_id):
        raise HTTPException(404, "Player not found")


def _apply_patch(db: Session, p: Player, patch: dict[str, Any]) -> None:
    if "orientation" in patch and patch["orientation"] not in ORIENTATIONS:
        raise HTTPException(422, f"orientation must be one of {sorted(ORIENTATIONS)}")
    if patch.get("timezone"):
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(patch["timezone"])
        except Exception:
            raise HTTPException(422, "Unknown timezone")
    gids = patch.pop("group_ids", None)
    if patch.get("options") is not None and "local" in (p.options or {}):
        # the on-screen lock, PIN and pushes are changed only through PUT /players/{id}/local
        patch["options"] = {**patch["options"], "local": p.options["local"]}
    for k, v in patch.items():
        if k == "resolution_override" and v == "":
            v = None
        setattr(p, k, v)
    if gids is not None:
        db.execute(delete(PlayerGroupMember).where(PlayerGroupMember.player_id == p.id))
        for g in dict.fromkeys(gids):
            db.add(PlayerGroupMember(player_id=p.id, group_id=g))


@router.get("")
def list_players(site_id: int | None = None, group_id: int | None = None, q: str | None = None,
                 actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    stmt = select(Player).order_by(Player.name)
    if site_id is not None:
        stmt = stmt.where(Player.site_id == site_id)
    if group_id is not None:
        stmt = stmt.join(PlayerGroupMember, PlayerGroupMember.player_id == Player.id).where(PlayerGroupMember.group_id == group_id)
    out = []
    memberships: dict[str, list[int]] = {}
    for m in db.scalars(select(PlayerGroupMember)):
        memberships.setdefault(m.player_id, []).append(m.group_id)
    for p in db.scalars(stmt):
        if not actor.can_site(p.site_id):
            continue
        if q and q.lower() not in (p.name + " " + (p.model or "") + " " + " ".join(p.tags or [])).lower():
            continue
        out.append(with_current_name(db, ser_player(p, memberships.get(p.id, []))))
    return out


@router.get("/{player_id}")
def get_player(player_id: str, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    _visible(actor, p)
    return with_current_name(db, ser_player(p, player_group_ids(db, p.id)))


@router.patch("/{player_id}")
def update_player(player_id: str, body: PlayerPatch, actor: Actor = Depends(require("players.manage")),
                  db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    _visible(actor, p)
    patch = body.model_dump(exclude_unset=True)
    from .extras import track as _track
    _track(db, "player", p.id, actor)
    _apply_patch(db, p, dict(patch))
    audit(db, actor, "player.update", "player", p.id, patch)
    db.flush()
    _track(db, "player", p.id, actor)
    db.commit()
    content_changed(db)  # only players whose manifest actually changed receive a deployment
    return ser_player(p, player_group_ids(db, p.id))


class BulkIn(BaseModel):
    player_ids: list[str] = Field(min_length=1)
    changes: PlayerPatch = PlayerPatch()
    add_group_ids: list[int] = []
    remove_group_ids: list[int] = []


@router.post("/bulk")
def bulk_update(body: BulkIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    patch = body.changes.model_dump(exclude_unset=True)
    patch.pop("name", None)  # names stay unique per player
    for pid in body.player_ids:
        p = get_or_404(db, Player, pid, "Player")
        _visible(actor, p)
        _apply_patch(db, p, dict(patch))
        for g in body.add_group_ids:
            if not db.get(PlayerGroupMember, (pid, g)):
                db.add(PlayerGroupMember(player_id=pid, group_id=g))
        if body.remove_group_ids:
            db.execute(delete(PlayerGroupMember).where(PlayerGroupMember.player_id == pid,
                                                       PlayerGroupMember.group_id.in_(body.remove_group_ids)))
    audit(db, actor, "player.bulk_update", "player", None, {"player_ids": body.player_ids, "changes": patch,
                                                             "add_groups": body.add_group_ids, "remove_groups": body.remove_group_ids})
    db.commit()
    content_changed(db)
    return {"updated": len(body.player_ids)}


class DuplicateIn(BaseModel):
    target_ids: list[str] = Field(min_length=1)
    include_groups: bool = True
    include_schedules: bool = True


COPY_FIELDS = ("orientation", "resolution_override", "timezone", "default_playlist_id", "volume", "maintenance",
               "site_id", "tags")


@router.post("/{player_id}/duplicate-config")
def duplicate_config(player_id: str, body: DuplicateIn, actor: Actor = Depends(require("players.manage")),
                     db: Session = Depends(get_db)):
    """Copy one player's configuration (and optionally group membership and direct schedules) to others."""
    from ..models import ScheduleTarget

    src = get_or_404(db, Player, player_id, "Player")
    src_groups = player_group_ids(db, src.id)
    src_scheds = list(db.scalars(select(ScheduleTarget.schedule_id).where(ScheduleTarget.player_id == src.id)))
    for tid in body.target_ids:
        if tid == src.id:
            continue
        t = get_or_404(db, Player, tid, "Player")
        for f in COPY_FIELDS:
            setattr(t, f, getattr(src, f))
        if body.include_groups:
            db.execute(delete(PlayerGroupMember).where(PlayerGroupMember.player_id == t.id))
            for g in src_groups:
                db.add(PlayerGroupMember(player_id=t.id, group_id=g))
        if body.include_schedules:
            existing = set(db.scalars(select(ScheduleTarget.schedule_id).where(ScheduleTarget.player_id == t.id)))
            for sid in src_scheds:
                if sid not in existing:
                    db.add(ScheduleTarget(schedule_id=sid, player_id=t.id))
    audit(db, actor, "player.duplicate_config", "player", src.id, body.model_dump())
    db.commit()
    content_changed(db)
    return {"ok": True}


@router.post("/{player_id}/revoke")
def revoke(player_id: str, actor: Actor = Depends(require("players.pair")), db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    p.credential_hash = None
    p.revoked_at = datetime.now(timezone.utc)
    hub.notify_player(p.id, {"type": "revoked"})
    audit(db, actor, "player.revoked", "player", p.id, {"name": p.name})
    hub.emit("player.revoked", {"player_id": p.id, "name": p.name})
    db.commit()
    return ser_player(p, player_group_ids(db, p.id))


@router.delete("/{player_id}")
def delete_player(player_id: str, actor: Actor = Depends(require("players.pair")), db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    hub.notify_player(p.id, {"type": "revoked"})
    audit(db, actor, "player.delete", "player", p.id, {"name": p.name})
    db.delete(p)
    db.commit()
    return {"ok": True}


# ----------------------------------------------------------- display control
class DisplayIn(BaseModel):
    player_ids: list[str] = []
    group_ids: list[int] = []
    all_players: bool = False
    state: Literal["ACTIVE", "BLACKOUT", "DISPLAY_OFF", "SCHEDULE"]
    duration_minutes: int | None = Field(default=None, ge=1, le=60 * 24 * 30)


@router.post("/display")
def set_display_state(body: DisplayIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    """Manual display override. ``SCHEDULE`` clears the override and returns to scheduled behaviour."""
    ids = set(body.player_ids)
    if body.group_ids:
        ids |= set(db.scalars(select(PlayerGroupMember.player_id).where(PlayerGroupMember.group_id.in_(body.group_ids))))
    if body.all_players:
        ids |= set(db.scalars(select(Player.id).where(Player.revoked_at.is_(None))))
    if not ids:
        raise HTTPException(422, "No players selected")
    until = datetime.now(timezone.utc) + timedelta(minutes=body.duration_minutes) if body.duration_minutes else None
    for pid in ids:
        p = get_or_404(db, Player, pid, "Player")
        _visible(actor, p)
        p.manual_display_state = None if body.state == "SCHEDULE" else body.state
        p.manual_display_until = None if body.state == "SCHEDULE" else until
        publish_player(db, p, created_by=actor.user.id if actor.user else None, note=f"display {body.state}")
    audit(db, actor, "display.set", "player", None, {"players": sorted(ids), "state": body.state,
                                                     "until": iso(until)})
    db.commit()
    return {"updated": len(ids), "state": body.state, "until": iso(until)}


# ------------------------------------------------------------- show this now
class ShowNowIn(BaseModel):
    player_ids: list[str] = []
    group_ids: list[int] = []
    all_players: bool = False
    content_type: Literal["playlist", "layout", "media"]
    content_id: int
    minutes: int = Field(ge=1, le=24 * 60)


class StopShowIn(BaseModel):
    player_ids: list[str] = []
    all_players: bool = False


def _target_ids(db: Session, player_ids: list[str], group_ids: list[int], all_players: bool) -> set[str]:
    ids = set(player_ids)
    if group_ids:
        ids |= set(db.scalars(select(PlayerGroupMember.player_id).where(PlayerGroupMember.group_id.in_(group_ids))))
    if all_players:
        ids |= set(db.scalars(select(Player.id).where(Player.revoked_at.is_(None))))
    return ids


def _takeover_at(manifest: dict[str, Any], instant: datetime) -> dict[str, Any] | None:
    t = manifest["player"].get("takeover")
    return t if t and t["until_ms"] > instant.timestamp() * 1000 else None


def takeover_active(p: Player, now: datetime | None = None) -> dict[str, Any] | None:
    t = p.takeover or None
    if not t or not t.get("until"):
        return None
    until = datetime.fromisoformat(t["until"])
    return t if until > (now or datetime.now(timezone.utc)) else None


@router.post("/show-now")
def show_now(body: ShowNowIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    """Show content on chosen players for a set time, then go back to the schedule by itself."""
    from ..models import Layout, MediaAsset, Playlist
    from ..store import get_setting
    model = {"playlist": Playlist, "layout": Layout, "media": MediaAsset}[body.content_type]
    obj = db.get(model, body.content_id)
    if obj is None or getattr(obj, "deleted_at", None) is not None:
        raise HTTPException(404, f"That {body.content_type} doesn't exist")
    if get_setting(db, "require_approval") and getattr(obj, "approval_status", "approved") != "approved":
        raise HTTPException(409, f"{obj.name} is waiting for approval, so it can't be shown yet")
    if body.content_type == "media" and getattr(obj, "status", "ready") != "ready":
        raise HTTPException(409, f"{obj.name} is still being processed")
    ids = _target_ids(db, body.player_ids, body.group_ids, body.all_players)
    if not ids:
        raise HTTPException(422, "Choose at least one screen")
    now = datetime.now(timezone.utc)
    until = now + timedelta(minutes=body.minutes)
    t = {"type": body.content_type, "id": obj.id, "name": obj.name, "until": until.isoformat(),
         "started": now.isoformat(), "by": actor.name}
    for pid in sorted(ids):
        p = get_or_404(db, Player, pid, "Player")
        _visible(actor, p)
        p.takeover = dict(t)
        publish_player(db, p, created_by=actor.user.id if actor.user else None, note=f"show now: {obj.name}")
    audit(db, actor, "player.show_now", body.content_type, obj.id,
          {"players": sorted(ids), "minutes": body.minutes, "name": obj.name})
    db.commit()
    hub.emit("show_now", {"players": len(ids), "name": obj.name})
    return {"updated": len(ids), "until": iso(until), "name": obj.name}


@router.post("/show-now/stop")
def stop_show_now(body: StopShowIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    ids = _target_ids(db, body.player_ids, [], body.all_players)
    stopped = 0
    for pid in sorted(ids):
        p = db.get(Player, pid)
        if p is None or not p.takeover:
            continue
        _visible(actor, p)
        p.takeover = None
        stopped += 1
        publish_player(db, p, created_by=actor.user.id if actor.user else None, note="show now stopped")
    if stopped:
        audit(db, actor, "player.show_now_stop", "player", None, {"players": sorted(ids)})
    db.commit()
    if stopped:
        hub.emit("show_now", {"players": stopped, "stopped": True})
    return {"stopped": stopped}


@router.get("/show-now/active")  # two segments, so it does not match /{player_id}
def list_show_now(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    """What is being shown now, grouped by content and end time."""
    groups: dict[tuple, dict[str, Any]] = {}
    for p in db.scalars(select(Player).where(Player.takeover.is_not(None)).order_by(Player.name)):
        t = takeover_active(p)
        if not t or not actor.can_site(p.site_id):
            continue
        g = groups.setdefault((t["type"], t["id"], t["until"]), {**t, "players": []})
        g["players"].append({"id": p.id, "name": p.name})
    return sorted(groups.values(), key=lambda g: g["until"])


# ------------------------------------------------------------------ commands
class CommandIn(BaseModel):
    command: str
    payload: dict[str, Any] = {}


@router.post("/{player_id}/commands", status_code=201)
def send_command(player_id: str, body: CommandIn, actor: Actor = Depends(require("display.control")),
                 db: Session = Depends(get_db)):
    if body.command not in COMMANDS:
        raise HTTPException(422, f"command must be one of {sorted(COMMANDS)}")
    if body.command in ("reboot", "update_app", "clear_cache") and not actor.can("players.manage"):
        raise HTTPException(403, "Only administrators can send this command")
    p = get_or_404(db, Player, player_id, "Player")
    cmd = DeviceCommand(player_id=p.id, command=body.command, payload=body.payload)
    db.add(cmd)
    db.flush()
    if hub.is_connected(p.id):
        cmd.status = "sent"
        hub.notify_player(p.id, {"type": "command", "id": cmd.id, "command": cmd.command, "payload": cmd.payload})
    audit(db, actor, "player.command", "player", p.id, {"command": body.command})
    db.commit()
    return {"id": cmd.id, "status": cmd.status, "delivery": "websocket" if cmd.status == "sent" else "next heartbeat"}


@router.get("/{player_id}/commands")
def list_commands(player_id: str, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    rows = db.scalars(select(DeviceCommand).where(DeviceCommand.player_id == player_id)
                      .order_by(DeviceCommand.id.desc()).limit(50))
    return [{"id": c.id, "command": c.command, "status": c.status, "payload": c.payload, "result": c.result,
             "created_at": iso(c.created_at), "acked_at": iso(c.acked_at)} for c in rows]


@router.get("/{player_id}/logs")
def player_logs(player_id: str, limit: int = 200, actor: Actor = Depends(require("players.read")),
                db: Session = Depends(get_db)):
    rows = db.scalars(select(PlayerLog).where(PlayerLog.player_id == player_id)
                      .order_by(PlayerLog.id.desc()).limit(min(limit, 1000)))
    return [{"id": r.id, "level": r.level, "message": r.message, "context": r.context, "at": iso(r.created_at)}
            for r in rows]


@router.get("/{player_id}/deployments")
def player_deployments(player_id: str, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    rows = db.scalars(select(Deployment).where(Deployment.player_id == player_id).order_by(Deployment.id.desc()).limit(50))
    return [{"id": d.id, "version": d.version, "status": d.status, "note": d.note, "rollout_id": d.rollout_id,
             "created_at": iso(d.created_at), "activated_at": iso(d.activated_at),
             "warnings": d.manifest.get("warnings", []), "total_bytes": d.manifest.get("total_bytes")} for d in rows]


@router.get("/{player_id}/screenshot")
def screenshot(player_id: str, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    if not p.screenshot_path:
        raise HTTPException(404, "No screenshot available")
    path = get_settings().data_dir / "screenshots" / Path(p.screenshot_path).name
    if not path.exists():
        raise HTTPException(404, "Screenshot file missing")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/{player_id}/manifest-preview")
def manifest_preview(player_id: str, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    return build_manifest(db, p)


@router.get("/{player_id}/now")
def now_playing(player_id: str, at: datetime | None = None, actor: Actor = Depends(require("players.read")),
                db: Session = Depends(get_db)):
    """Server-side resolution of what the player *should* be showing (scheduled, not confirmed)."""
    p = get_or_404(db, Player, player_id, "Player")
    m = build_manifest(db, p)
    instant = at or datetime.now(timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    tz = player_timezone(db, p)
    local = to_local(instant, tz)
    from datetime import date as _d
    manual = m["player"]["manual_display"]
    res = resolve([Rule.from_dict(r) for r in m["schedules"]], local, {_d.fromisoformat(h) for h in m["holidays"]},
                  manual_state=manual["state"] if manual else None,
                  manual_until=to_local(datetime.fromtimestamp(manual["until_ms"] / 1000, timezone.utc), tz)
                  if manual and manual.get("until_ms") else None,
                  fallback_playlist_id=p.default_playlist_id, conditions=condition_states(db),
                  takeover=_takeover_at(m, instant))
    out = res.as_dict()
    out["local_time"] = local.isoformat()
    out["timezone"] = tz
    if res.schedule_id:
        s = db.get(Schedule, res.schedule_id)
        out["schedule_name"] = s.name if s else None
    out["evidence"] = "scheduled"
    out["reported"] = (p.status or {}).get("current")
    return out
