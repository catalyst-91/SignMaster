"""Content manifest generation and deployment publishing (Player Protocol v1)."""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

import segno
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import PROTOCOL_VERSION, fleet
from .config import get_settings
from .events import hub
from .models import (
    DataSource, Deployment, Holiday, Layout, MediaAsset, Player, PlayerGroupMember, Playlist,
    Schedule, ScheduleTarget, Site, SyncGroup,
)
from .store import get_setting
from .wayfinding import compute as compute_wayfinding


def player_timezone(db: Session, player: Player) -> str:
    if player.timezone:
        return player.timezone
    if player.site_id:
        site = db.get(Site, player.site_id)
        if site and site.timezone:
            return site.timezone
    return get_setting(db, "default_timezone") or get_settings().timezone


def player_group_ids(db: Session, player_id: str) -> list[int]:
    return list(db.scalars(select(PlayerGroupMember.group_id).where(PlayerGroupMember.player_id == player_id)))


def schedules_for_player(db: Session, player: Player) -> list[tuple[Schedule, int]]:
    """Enabled schedules targeting the player directly (specificity 2) or via a group (1)."""
    gids = player_group_ids(db, player.id)
    conds = [ScheduleTarget.player_id == player.id]
    if gids:
        conds.append(ScheduleTarget.group_id.in_(gids))
    rows = db.execute(
        select(Schedule, ScheduleTarget).join(ScheduleTarget, ScheduleTarget.schedule_id == Schedule.id)
        .where(or_(*conds), Schedule.enabled.is_(True))
    ).all()
    best: dict[int, tuple[Schedule, int]] = {}
    for sched, tgt in rows:
        spec = 2 if tgt.player_id == player.id else 1
        if sched.id not in best or best[sched.id][1] < spec:
            best[sched.id] = (sched, spec)
    yesterday = date.today() - timedelta(days=1)
    return [v for v in best.values() if v[0].end_date is None or v[0].end_date >= yesterday]


def schedule_content_id(s: Schedule) -> Any:
    return {"playlist": s.playlist_id, "layout": s.layout_id, "media": s.media_id}.get(s.content_type)


def schedule_rule_dict(s: Schedule, specificity: int) -> dict[str, Any]:
    return {
        "id": s.id, "name": s.name, "content_type": s.content_type, "content_id": schedule_content_id(s),
        "start_date": s.start_date.isoformat() if s.start_date else None,
        "end_date": s.end_date.isoformat() if s.end_date else None,
        "start_time": s.start_time, "end_time": s.end_time, "days": s.days_of_week,
        "exclude_holidays": s.exclude_holidays, "holidays_only": s.holidays_only,
        "priority": s.priority, "is_emergency": s.is_emergency, "specificity": specificity, "seq": s.id,
        **({"condition": {"id": s.condition_id, "negate": bool(s.condition_negate)}} if s.condition_id else {}),
    }


def _ms(dt: datetime | None) -> int | None:
    return int(dt.timestamp() * 1000) if dt else None


def _qr_svg(data: str) -> str:
    qr = segno.make(data or " ", error="m")
    return qr.svg_inline(scale=4, border=1, dark="#000", light="#fff")


