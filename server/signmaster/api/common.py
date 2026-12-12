"""Shared API helpers and serializers."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, TypeVar

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..config import get_settings
from ..events import hub
from ..models import (
    Layout, MediaAsset, Player, PlayerGroup, Playlist, Schedule, User,
)

T = TypeVar("T")


def get_or_404(db: Session, model: type[T], ident: Any, label: str | None = None, deleted: bool = False) -> T:
    """Fetch by id or 404. Items in Recently deleted count as missing unless deleted=True."""
    obj = db.get(model, ident)
    if obj is None or (not deleted and getattr(obj, "deleted_at", None) is not None):
        raise HTTPException(404, f"{label or model.__name__} not found")
    return obj


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def ser_user(u: User) -> dict[str, Any]:
    return {"id": u.id, "username": u.username, "display_name": u.display_name, "email": u.email, "role": u.role,
            "is_active": u.is_active, "all_sites": u.all_sites, "site_ids": [a.site_id for a in u.site_access],
            "must_change_password": u.must_change_password, "created_at": iso(u.created_at),
            "last_login_at": iso(u.last_login_at), "mfa_enabled": bool(u.mfa_secret), "sso": bool(u.sso_subject), "locked": bool(u.locked_until and u.locked_until > datetime.now(timezone.utc)),
            "turned_off": list(u.turned_off or []), "invite_pending": bool(u.must_change_password and u.temp_password_expires_at),
            "invite_expires_at": iso(u.temp_password_expires_at) if u.must_change_password else None}


def player_online(p: Player) -> bool:
    if p.last_heartbeat_at is None:
        return False
    age = (datetime.now(timezone.utc) - p.last_heartbeat_at).total_seconds()
    return age <= get_settings().offline_after_seconds


def ser_player(p: Player, group_ids: list[int] | None = None) -> dict[str, Any]:
    st = p.status or {}
    return {
        "id": p.id, "name": p.name, "site_id": p.site_id, "platform": p.platform, "model": p.model,
        "os_version": p.os_version, "app_version": p.app_version, "device_uid": p.device_uid, "serial": p.serial,
        "orientation": p.orientation, "resolution_override": p.resolution_override, "timezone": p.timezone,
        "default_playlist_id": p.default_playlist_id, "sync_group_id": p.sync_group_id,
        "manual_display_state": p.manual_display_state, "manual_display_until": iso(p.manual_display_until),
        "volume": p.volume, "maintenance": p.maintenance or {}, "is_test_player": p.is_test_player,
        "notes": p.notes, "tags": p.tags or [], "wall": p.wall or {}, "options": p.options or {}, "capabilities": p.capabilities or {},
        "online": player_online(p), "ws_connected": hub.is_connected(p.id),
        "takeover": p.takeover if p.takeover and p.takeover.get("until", "") > datetime.now(timezone.utc).isoformat() else None,
        "last_heartbeat_at": iso(p.last_heartbeat_at), "last_ip": p.last_ip, "status": st,
        "active_manifest_version": p.active_manifest_version,
        "screenshot_at": iso(p.screenshot_at), "has_screenshot": bool(p.screenshot_path),
        "revoked": p.revoked_at is not None, "paired": p.credential_hash is not None,
        "created_at": iso(p.created_at), "group_ids": group_ids if group_ids is not None else [],
        # commanded vs confirmed display state are reported separately
        "display": {"commanded": st.get("display_state"), "confirmed_power": st.get("display_power"),
                    "power_confirmable": bool((p.capabilities or {}).get("display_power_status"))},
    }


def ser_group(g: PlayerGroup, member_ids: list[str]) -> dict[str, Any]:
    return {"id": g.id, "name": g.name, "site_id": g.site_id, "description": g.description, "player_ids": member_ids}


def ser_media(m: MediaAsset) -> dict[str, Any]:
    return {
        "id": m.id, "name": m.name, "folder_id": m.folder_id, "kind": m.kind, "mime": m.mime,
        "original_name": m.original_name, "size": m.size, "sha256": m.sha256, "width": m.width, "height": m.height,
        "duration_ms": m.duration_ms, "codecs": m.codecs or {}, "meta": m.meta or {}, "tags": m.tags or [],
        "status": m.status, "error": m.error, "approval_status": m.approval_status, "expires_at": iso(m.expires_at),
        "version": m.version, "created_at": iso(m.created_at), "updated_at": iso(m.updated_at),
        "thumbnail_url": f"/api/v1/media/{m.id}/thumbnail?v={m.version}" if m.thumbnail_path else None,
        "file_url": f"/api/v1/media/{m.id}/file?v={m.version}",
        "variants": [{"id": v.id, "profile": v.profile, "mime": v.mime, "width": v.width, "height": v.height,
                      "size": v.size} for v in m.variants],
    }


def ser_playlist(p: Playlist) -> dict[str, Any]:
    return {"id": p.id, "name": p.name, "site_id": p.site_id, "description": p.description, "shuffle": p.shuffle,
            "approval_status": p.approval_status, "created_at": iso(p.created_at), "updated_at": iso(p.updated_at),
            "items": [{"id": i.id, "position": i.position, "item_type": i.item_type, "media_id": i.media_id,
                       "layout_id": i.layout_id, "duration_ms": i.duration_ms, "transition": i.transition,
                       "fit": i.fit} for i in p.items]}


def ser_layout(lay: Layout, full: bool = True) -> dict[str, Any]:
    d = {"id": lay.id, "name": lay.name, "width": lay.width, "height": lay.height, "duration_ms": lay.duration_ms,
         "is_template": lay.is_template, "template_category": lay.template_category,
         "approval_status": lay.approval_status, "version": lay.version, "thumbnail": lay.thumbnail,
         "expires_at": iso(lay.expires_at),
         "created_at": iso(lay.created_at), "updated_at": iso(lay.updated_at)}
    if full:
        d["document"] = lay.document
    return d


def ser_schedule(s: Schedule) -> dict[str, Any]:
    return {
        "id": s.id, "name": s.name, "content_type": s.content_type, "playlist_id": s.playlist_id,
        "layout_id": s.layout_id, "media_id": s.media_id,
        "start_date": s.start_date.isoformat() if s.start_date else None,
        "end_date": s.end_date.isoformat() if s.end_date else None,
        "start_time": s.start_time, "end_time": s.end_time, "days_of_week": s.days_of_week,
        "exclude_holidays": s.exclude_holidays, "holidays_only": s.holidays_only, "priority": s.priority,
        "is_emergency": s.is_emergency, "enabled": s.enabled, "campaign_id": s.campaign_id, "color": s.color,
        "condition_id": s.condition_id, "condition_negate": bool(s.condition_negate),
        "player_ids": [t.player_id for t in s.targets if t.player_id],
        "group_ids": [t.group_id for t in s.targets if t.group_id],
        "created_at": iso(s.created_at), "updated_at": iso(s.updated_at),
    }


def content_name(db, cur: dict) -> str | None:
    """Name of what a player reports playing, for players that report ids only."""
    from ..models import Layout, MediaAsset, Playlist
    for key, model in (("media_id", MediaAsset), ("layout_id", Layout), ("playlist_id", Playlist)):
        if cur.get(key):
            obj = db.get(model, cur[key])
            if obj:
                return obj.name
    model = {"media": MediaAsset, "layout": Layout, "playlist": Playlist}.get(cur.get("content_type") or "")
    if model and cur.get("content_id"):
        obj = db.get(model, cur["content_id"])
        return obj.name if obj else None
    return None


def with_current_name(db, d: dict) -> dict:
    cur = (d.get("status") or {}).get("current")
    if isinstance(cur, dict) and not cur.get("name"):
        d["status"] = {**d["status"], "current": {**cur, "name": content_name(db, cur)}}
    return d
