"""Player Protocol v1 - endpoints used by paired players (device credential auth)."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import PROTOCOL_VERSION
from ..config import get_settings
from ..store import get_setting
from ..datasources import payload as ds_payload, refresh as ds_refresh
from ..db import SessionLocal, get_db
from ..deps import client_ip, current_device
from .. import fleet, health
from ..emergency import active_broadcasts_for
from ..events import hub
from ..manifest import latest_deployment, player_decodes_webp, publish_player
from ..models import (
    Alert, DataSource, Deployment, DeviceCommand, MediaAsset, MediaVariant, PlaybackEvent, Player, PlayerLog,
)
from ..security import token_hash

log = logging.getLogger("signmaster.device")
from .. import peers
from ..conditions import states as condition_states

router = APIRouter(prefix="/device", tags=["device"])


_bundle_version: dict[str, Any] = {}


def player_bundle_version() -> str | None:
    """The version of the HTML5 player this server serves (browser players reload when it changes)."""
    p = get_settings().player_path / "version.json"
    try:
        mtime = p.stat().st_mtime
    except OSError:
        return None
    if _bundle_version.get("mtime") != mtime:
        try:
            _bundle_version.update(mtime=mtime, version=json.loads(p.read_text()).get("version"))
        except Exception:
            return None
    return _bundle_version.get("version")


@router.get("/update-files/{version}/{name}")
def update_file(version: str, name: str):
    """Player update files, cached from the release so players need no internet access. These are
    the public release downloads; players check the SHA-256 they received with update_app."""
    from .. import updates
    st = updates.load_state()
    if version != st.get("latest") or name not in (st.get("assets") or {}) or name == updates.SUMS_NAME:
        raise HTTPException(404, "No such update file")
    try:
        path, sha = updates.download(name, st)
    except Exception as e:
        raise HTTPException(503, f"Update file unavailable: {e}")
    return FileResponse(path, filename=name, media_type="application/octet-stream", headers={"X-Checksum-SHA256": sha})


@router.get("/time")
def server_time():
    """Lightweight clock reference for NTP-style offset estimation (sync playback)."""
    return {"server_time_ms": int(time.time() * 1000)}


@router.get("/manifest")
def get_manifest(request: Request, player: Player = Depends(current_device), db: Session = Depends(get_db),
                 if_none_match: str | None = Header(default=None)):
    dep = latest_deployment(db, player.id)
    if dep is None:
        dep = publish_player(db, player, note="first fetch")
        db.commit()
        dep = latest_deployment(db, player.id)
    etag = f'"{dep.version}"'
    if if_none_match and if_none_match.strip() == etag:
        return Response(status_code=304, headers={"ETag": etag})
    return JSONResponse(dep.manifest, headers={"ETag": etag, "Cache-Control": "no-store"})


class HeartbeatIn(BaseModel):
    manifest_version: str | None = None
    deployment_status: str | None = None  # active|downloading|failed
    failed_version: str | None = None
    failure_reason: str | None = Field(default=None, max_length=1000)
    display_state: str | None = None  # commanded/rendered state on the player
    display_power: str | None = None  # on|standby|unknown - only from hardware that can confirm it
    current: dict[str, Any] | None = None
    resolution: str | None = None
    screen: dict[str, Any] | None = None
    storage_total: int | None = None
    storage_free: int | None = None
    cache_bytes: int | None = None
    uptime_s: int | None = None
    app_version: str | None = None
    os_version: str | None = None
    network: dict[str, Any] | None = None
    download: dict[str, Any] | None = None
    clock_offset_ms: int | None = None
    capabilities: dict[str, Any] | None = None
    errors: list[str] = []
    # fps, long_tasks, memory_used/limit, stall_seconds, stalled_item, not_playing_seconds,
    # not_playing_reason, playback_errors, last_error (see health.py)
    health: dict[str, Any] | None = None
    audio: dict[str, Any] | None = None  # requested/applied output and method
    peer: dict[str, Any] | None = None  # LAN addresses and port this player shares its cache on
    local_display: dict[str, Any] | None = None  # on-screen settings (orientation, sizing, safe area, ...)
    server_url: str | None = Field(default=None, max_length=500)  # the address it is using now (failover)
    autostart: dict[str, Any] | None = None  # {"requested": bool, "applied": bool|None, "method": str}


@router.post("/heartbeat")
def heartbeat(body: HeartbeatIn, request: Request, player: Player = Depends(current_device), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    was_online = (player.status or {}).get("online", False)
    st = dict(player.status or {})
    prev_local = st.get("local_display")
    st.update({k: v for k, v in body.model_dump(exclude={"capabilities", "app_version", "os_version", "peer",
                                                          "local_display"}).items()
               if v is not None})
    if body.local_display is not None:
        st["local_display"] = fleet.clean_local(body.local_display)
    st["peer"] = peers.clean_report(body.peer)
    st["online"] = True
    issues = health.apply(db, player, st)
    st["health_issues"] = issues
    st["health_state"] = health.summary(issues)
    player.status = st
    if body.local_display is not None and st["local_display"] != prev_local and get_setting(db, "auto_publish"):
        # keep the backup in the manifest current, so a replacement device comes up the same
        publish_player(db, player, note="local display settings changed")
    player.last_heartbeat_at = now
    player.last_ip = client_ip(request)
    if body.app_version:
        player.app_version = body.app_version
    if body.os_version:
        player.os_version = body.os_version
    if body.capabilities:
        was_webp = player_decodes_webp(player)
        player.capabilities = body.capabilities
        if player_decodes_webp(player) != was_webp and get_setting(db, "auto_publish"):
            publish_player(db, player, note="player image formats changed")  # WebP or its fallback copy
    if body.manifest_version and body.manifest_version != player.active_manifest_version and body.deployment_status == "active":
        player.active_manifest_version = body.manifest_version
        dep = db.scalar(select(Deployment).where(Deployment.player_id == player.id,
                                                 Deployment.version == body.manifest_version)
                        .order_by(Deployment.id.desc()).limit(1))
        if dep and dep.status != "active":
            for old in db.scalars(select(Deployment).where(Deployment.player_id == player.id, Deployment.status == "active")):
                old.status = "superseded"
            dep.status, dep.activated_at = "active", now
            hub.emit("deployment.active", {"player_id": player.id, "version": dep.version})
    if body.deployment_status == "failed" and body.failed_version:
        dep = db.scalar(select(Deployment).where(Deployment.player_id == player.id, Deployment.version == body.failed_version)
                        .order_by(Deployment.id.desc()).limit(1))
        if dep and dep.status == "published":
            dep.status = "failed"
            dep.note = (body.failure_reason or "player reported failure")[:300]
            db.add(Alert(severity="error", kind="deployment_failed", player_id=player.id,
                         message=f"Deployment to '{player.name}' failed: {dep.note}. Player kept its last working content."))
            hub.emit("deployment.failed", {"player_id": player.id, "version": dep.version, "reason": dep.note})
    if not was_online:
        for a in db.scalars(select(Alert).where(Alert.player_id == player.id, Alert.kind == "player_offline",
                                                Alert.resolved.is_(False))):
            a.resolved, a.resolved_at = True, now
        hub.emit("player.online", {"player_id": player.id, "name": player.name})
    try:
        from .. import updates
        updates.maybe_update_player(db, player)
        db.flush()
    except Exception:
        log.exception("player update check failed")
    pending = list(db.scalars(select(DeviceCommand).where(DeviceCommand.player_id == player.id,
                                                          DeviceCommand.status.in_(("pending", "sent")))
                              .order_by(DeviceCommand.id)))
    for c in pending:
        c.status = "sent"
    latest = latest_deployment(db, player.id)
    db.commit()
    hub.notify_dashboards({"type": "player_status", "id": player.id})
    return {"server_time_ms": int(time.time() * 1000), "protocol": PROTOCOL_VERSION,
            "manifest_version": latest.version if latest else None,
            "heartbeat_interval": get_settings().heartbeat_interval,
            "player_version": player_bundle_version(),
            "commands": [{"id": c.id, "command": c.command, "payload": c.payload} for c in pending],
            "emergency": active_broadcasts_for(db, player),
            "conditions": condition_states(db),
            "sharing": peers.for_player(db, player)}


class PlaybackEventIn(BaseModel):
    uid: str | None = Field(default=None, max_length=64)  # idempotency key generated by player
    content_type: str
    media_id: int | None = None
    layout_id: int | None = None
    playlist_id: int | None = None
    schedule_id: int | None = None
    name: str | None = Field(default=None, max_length=300)
    started_at: datetime
    duration_ms: int = Field(ge=0)
    completed: bool = True


class EventsIn(BaseModel):
    events: list[PlaybackEventIn] = Field(max_length=5000)


@router.post("/events")
def playback_events(body: EventsIn, player: Player = Depends(current_device), db: Session = Depends(get_db)):
    """Proof-of-playback events confirmed by the player (stored with evidence='confirmed')."""
    accepted = 0
    for e in body.events:
        if e.uid and db.scalar(select(PlaybackEvent.id).where(PlaybackEvent.event_uid == f"{player.id}:{e.uid}")):
            continue
        started = e.started_at if e.started_at.tzinfo else e.started_at.replace(tzinfo=timezone.utc)
        db.add(PlaybackEvent(player_id=player.id, event_uid=f"{player.id}:{e.uid}" if e.uid else None,
                             content_type=e.content_type, media_id=e.media_id, layout_id=e.layout_id,
                             playlist_id=e.playlist_id, schedule_id=e.schedule_id, content_name=e.name,
                             started_at=started, duration_ms=e.duration_ms, completed=e.completed))
        accepted += 1
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return {"accepted": accepted}


class LogIn(BaseModel):
    level: str = "info"
    message: str = Field(max_length=4000)
    context: dict[str, Any] = {}
    at: datetime | None = None


class LogsIn(BaseModel):
    logs: list[LogIn] = Field(max_length=1000)


@router.post("/logs")
def device_logs(body: LogsIn, player: Player = Depends(current_device), db: Session = Depends(get_db)):
    for entry in body.logs:
        db.add(PlayerLog(player_id=player.id, level=entry.level[:10], message=entry.message, context=entry.context,
                         created_at=entry.at or datetime.now(timezone.utc)))
    db.commit()
    return {"accepted": len(body.logs)}


@router.get("/media/{asset_id}")
def device_media(asset_id: int, variant: int | None = None, player: Player = Depends(current_device),
                 db: Session = Depends(get_db)):
    """Asset download with HTTP Range support (resumable). Integrity is verified by the player via sha256."""
    asset = db.get(MediaAsset, asset_id)
    if asset is None:
        raise HTTPException(404, "Media not found")
    media_root = get_settings().media_path
    if variant is not None:
        v = db.get(MediaVariant, variant)
        if v is None or v.asset_id != asset.id:
            raise HTTPException(404, "Variant not found")
        path, mime, sha = media_root / v.path, v.mime, v.sha256
    else:
        path, mime, sha = media_root / asset.path, asset.mime, asset.sha256
    if not path.exists():
        raise HTTPException(410, "Media file missing on server")
    return FileResponse(path, media_type=mime, headers={"ETag": f'"{sha}"', "X-Content-SHA256": sha,
                                                        "Cache-Control": "private, max-age=31536000, immutable"})


@router.get("/datasources/{ds_id}")
def device_datasource(ds_id: int, player: Player = Depends(current_device), db: Session = Depends(get_db)):
    ds = db.get(DataSource, ds_id)
    if ds is None:
        raise HTTPException(404, "Data source not found")
    ds_refresh(db, ds)
    return ds_payload(ds)


@router.post("/screenshot")
async def upload_screenshot(file: UploadFile = File(...), player: Player = Depends(current_device),
                            db: Session = Depends(get_db)):
    data = await file.read(8 * 1024 * 1024 + 1)
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(413, "Screenshot too large")
    from io import BytesIO
    from PIL import Image
    try:
        im = Image.open(BytesIO(data))
        im.thumbnail((1280, 1280))
        out = get_settings().data_dir / "screenshots" / f"{player.id}.jpg"
        out.parent.mkdir(parents=True, exist_ok=True)
        im.convert("RGB").save(out, "JPEG", quality=80)
    except Exception:
        raise HTTPException(422, "Invalid image")
    player.screenshot_path = out.name
    player.screenshot_at = datetime.now(timezone.utc)
    db.commit()
    hub.notify_dashboards({"type": "screenshot", "id": player.id})
    return {"ok": True}


class AckIn(BaseModel):
    status: str = "acked"  # acked|failed
    result: dict[str, Any] = {}


@router.post("/commands/{command_id}/ack")
def ack_command(command_id: int, body: AckIn, player: Player = Depends(current_device), db: Session = Depends(get_db)):
    cmd = db.get(DeviceCommand, command_id)
    if cmd is None or cmd.player_id != player.id:
        raise HTTPException(404, "Command not found")
    cmd.status = "failed" if body.status == "failed" else "acked"
    cmd.result = body.result
    cmd.acked_at = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True}


@router.websocket("/ws")
async def device_ws(ws: WebSocket):
    """Push channel: manifest_updated, command, revoked, sync_ping. Auth via ``device_token`` query
    parameter or ``Authorization: Device`` header (browsers cannot set WS headers)."""
    token = ws.query_params.get("device_token") or ""
    auth = ws.headers.get("authorization", "")
    if auth.lower().startswith("device "):
        token = auth[7:].strip()
    db = SessionLocal()
    try:
        player = db.scalar(select(Player).where(Player.credential_hash == token_hash(token))) if token else None
        if not player or player.revoked_at:
            await ws.close(code=4401)
            return
        pid = player.id
    finally:
        db.close()
    await ws.accept()
    hub.loop = asyncio.get_running_loop()
    hub.add_player(pid, ws)
    hub.notify_dashboards({"type": "player_status", "id": pid})
    try:
        await ws.send_text(json.dumps({"type": "hello", "server_time_ms": int(time.time() * 1000)}))
        while True:
            msg = await ws.receive_text()
            try:
                data = json.loads(msg)
            except ValueError:
                continue
            if data.get("type") == "ping":
                await ws.send_text(json.dumps({"type": "pong", "t0": data.get("t0"),
                                               "server_time_ms": int(time.time() * 1000)}))
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove_player(pid, ws)
        hub.notify_dashboards({"type": "player_status", "id": pid})