class _Collector:
    def __init__(self, db: Session, require_approval: bool, webp: bool = True):
        self.db = db
        self.require_approval = require_approval
        self.webp = webp  # False for players that said they can't decode WebP: they get the compat copy
        self.playlists: dict[int, dict] = {}
        self.layouts: dict[int, dict] = {}
        self.media: dict[int, dict] = {}
        self.datasources: dict[int, dict] = {}
        self.warnings: list[str] = []
        self._visiting: set[int] = set()
        self.now = datetime.now(timezone.utc)

    def _approved(self, obj: Any, label: str) -> bool:
        if self.require_approval and getattr(obj, "approval_status", "approved") != "approved":
            self.warnings.append(f"{label} '{obj.name}' is not approved and was excluded")
            return False
        return True

    def add_media(self, media_id: int | None) -> bool:
        if media_id is None:
            return False
        if media_id in self.media:
            return True
        m = self.db.get(MediaAsset, media_id)
        if m is None:
            self.warnings.append(f"media {media_id} is missing")
            return False
        if m.deleted_at is not None:
            self.warnings.append(f"{m.name!r} is in Recently deleted")
            return False
        if m.status != "ready":
            self.warnings.append(f"media '{m.name}' is not ready ({m.status})")
            return False
        if m.expires_at and m.expires_at < self.now:
            self.warnings.append(f"media '{m.name}' has expired")
            return False
        if not self._approved(m, "media"):
            return False
        variant = next((v for v in m.variants if v.profile == "playback"), None)
        if not self.webp:
            variant = next((v for v in m.variants if v.profile == "compat"), variant)
        entry = {
            "id": m.id, "name": m.name, "kind": m.kind,
            "mime": variant.mime if variant else m.mime,
            "sha256": variant.sha256 if variant else m.sha256,
            "size": variant.size if variant else m.size,
            "width": (variant.width if variant else None) or m.width,
            "height": (variant.height if variant else None) or m.height,
            "duration_ms": m.duration_ms,
            "url": f"/api/v1/device/media/{m.id}" + (f"?variant={variant.id}" if variant else ""),
            "expires_ms": _ms(m.expires_at),
        }
        self.media[m.id] = entry
        return True

    def add_datasource(self, ds_id: int | None) -> None:
        if ds_id is None or ds_id in self.datasources:
            return
        ds = self.db.get(DataSource, ds_id)
        if ds is None:
            self.warnings.append(f"data source {ds_id} missing")
            return
        self.datasources[ds.id] = {"id": ds.id, "name": ds.name, "kind": ds.kind,
                                   "refresh_seconds": ds.refresh_seconds,
                                   "config": {k: v for k, v in (ds.config or {}).items()
                                              if k in ("units", "location_name", "embed_url", "max_items")}}

    def add_layout(self, layout_id: int | None, depth: int = 0) -> bool:
        if layout_id is None:
            return False
        if layout_id in self.layouts or layout_id in self._visiting:
            return True
        lay = self.db.get(Layout, layout_id)
        if lay is None:
            self.warnings.append(f"layout {layout_id} is missing")
            return False
        if lay.deleted_at is not None:
            self.warnings.append(f"{lay.name!r} is in Recently deleted")
            return False
        if lay.expires_at and lay.expires_at < self.now:
            self.warnings.append(f"layout '{lay.name}' has expired")
            return False
        if not self._approved(lay, "layout"):
            return False
        doc = copy.deepcopy(lay.document or {})
        for el in doc.get("elements", []):
            props = el.setdefault("props", {})
            t = el.get("type")
            if t in ("image", "video") and props.get("media_id") is not None:
                if not self.add_media(int(props["media_id"])):
                    props["missing"] = True
            elif t == "qr":
                props["svg"] = _qr_svg(str(props.get("data", "")))
            elif t == "playlist" and props.get("playlist_id") and depth < 2:
                self.add_playlist(int(props["playlist_id"]), depth + 1)
            if props.get("datasource_id"):
                self.add_datasource(int(props["datasource_id"]))
        bg = doc.get("background", {})
        if isinstance(bg, dict) and bg.get("media_id"):
            self.add_media(int(bg["media_id"]))
        # content reached through touch actions travels with the layout so it works offline
        self._visiting.add(lay.id)
        for el in doc.get("elements", []):
            for a in el.get("actions") or []:
                tgt = a.get("target")
                try:
                    tid = int(tgt)
                except (TypeError, ValueError):
                    continue
                if a.get("do") == "go_layout" and depth < 4:
                    self.add_layout(tid, depth + 1)
                elif a.get("do") == "go_playlist" and depth < 4:
                    self.add_playlist(tid, depth + 1)
                elif a.get("do") == "play_media":
                    self.add_media(tid)
        self._visiting.discard(lay.id)
        self.layouts[lay.id] = {"id": lay.id, "name": lay.name, "width": lay.width, "height": lay.height,
                                "duration_ms": lay.duration_ms, "document": doc, "expires_ms": _ms(lay.expires_at)}
        return True

    def add_playlist(self, playlist_id: int | None, depth: int = 0) -> bool:
        if playlist_id is None:
            return False
        if playlist_id in self.playlists:
            return True
        pl = self.db.get(Playlist, playlist_id)
        if pl is None:
            self.warnings.append(f"playlist {playlist_id} is missing")
            return False
        if pl.deleted_at is not None:
            self.warnings.append(f"{pl.name!r} is in Recently deleted")
            return False
        if not self._approved(pl, "playlist"):
            return False
        items = []
        for it in pl.items:
            if it.item_type == "media" and self.add_media(it.media_id):
                m = self.media[it.media_id]
                dur = it.duration_ms or (m["duration_ms"] if m["kind"] == "video" else None) or 10000
                items.append({"id": it.id, "type": "media", "ref": it.media_id, "duration_ms": dur,
                              "transition": it.transition, "fit": it.fit})
            elif it.item_type == "layout" and self.add_layout(it.layout_id, depth):
                lay = self.layouts[it.layout_id]
                items.append({"id": it.id, "type": "layout", "ref": it.layout_id,
                              "duration_ms": it.duration_ms or lay["duration_ms"], "transition": it.transition})
        self.playlists[pl.id] = {"id": pl.id, "name": pl.name, "shuffle": pl.shuffle, "items": items}
        return True


