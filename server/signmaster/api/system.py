"""System administration: settings, status, backups/restore, webhooks and automation triggers."""
from __future__ import annotations

import platform
import secrets
import socket
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import PROTOCOL_VERSION, __version__
from ..audit import audit
from ..backup import BackupError, create_backup, export_config, stage_restore, verify_backup
from ..config import get_settings
from ..db import current_revision, get_db
from ..deps import Actor, client_ip, current_actor, require
from ..events import hub
from ..models import BackupRecord, Player, Webhook
from ..store import DEFAULTS, all_settings, set_setting
from ..webhooks import EVENTS, deliver
from .common import get_or_404, iso

router = APIRouter(tags=["system"])
STARTED = time.time()


def local_addresses() -> list[str]:
    addrs = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addrs.add(info[4][0])
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        addrs.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return sorted(a for a in addrs if not a.startswith("127."))


@router.get("/system/info")
def info():
    """Public, non-sensitive server identity (used by players for discovery/verification)."""
    return {"product": "SIGNMASTER", "version": __version__, "protocol": PROTOCOL_VERSION,
            "server_time_ms": int(time.time() * 1000)}


@router.get("/system/status")
def status(actor: Actor = Depends(require("monitoring.read")), db: Session = Depends(get_db)):
    s = get_settings()
    import shutil
    disk = shutil.disk_usage(s.media_path)
    try:
        rev = current_revision()
    except Exception:
        rev = None
    return {"version": __version__, "protocol": PROTOCOL_VERSION, "uptime_s": int(time.time() - STARTED),
            "python": platform.python_version(), "os": f"{platform.system()} {platform.release()}",
            "hostname": socket.gethostname(), "addresses": local_addresses(), "port": s.port,
            "data_dir": str(s.data_dir), "media_dir": str(s.media_path), "backup_dir": str(s.backup_path),
            "database": "sqlite" if s.db_url.startswith("sqlite") else s.db_url.split(":")[0],
            "schema_revision": rev, "ffmpeg": bool(s.tool("ffmpeg")), "ffprobe": bool(s.tool("ffprobe")),
            "disk_total": disk.total, "disk_free": disk.free, "connected_players": len(hub.players),
            "tls": bool(s.tls_cert), "timezone_default": s.timezone,
            "public_url": s.public_base, "cloud_mode": s.cloud_mode,
            "discovery": s.discovery_enabled, "vms_enabled": s.vms_enabled}


class SettingsIn(BaseModel):
    values: dict[str, Any]