def resolve_fallback(db: Session, player: Player) -> dict[str, Any] | None:
    """Content shown when nothing is scheduled: player option > player default playlist >
    site option > server-wide default."""
    candidates = [(player.options or {}).get("fallback")]
    if player.default_playlist_id:
        candidates.append({"type": "playlist", "id": player.default_playlist_id})
    if player.site_id:
        site = db.get(Site, player.site_id)
        candidates.append((site.options or {}).get("fallback") if site else None)
    candidates.append(get_setting(db, "default_fallback"))
    for c in candidates:
        if isinstance(c, dict) and c.get("type") in ("playlist", "layout", "media") and c.get("id"):
            return {"type": c["type"], "id": int(c["id"])}
    return None


def player_decodes_webp(player: Player) -> bool:
    """Players from this version on report the image formats they decode. Older ones don't say,
    so they get a PNG or JPEG copy of each WebP to be safe."""
    return "webp" in ((player.capabilities or {}).get("image_formats") or [])


def build_manifest(db: Session, player: Player) -> dict[str, Any]:
    require_approval = bool(get_setting(db, "require_approval"))
    col = _Collector(db, require_approval, webp=player_decodes_webp(player))
    tz = player_timezone(db, player)

    rules = []
    for sched, spec in schedules_for_player(db, player):
        ok = True
        if sched.content_type == "playlist":
            ok = col.add_playlist(sched.playlist_id)
        elif sched.content_type == "layout":
            ok = col.add_layout(sched.layout_id)
        elif sched.content_type == "media":
            ok = col.add_media(sched.media_id)
        if ok:
            rules.append(schedule_rule_dict(sched, spec))
        else:
            col.warnings.append(f"schedule '{sched.name}' skipped: content unavailable")
    if player.default_playlist_id:
        col.add_playlist(player.default_playlist_id)
    opts = player.options or {}
    fallback = resolve_fallback(db, player)
    if fallback:
        ok = {"playlist": col.add_playlist, "layout": col.add_layout, "media": col.add_media}[fallback["type"]](fallback["id"])
        if not ok:
            col.warnings.append("fallback content unavailable")
            fallback = None
    screensaver = {**(get_setting(db, "screensaver") or {}), **(opts.get("screensaver") or {})}
    for mid in screensaver.get("media_ids") or []:
        col.add_media(int(mid))
    site = db.get(Site, player.site_id) if player.site_id else None
    wayfinding = compute_wayfinding(site.options if site else None, opts.get("wayfinding"))

    region = get_setting(db, "holiday_region") or get_settings().holiday_region
    today = date.today()
    hols = db.scalars(select(Holiday.date).where(Holiday.region == region, Holiday.date >= today - timedelta(days=2),
                                                 Holiday.date <= today + timedelta(days=400))).all()

    sync = None
    if player.sync_group_id:
        sg = db.get(SyncGroup, player.sync_group_id)
        if sg:
            sync = {"group_id": sg.id, "epoch_ms": sg.epoch_ms}

    manual = None
    if player.manual_display_state:
        until = player.manual_display_until
        if until is None or until > datetime.now(timezone.utc):
            manual = {"state": player.manual_display_state,
                      "until_ms": int(until.timestamp() * 1000) if until else None}

    takeover = None
    t = player.takeover or None
    if t and t.get("until") and datetime.fromisoformat(t["until"]) > datetime.now(timezone.utc):
        add = {"playlist": col.add_playlist, "layout": col.add_layout, "media": col.add_media}.get(t.get("type"))
        if add and add(int(t["id"])):
            takeover = {"type": t["type"], "id": int(t["id"]), "name": t.get("name"),
                        "until_ms": int(datetime.fromisoformat(t["until"]).timestamp() * 1000)}
        else:
            col.warnings.append("show-now content unavailable")

    from .extras import ambient_manifest as _ambient
    ambient = _ambient(db, player, col)

    from .venue_data import manifest_block as _venue_block
    venue_block = _venue_block(db, player, col.add_media)

    from .cast import manifest_entry as _cast_entry
    cast = _cast_entry(player)

    body = {
        "protocol": PROTOCOL_VERSION,
        "player": {
            "id": player.id, "name": player.name, "timezone": tz, "orientation": player.orientation,
            "resolution_override": player.resolution_override, "volume": player.volume,
            "default_playlist_id": player.default_playlist_id, "sync": sync, "manual_display": manual,
            "takeover": takeover, "cast": cast,
            "heartbeat_interval": get_settings().heartbeat_interval, "maintenance": player.maintenance or {},
            "wall": player.wall or {},
            "idle_message": get_setting(db, "idle_message"),
            "fallback": fallback, "screensaver": screensaver, "wayfinding": wayfinding,
            "touch": opts.get("touch") or {},
            "audio": opts.get("audio") or {"output": "auto"},
            "servers": fleet.servers_block(db, player),
            "local": fleet.local_block(player),
            "autostart": fleet.autostart(player),
        },
        "schedules": sorted(rules, key=lambda r: r["id"]),
        "holidays": sorted(h.isoformat() for h in hols),
        "playlists": {str(k): v for k, v in sorted(col.playlists.items())},
        "layouts": {str(k): v for k, v in sorted(col.layouts.items())},
        "media": {str(k): v for k, v in sorted(col.media.items())},
        "datasources": {str(k): v for k, v in sorted(col.datasources.items())},
        "warnings": sorted(set(col.warnings)),
    }
    if ambient:
        body["player"]["ambient"] = ambient
    if venue_block:  # only screens with a venue role carry it, so other manifests are unchanged
        body["venue"] = venue_block
    from . import roadmap
    roadmap.apply(db, player, body)  # optional features; changes nothing while they're off
    version = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
    body["version"] = version
    body["generated_at"] = datetime.now(timezone.utc).isoformat()
    body["total_bytes"] = sum(m["size"] for m in col.media.values())
    return body