@router.get("/settings")
def get_settings_api(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    return all_settings(db)


@router.put("/settings")
def put_settings(body: SettingsIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    unknown = set(body.values) - set(DEFAULTS)
    if unknown:
        raise HTTPException(422, f"Unknown settings: {sorted(unknown)}")
    if "default_timezone" in body.values:
        from zoneinfo import ZoneInfo
        try:
            ZoneInfo(body.values["default_timezone"])
        except Exception:
            raise HTTPException(422, "Unknown timezone")
    for k, v in body.values.items():
        set_setting(db, k, v)
    audit(db, actor, "settings.update", "settings", None, body.values)
    db.commit()
    from ..manifest import content_changed
    content_changed(db)
    return all_settings(db)


# ----------------------------------------------------------------- backups
class BackupIn(BaseModel):
    include_media: bool = False
    password: str | None = Field(default=None, min_length=8, max_length=256)
    note: str | None = None


def _backup_out(b: BackupRecord) -> dict[str, Any]:
    return {"id": b.id, "filename": b.filename, "size": b.size, "sha256": b.sha256, "encrypted": b.encrypted,
            "includes_media": b.includes_media, "verified": b.verified, "verified_at": iso(b.verified_at),
            "kind": b.kind, "note": b.note, "created_at": iso(b.created_at)}


@router.get("/backups")
def list_backups(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    return [_backup_out(b) for b in db.scalars(select(BackupRecord).order_by(BackupRecord.id.desc()))]


@router.post("/backups", status_code=201)
def make_backup(body: BackupIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    try:
        rec = create_backup(db, include_media=body.include_media, password=body.password, note=body.note)
    except BackupError as exc:
        raise HTTPException(422, str(exc))
    audit(db, actor, "backup.create", "backup", rec.id, {"media": body.include_media, "encrypted": bool(body.password)})
    db.commit()
    hub.emit("backup.completed", {"filename": rec.filename, "size": rec.size})
    return _backup_out(rec)


class VerifyIn(BaseModel):
    password: str | None = None


@router.post("/backups/{bid}/verify")
def verify(bid: int, body: VerifyIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    from datetime import datetime, timezone
    b = get_or_404(db, BackupRecord, bid, "Backup")
    try:
        result = verify_backup(get_settings().backup_path / b.filename, body.password)
    except BackupError as exc:
        b.verified = False
        db.commit()
        raise HTTPException(422, str(exc))
    b.verified, b.verified_at = True, datetime.now(timezone.utc)
    db.commit()
    return result


@router.get("/backups/{bid}/download")
def download_backup(bid: int, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    b = get_or_404(db, BackupRecord, bid, "Backup")
    audit(db, actor, "backup.download", "backup", b.id)
    db.commit()
    return FileResponse(get_settings().backup_path / b.filename, filename=b.filename,
                        media_type="application/octet-stream")


@router.delete("/backups/{bid}")
def delete_backup(bid: int, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    b = get_or_404(db, BackupRecord, bid, "Backup")
    (get_settings().backup_path / b.filename).unlink(missing_ok=True)
    audit(db, actor, "backup.delete", "backup", b.id, {"filename": b.filename})
    db.delete(b)
    db.commit()
    return {"ok": True}


@router.post("/backups/restore")
async def restore(file: UploadFile | None = File(None), backup_id: int | None = Form(None),
                  password: str | None = Form(None), actor: Actor = Depends(require("system.manage")),
                  db: Session = Depends(get_db)):
    """Verify and stage a restore (from an uploaded file or an existing backup). A safety backup of the
    current database is taken. The restore is applied when the service restarts."""
    s = get_settings()
    if file is not None:
        path = s.data_dir / "tmp" / f"restore-{secrets.token_hex(8)}.smbak"
        with open(path, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                out.write(chunk)
    elif backup_id is not None:
        path = s.backup_path / get_or_404(db, BackupRecord, backup_id, "Backup").filename
    else:
        raise HTTPException(422, "Provide a file or backup_id")
    try:
        info = verify_backup(path, password)
        create_backup(db, kind="pre-restore", note="automatic safety backup before restore")
        stage_restore(path, password)
    except BackupError as exc:
        raise HTTPException(422, str(exc))
    finally:
        if file is not None:
            path.unlink(missing_ok=True)
    audit(db, actor, "backup.restore_staged", "backup", backup_id, info)
    db.commit()
    return {"staged": True, "backup": info, "next_step": "Restart the SIGNMASTER service to apply the restore."}


@router.get("/export/config")
def config_export(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    return JSONResponse(export_config(db), headers={"Content-Disposition": "attachment; filename=signmaster-config.json"})


# ---------------------------------------------------------------- webhooks
class WebhookIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    url: str = Field(pattern=r"^https?://", max_length=1000)
    events: list[str] = []
    enabled: bool = True


def _hook_out(h: Webhook) -> dict[str, Any]:
    return {"id": h.id, "name": h.name, "url": h.url, "events": h.events, "enabled": h.enabled,
            "last_status": h.last_status, "last_error": h.last_error, "last_delivery_at": iso(h.last_delivery_at)}


@router.get("/webhooks")
def list_hooks(actor: Actor = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    return {"events": EVENTS, "webhooks": [_hook_out(h) for h in db.scalars(select(Webhook).order_by(Webhook.id))]}


@router.post("/webhooks", status_code=201)
def create_hook(body: WebhookIn, actor: Actor = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    bad = [e for e in body.events if e not in EVENTS and e != "*"]
    if bad:
        raise HTTPException(422, f"Unknown events: {bad}")
    h = Webhook(**body.model_dump(), secret=secrets.token_hex(24))
    db.add(h)
    db.flush()
    audit(db, actor, "webhook.create", "webhook", h.id, {"url": h.url})
    db.commit()
    return {**_hook_out(h), "secret": h.secret}


@router.put("/webhooks/{hid}")
def update_hook(hid: int, body: WebhookIn, actor: Actor = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    h = get_or_404(db, Webhook, hid, "Webhook")
    for k, v in body.model_dump().items():
        setattr(h, k, v)
    db.commit()
    return _hook_out(h)


@router.delete("/webhooks/{hid}")
def delete_hook(hid: int, actor: Actor = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    h = get_or_404(db, Webhook, hid, "Webhook")
    db.delete(h)
    db.commit()
    return {"ok": True}


@router.post("/webhooks/{hid}/test")
def test_hook(hid: int, actor: Actor = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    get_or_404(db, Webhook, hid, "Webhook")
    deliver(hid, "test", {"message": "SIGNMASTER webhook test"})
    db.expire_all()
    return _hook_out(db.get(Webhook, hid))


# ------------------------------------------------------- automation trigger
class TriggerIn(BaseModel):
    action: Literal["emergency_on", "emergency_off", "display", "publish", "command"]
    player_ids: list[str] = []
    group_ids: list[int] = []
    all_players: bool = False
    state: str | None = None
    content_type: str | None = None
    content_id: int | None = None
    duration_minutes: int | None = None
    command: str | None = None
    name: str | None = None


@router.post("/integrations/trigger")
def trigger(body: TriggerIn, request: Request, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    """Single endpoint for external automation (Zapier, Make, n8n, Power Automate, Home Assistant, MQTT
    bridges, ticketless-parking systems...). Authenticate with an API key: ``Authorization: Bearer smk_...``."""
    from .deployments import PublishIn, publish
    from .players import CommandIn, DisplayIn, send_command, set_display_state
    from .schedules import EmergencyIn, activate_emergency, clear_emergencies

    hub.emit("trigger.received", {"action": body.action, "actor": actor.name, "ip": client_ip(request)})
    if body.action == "emergency_on":
        if not actor.can("display.control"):
            raise HTTPException(403, "Missing permission: display.control")
        ct = body.content_type or "layout"
        e = EmergencyIn(name=body.name or "Automation emergency", content_type=ct,
                        playlist_id=body.content_id if ct == "playlist" else None,
                        layout_id=body.content_id if ct == "layout" else None,
                        media_id=body.content_id if ct == "media" else None, player_ids=body.player_ids,
                        group_ids=body.group_ids, all_players=body.all_players, duration_minutes=body.duration_minutes)
        return activate_emergency(e, actor, db)
    if body.action == "emergency_off":
        if not actor.can("display.control"):
            raise HTTPException(403, "Missing permission: display.control")
        return clear_emergencies(actor, db)
    if body.action == "display":
        if not actor.can("display.control"):
            raise HTTPException(403, "Missing permission: display.control")
        return set_display_state(DisplayIn(player_ids=body.player_ids, group_ids=body.group_ids,
                                           all_players=body.all_players, state=body.state or "SCHEDULE",
                                           duration_minutes=body.duration_minutes), actor, db)
    if body.action == "publish":
        if not actor.can("deploy.publish"):
            raise HTTPException(403, "Missing permission: deploy.publish")
        return publish(PublishIn(player_ids=body.player_ids, group_ids=body.group_ids, all_players=body.all_players,
                                 note="automation trigger"), actor, db)
    if not actor.can("display.control"):
        raise HTTPException(403, "Missing permission: display.control")
    out = []
    ids = body.player_ids or ([p.id for p in db.scalars(select(Player).where(Player.revoked_at.is_(None)))] if body.all_players else [])
    for pid in ids:
        out.append(send_command(pid, CommandIn(command=body.command or "reload"), actor, db))
    return {"sent": out}


# ---- automatic updates (see updates.py) ---------------------------------------------------------
def _update_status(db: Session) -> dict[str, Any]:
    from .. import updates
    st = updates.load_state()
    kind = updates.install_kind()
    return {
        "current": __version__, "latest": st.get("latest"), "available": bool(st.get("available")),
        "notes": st.get("notes"), "html_url": st.get("html_url"), "published_at": st.get("published_at"),
        "checked_at": st.get("checked_at"), "error": st.get("error"), "note": st.get("note"),
        "install": st.get("install"), "install_kind": kind, "can_self_install": updates.can_self_install(kind),
        "manual_command": updates.manual_instructions(kind), "prefs": updates.prefs(db),
        "players": updates.player_summary(db),
    }


@router.get("/system/updates")
def get_updates(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    return _update_status(db)


@router.post("/system/updates/check")
def check_updates(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    from .. import updates
    updates.check(force=True)
    return _update_status(db)


@router.post("/system/updates/install")
def install_update(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    from .. import updates
    try:
        result = updates.install_server(db, reason=f"started by {actor.name}")
    except Exception as e:
        raise HTTPException(502, f"The update could not start: {e}")
    audit(db, actor, "system.update", "system", None, result)
    db.commit()
    return {**result, "status": _update_status(db)}


@router.post("/system/updates/players")
def update_players_now(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    """Send the update to every self-updating player that is behind, outside the nightly window."""
    from .. import updates
    st = updates.load_state()
    queued = 0
    for pl in db.scalars(select(Player).where(Player.revoked_at.is_(None))):
        payload = updates.player_update(pl, st)
        if payload and updates.queue_player_update(db, pl, payload, force=True):
            queued += 1
    audit(db, actor, "players.update_app", "players", None, {"queued": queued, "version": st.get("latest")})
    db.commit()
    return {"queued": queued, "status": _update_status(db)}