def latest_deployment(db: Session, player_id: str) -> Deployment | None:
    return db.scalar(select(Deployment).where(Deployment.player_id == player_id,
                                              Deployment.status.in_(("published", "active")))
                     .order_by(Deployment.id.desc()).limit(1))


def publish_player(db: Session, player: Player, *, created_by: int | None = None, note: str | None = None,
                   rollout_id: str | None = None, manifest: dict | None = None, force: bool = False) -> Deployment | None:
    manifest = manifest or build_manifest(db, player)
    current = latest_deployment(db, player.id)
    if current and current.version == manifest["version"] and not force:
        return None
    for d in db.scalars(select(Deployment).where(Deployment.player_id == player.id,
                                                 Deployment.status == "published")):
        d.status = "superseded"
    dep = Deployment(player_id=player.id, version=manifest["version"], manifest=manifest, status="published",
                     created_by=created_by, note=note, rollout_id=rollout_id)
    db.add(dep)
    db.flush()
    hub.notify_player(player.id, {"type": "manifest_updated", "version": manifest["version"]})
    return dep


def active_players(db: Session) -> list[Player]:
    return list(db.scalars(select(Player).where(Player.revoked_at.is_(None), Player.credential_hash.is_not(None))))


def content_changed(db: Session, actor_user_id: int | None = None) -> int:
    """Called after any content/schedule change. Publishes to all players when auto-publish is on.

    Players that are part of an in-progress staged rollout are skipped. Returns the number of new
    deployments created."""
    if not get_setting(db, "auto_publish"):
        return 0
    n = 0
    for p in active_players(db):
        if publish_player(db, p, created_by=actor_user_id, note="auto-publish"):
            n += 1
    db.commit()
    return n
