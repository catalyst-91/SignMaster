"""Playlists, layouts (SIGNMASTER Studio documents), templates, data sources and campaigns."""
from __future__ import annotations

import json
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import recommend
from .. import trash
from ..audit import audit
from ..integrations import SECRET_KEYS

TOKEN_META = ("token_expires_at", "token_renewed_at", "token_renew_attempt_at", "token_renew_error",
              "refresh_token_expires_at")
from ..datasources import KINDS as DS_KINDS, payload as ds_payload, refresh as ds_refresh
from ..db import get_db
from ..deps import Actor, client_ip, require
from ..manifest import content_changed
from ..models import Campaign, DataSource, Layout, MediaAsset, Playlist, PlaylistItem, Schedule
from ..ratelimit import limiter
from ..security import new_token, token_hash
from ..store import get_setting
from .common import get_or_404, ser_layout, ser_playlist

router = APIRouter(tags=["content"])
TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates_lib"
TRANSITIONS = {"none", "fade", "slide-left", "slide-up", "zoom"}
FITS = {"contain", "cover", "fill"}


def _initial_approval(db: Session, actor: Actor) -> str:
    if get_setting(db, "require_approval") and not actor.can("content.approve"):
        return "pending"
    return "approved"


# --------------------------------------------------------------- playlists
class PlaylistItemIn(BaseModel):
    item_type: str = Field(pattern="^(media|layout)$")
    media_id: int | None = None
    layout_id: int | None = None
    duration_ms: int | None = Field(default=None, ge=1000, le=24 * 3600 * 1000)
    transition: str = "fade"
    fit: str = "contain"


class PlaylistIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    site_id: int | None = None
    description: str | None = None
    shuffle: bool = False
    items: list[PlaylistItemIn] = []


def _set_items(db: Session, pl: Playlist, items: list[PlaylistItemIn]) -> None:
    pl.items.clear()
    db.flush()
    for i, it in enumerate(items):
        if it.transition not in TRANSITIONS or it.fit not in FITS:
            raise HTTPException(422, "Invalid transition or fit")
        if it.item_type == "media":
            if it.media_id is None or not trash.is_alive(db.get(MediaAsset, it.media_id)):
                raise HTTPException(422, f"Unknown media {it.media_id}")
        elif it.layout_id is None or not trash.is_alive(db.get(Layout, it.layout_id)):
            raise HTTPException(422, f"Unknown layout {it.layout_id}")
        pl.items.append(PlaylistItem(position=i, item_type=it.item_type, media_id=it.media_id if it.item_type == "media" else None,
                                     layout_id=it.layout_id if it.item_type == "layout" else None,
                                     duration_ms=it.duration_ms, transition=it.transition, fit=it.fit))


@router.get("/playlists")
def list_playlists(actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return [ser_playlist(p) for p in db.scalars(select(Playlist).where(trash.alive(Playlist)).order_by(Playlist.name)) if actor.can_site(p.site_id)]


@router.post("/playlists", status_code=201)
def create_playlist(body: PlaylistIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    pl = Playlist(name=body.name, site_id=body.site_id, description=body.description, shuffle=body.shuffle,
                  approval_status=_initial_approval(db, actor))
    db.add(pl)
    db.flush()
    _set_items(db, pl, body.items)
    audit(db, actor, "playlist.create", "playlist", pl.id, {"name": pl.name, "items": len(body.items)})
    db.commit()
    content_changed(db)
    return ser_playlist(pl)


@router.get("/playlists/{pid}")
def get_playlist(pid: int, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return ser_playlist(get_or_404(db, Playlist, pid, "Playlist"))


@router.put("/playlists/{pid}")
def update_playlist(pid: int, body: PlaylistIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    pl = get_or_404(db, Playlist, pid, "Playlist")
    from .extras import track as _track
    _track(db, "playlist", pl.id, actor)  # keeps a change made while history was off
    pl.name, pl.site_id, pl.description, pl.shuffle = body.name, body.site_id, body.description, body.shuffle
    _set_items(db, pl, body.items)
    if _initial_approval(db, actor) == "pending":
        pl.approval_status = "pending"
    audit(db, actor, "playlist.update", "playlist", pl.id, {"name": pl.name, "items": len(body.items)})
    db.flush()
    _track(db, "playlist", pl.id, actor)
    db.commit()
    content_changed(db)
    return ser_playlist(pl)


@router.post("/playlists/{pid}/duplicate", status_code=201)
def duplicate_playlist(pid: int, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    src = get_or_404(db, Playlist, pid, "Playlist")
    pl = Playlist(name=f"{src.name} (copy)", site_id=src.site_id, description=src.description, shuffle=src.shuffle,
                  approval_status=_initial_approval(db, actor))
    for it in src.items:
        pl.items.append(PlaylistItem(position=it.position, item_type=it.item_type, media_id=it.media_id,
                                     layout_id=it.layout_id, duration_ms=it.duration_ms, transition=it.transition, fit=it.fit))
    db.add(pl)
    db.commit()
    return ser_playlist(pl)


@router.delete("/playlists/{pid}")
def delete_playlist(pid: int, force: bool = False, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    pl = get_or_404(db, Playlist, pid, "Playlist")
    used = [s.name for s in db.scalars(select(Schedule).where(Schedule.playlist_id == pid))]
    if used and not force:
        raise HTTPException(409, detail={"message": "Playlist is used by schedules", "schedules": used})
    audit(db, actor, "playlist.delete", "playlist", pid, {"name": pl.name})
    trash.soft_delete(pl, actor.name)
    db.commit()
    content_changed(db)
    return {"ok": True}


@router.post("/playlists/{pid}/approve")
def approve_playlist(pid: int, approved: bool = True, actor: Actor = Depends(require("content.approve")),
                     db: Session = Depends(get_db)):
    pl = get_or_404(db, Playlist, pid, "Playlist")
    pl.approval_status = "approved" if approved else "rejected"
    audit(db, actor, "playlist.approve" if approved else "playlist.reject", "playlist", pid)
    db.commit()
    content_changed(db)
    return ser_playlist(pl)


# ----------------------------------------------------------------- layouts
ELEMENT_TYPES = {"text", "image", "video", "shape", "clock", "date", "countdown", "qr", "rss", "ticker", "weather",
                 "webpage", "youtube", "html", "playlist", "datatable", "datavalue", "powerbi", "group",
                 "audio", "calendar", "countup", "menu", "office", "quote", "radar", "slides", "social", "wayfinding"}
TOUCH_ACTIONS = {"show", "hide", "toggle", "go_layout", "go_playlist", "play_media", "open_url", "back", "call_staff"}


class LayoutIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    width: int = Field(default=1920, ge=64, le=16384)
    height: int = Field(default=1080, ge=64, le=16384)
    duration_ms: int = Field(default=15000, ge=1000, le=24 * 3600 * 1000)
    document: dict[str, Any] = {}
    is_template: bool = False
    template_category: str | None = None
    thumbnail: str | None = Field(default=None, max_length=400_000)
    expires_at: datetime | None = None  # left out of a save = unchanged


def _validate_doc(doc: dict[str, Any]) -> None:
    els = doc.get("elements", [])
    if not isinstance(els, list) or len(els) > 2000:
        raise HTTPException(422, "document.elements must be a list (max 2000)")
    ids = set()
    for e in els:
        if not isinstance(e, dict) or e.get("type") not in ELEMENT_TYPES:
            raise HTTPException(422, f"Invalid element type: {e.get('type') if isinstance(e, dict) else e}")
        if e.get("id") in ids:
            raise HTTPException(422, f"Duplicate element id {e.get('id')}")
        ids.add(e.get("id"))
        acts = e.get("actions")
        if acts is not None:
            if not isinstance(acts, list) or len(acts) > 20:
                raise HTTPException(422, "actions must be a list (max 20)")
            for a in acts:
                if not isinstance(a, dict) or a.get("do") not in TOUCH_ACTIONS:
                    raise HTTPException(422, f"Invalid touch action: {a.get('do') if isinstance(a, dict) else a}")
    if len(json.dumps(doc)) > 5_000_000:
        raise HTTPException(413, "Layout document too large")


@router.get("/layouts")
def list_layouts(templates: bool | None = None, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    stmt = select(Layout).where(trash.alive(Layout)).order_by(Layout.updated_at.desc())
    if templates is not None:
        stmt = stmt.where(Layout.is_template.is_(templates))
    return [ser_layout(lay, full=False) for lay in db.scalars(stmt)]


@router.post("/layouts", status_code=201)
def create_layout(body: LayoutIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    _validate_doc(body.document)
    lay = Layout(**body.model_dump(), approval_status=_initial_approval(db, actor))
    db.add(lay)
    db.flush()
    audit(db, actor, "layout.create", "layout", lay.id, {"name": lay.name})
    db.commit()
    return ser_layout(lay)


@router.get("/layouts/{lid}")
def get_layout(lid: int, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return ser_layout(get_or_404(db, Layout, lid, "Layout"))


@router.put("/layouts/{lid}")
def update_layout(lid: int, body: LayoutIn, if_match: str | None = Header(default=None),
                  actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    """Save a layout. Send ``If-Match: <version>`` to detect concurrent edits (409 on conflict)."""
    lay = get_or_404(db, Layout, lid, "Layout")
    if if_match and if_match.strip('"') != str(lay.version):
        raise HTTPException(409, detail={"message": "Layout was modified by someone else", "version": lay.version})
    _validate_doc(body.document)
    from .extras import track as _track
    _track(db, "layout", lay.id, actor)
    for k, v in body.model_dump(exclude={"expires_at"}).items():
        setattr(lay, k, v)
    if "expires_at" in body.model_fields_set:
        lay.expires_at = body.expires_at
    lay.version += 1
    if _initial_approval(db, actor) == "pending":
        lay.approval_status = "pending"
    audit(db, actor, "layout.update", "layout", lay.id, {"name": lay.name, "version": lay.version})
    db.flush()
    _track(db, "layout", lay.id, actor)
    db.commit()
    content_changed(db)
    return ser_layout(lay)


@router.post("/layouts/{lid}/duplicate", status_code=201)
def duplicate_layout(lid: int, name: str | None = None, as_template: bool = False,
                     actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    src = get_or_404(db, Layout, lid, "Layout")
    lay = Layout(name=name or f"{src.name} (copy)", width=src.width, height=src.height, duration_ms=src.duration_ms,
                 document=json.loads(json.dumps(src.document)), thumbnail=src.thumbnail, is_template=as_template,
                 template_category=src.template_category if as_template else None,
                 approval_status=_initial_approval(db, actor))
    db.add(lay)
    db.flush()
    audit(db, actor, "layout.duplicate", "layout", lay.id, {"from": lid})
    db.commit()
    return ser_layout(lay)


@router.delete("/layouts/{lid}")
def delete_layout(lid: int, force: bool = False, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    lay = get_or_404(db, Layout, lid, "Layout")
    used_s = [s.name for s in db.scalars(select(Schedule).where(Schedule.layout_id == lid))]
    used_p = [p.name for p in db.scalars(select(Playlist).join(PlaylistItem).where(PlaylistItem.layout_id == lid, trash.alive(Playlist)).distinct())]
    if (used_s or used_p) and not force:
        raise HTTPException(409, detail={"message": "Layout is in use", "schedules": used_s, "playlists": used_p})
    audit(db, actor, "layout.delete", "layout", lid, {"name": lay.name})
    trash.soft_delete(lay, actor.name)
    db.commit()
    content_changed(db)
    return {"ok": True}


@router.post("/layouts/{lid}/approve")
def approve_layout(lid: int, approved: bool = True, actor: Actor = Depends(require("content.approve")),
                   db: Session = Depends(get_db)):
    lay = get_or_404(db, Layout, lid, "Layout")
    lay.approval_status = "approved" if approved else "rejected"
    audit(db, actor, "layout.approve" if approved else "layout.reject", "layout", lid)
    db.commit()
    content_changed(db)
    return ser_layout(lay, full=False)


# --------------------------------------------------------------- templates
@lru_cache(maxsize=1)
def _load_builtins() -> tuple[dict[str, Any], ...]:
    out = []
    for p in sorted(TEMPLATE_DIR.glob("*.json")):
        t = json.loads(p.read_text(encoding="utf-8"))
        t["key"] = p.stem
        t["builtin"] = True
        t.setdefault("orientation", "portrait" if t["height"] > t["width"] else "landscape")
        out.append(t)
    return tuple(out)


def builtin_templates() -> list[dict[str, Any]]:
    return [json.loads(json.dumps(t)) for t in _load_builtins()]


SUMMARY_KEYS = ("key", "name", "category", "width", "height", "description", "builtin", "duration_ms", "purpose",
                "orientation", "theme", "mood", "tags", "needs")


def _custom_templates(db: Session, full: bool) -> list[dict[str, Any]]:
    out = []
    for lay in db.scalars(select(Layout).where(Layout.is_template.is_(True), trash.alive(Layout))):
        d = {**ser_layout(lay, full=full), "key": f"layout:{lay.id}", "category": lay.template_category, "builtin": False,
             "orientation": "portrait" if lay.height > lay.width else "landscape",
             "purpose": (lay.template_category or "").lower() or None, "tags": [], "needs": []}
        if full:
            d["document"] = lay.document
        out.append(d)
    return out


@router.get("/templates")
def list_templates(full: bool = False, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    """Built-in and saved templates. Summaries by default; fetch a document with /templates/doc/{key}."""
    builtins = [t if full else {k: t.get(k) for k in SUMMARY_KEYS} for t in _load_builtins()]
    return builtins + _custom_templates(db, full)


@router.get("/templates/doc/{key}")
def get_template(key: str, response: Response, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    if key.startswith("layout:"):
        lay = get_or_404(db, Layout, int(key.split(":")[1]) if key.split(":")[1].isdigit() else 0, "Template")
        return {**ser_layout(lay), "key": key, "builtin": False}
    t = next((t for t in _load_builtins() if t["key"] == key), None)
    if t is None:
        raise HTTPException(404, "Template not found")
    response.headers["Cache-Control"] = "private, max-age=3600"
    return t


@router.get("/templates/purposes")
def template_purposes(actor: Actor = Depends(require("content.read"))):
    counts: dict[str, int] = {}
    for t in _load_builtins():
        counts[t.get("purpose") or "info"] = counts.get(t.get("purpose") or "info", 0) + 1
    return [{"key": k, "label": v["label"], "hint": v["hint"], "count": counts.get(k, 0)} for k, v in recommend.PURPOSES.items()]


@router.get("/templates/recommend")
def recommend_templates(purpose: str | None = None, orientation: str | None = None, mood: str | None = None,
                        distance_m: float = Query(3.0, gt=0, le=200), screen_in: float = Query(55.0, ge=7, le=400),
                        limit: int = Query(12, ge=1, le=60),
                        actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    if orientation not in (None, "", "landscape", "portrait"):
        raise HTTPException(422, "orientation must be landscape or portrait")
    kinds = {ds.kind for ds in db.scalars(select(DataSource))}
    if "json_url" in kinds:
        kinds.add("json")
    pool = list(_load_builtins()) + _custom_templates(db, True)
    return recommend.recommend(pool, purpose or None, orientation or None, mood or None, distance_m, screen_in, kinds, limit)


class DesignCheckIn(BaseModel):
    document: dict[str, Any]
    width: int = Field(default=1920, ge=64, le=16384)
    height: int = Field(default=1080, ge=64, le=16384)
    distance_m: float = Field(default=3.0, gt=0, le=200)
    screen_in: float = Field(default=55.0, ge=7, le=400)
    purpose: str | None = None


@router.post("/templates/design-check")
def design_check(body: DesignCheckIn, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    ids = set(db.scalars(select(DataSource.id)))
    return recommend.design_check(body.document, body.width, body.height, body.distance_m, body.screen_in, body.purpose, ids)


class FromTemplateIn(BaseModel):
    key: str
    name: str = Field(min_length=1, max_length=200)


@router.post("/templates/instantiate", status_code=201)
def instantiate_template(body: FromTemplateIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    if body.key.startswith("layout:"):
        src = get_or_404(db, Layout, int(body.key.split(":")[1]), "Template")
        tpl = {"width": src.width, "height": src.height, "document": src.document, "duration_ms": src.duration_ms}
    else:
        tpl = next((t for t in builtin_templates() if t["key"] == body.key), None)
        if tpl is None:
            raise HTTPException(404, "Template not found")
    lay = Layout(name=body.name, width=tpl["width"], height=tpl["height"], duration_ms=tpl.get("duration_ms", 15000),
                 document=json.loads(json.dumps(tpl["document"])), approval_status=_initial_approval(db, actor))
    db.add(lay)
    db.flush()
    audit(db, actor, "layout.from_template", "layout", lay.id, {"template": body.key})
    db.commit()
    return ser_layout(lay)


# ------------------------------------------------------------ data sources
class DataSourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str
    config: dict[str, Any] = {}
    refresh_seconds: int = Field(default=900, ge=30, le=86400)


MASK = "********"


def _mask(cfg: dict[str, Any] | None) -> dict[str, Any]:
    return {k: (MASK if k in SECRET_KEYS and v else v) for k, v in (cfg or {}).items()}


def _unmask(new: dict[str, Any], old: dict[str, Any] | None) -> dict[str, Any]:
    """Secrets come back from the dashboard masked; keep the stored value unless a new one is typed."""
    return {k: ((old or {}).get(k) if k in SECRET_KEYS and v == MASK else v) for k, v in new.items()}


def _ds_out(ds: DataSource, include_data: bool = False) -> dict[str, Any]:
    d = {"id": ds.id, "name": ds.name, "kind": ds.kind, "config": _mask(ds.config), "refresh_seconds": ds.refresh_seconds,
         "cached_at": ds.cached_at.isoformat() if ds.cached_at else None, "last_error": ds.last_error,
         "push_enabled": bool(ds.push_key_hash)}
    if include_data:
        d["data"] = ds.cached_data
    return d


def _validate_ds(body: DataSourceIn) -> None:
    if body.kind not in DS_KINDS:
        raise HTTPException(422, f"kind must be one of {DS_KINDS}")
    need = {"rss": ["url"], "json_url": ["url"], "google_sheet": ["url"], "weather": ["latitude", "longitude"],
            "powerbi": ["embed_url"], "ical": ["url"],
            "ms_graph": ["tenant_id", "client_id", "client_secret", "path"],
            "salesforce": ["my_domain", "client_id", "client_secret", "soql"],
            "instagram": ["access_token"], "instagram_business": ["ig_user_id", "access_token"],
            "linkedin": ["organization_id", "access_token"], "x": ["username", "bearer_token"],
            "square": ["access_token"], "shopify": ["shop", "access_token"],
            "lightspeed": ["domain_prefix", "access_token"]}.get(body.kind, [])
    if body.kind == "youtube" and not any(body.config.get(k) for k in ("channel_id", "playlist_id", "handle")):
        raise HTTPException(422, "config requires a channel_id, playlist_id or handle")
    if body.kind == "youtube" and body.config.get("handle") and not body.config.get("api_key"):
        raise HTTPException(422, "a @handle needs a YouTube API key; use the channel ID (UC…) to work without one")
    missing = [k for k in need if not body.config.get(k)]
    if missing:
        raise HTTPException(422, f"config requires: {', '.join(missing)}")


@router.get("/datasources")
def list_datasources(actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return [_ds_out(ds) for ds in db.scalars(select(DataSource).order_by(DataSource.name))]


@router.post("/datasources", status_code=201)
def create_datasource(body: DataSourceIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    _validate_ds(body)
    ds = DataSource(**body.model_dump())
    out_key = None
    if body.kind == "push":
        out_key = new_token("smp_", 24)
        ds.push_key_hash = token_hash(out_key)
        ds.cached_data = body.config.get("initial") or {}
    db.add(ds)
    db.flush()
    audit(db, actor, "datasource.create", "datasource", ds.id, {"name": ds.name, "kind": ds.kind})
    db.commit()
    return {**_ds_out(ds), **({"push_key": out_key, "push_url": f"/api/v1/integrations/push/{ds.id}"} if out_key else {})}


@router.get("/datasources/{dsid}")
def get_datasource(dsid: int, refresh: bool = False, actor: Actor = Depends(require("content.read")),
                   db: Session = Depends(get_db)):
    ds = get_or_404(db, DataSource, dsid, "Data source")
    if refresh:
        ds_refresh(db, ds, force=True)
    return _ds_out(ds, include_data=True)


@router.put("/datasources/{dsid}")
def update_datasource(dsid: int, body: DataSourceIn, actor: Actor = Depends(require("content.write")),
                      db: Session = Depends(get_db)):
    _validate_ds(body)
    ds = get_or_404(db, DataSource, dsid, "Data source")
    old = dict(ds.config or {})
    new = _unmask(body.config, old)
    if any(new.get(k) != old.get(k) for k in ("access_token", "refresh_token")):
        # A new token was entered: forget the old token's expiry and any renewal error.
        for k in TOKEN_META:
            new.pop(k, None)
    ds.name, ds.config, ds.refresh_seconds = body.name, new, body.refresh_seconds
    ds.cached_at = None
    audit(db, actor, "datasource.update", "datasource", ds.id)
    db.commit()
    content_changed(db)
    return _ds_out(ds)


@router.delete("/datasources/{dsid}")
def delete_datasource(dsid: int, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    ds = get_or_404(db, DataSource, dsid, "Data source")
    db.delete(ds)
    audit(db, actor, "datasource.delete", "datasource", dsid)
    db.commit()
    content_changed(db)
    return {"ok": True}


@router.post("/integrations/push/{dsid}")
async def push_data(dsid: int, request: Request, x_push_key: str = Header(...), db: Session = Depends(get_db)):
    """Inbound data push (e.g. car-park occupancy, task lists, Zapier/Power Automate actions).
    Authenticated with the data source's push key. Body: any JSON object."""
    if not limiter.hit(f"push:{client_ip(request)}", 120, 60):
        raise HTTPException(429, "Too many requests")
    ds = db.get(DataSource, dsid)
    if ds is None or ds.kind != "push" or not ds.push_key_hash or ds.push_key_hash != token_hash(x_push_key):
        raise HTTPException(401, "Invalid push key")
    body = await request.body()
    if len(body) > 1_000_000:
        raise HTTPException(413, "Payload too large")
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        raise HTTPException(422, "Body must be JSON")
    merge = request.query_params.get("merge") == "1"
    if merge and isinstance(ds.cached_data, dict) and isinstance(data, dict):
        data = {**ds.cached_data, **data}
    from datetime import datetime, timezone
    ds.cached_data, ds.cached_at, ds.last_error = data, datetime.now(timezone.utc), None
    db.commit()
    from ..events import hub
    from ..models import Player
    for pid in db.scalars(select(Player.id).where(Player.revoked_at.is_(None))):
        hub.notify_player(pid, {"type": "datasource_updated", "id": ds.id})
    return ds_payload(ds)


# --------------------------------------------------------------- campaigns
class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    color: str = "#4f8cff"


def _camp_out(db: Session, c: Campaign) -> dict[str, Any]:
    scheds = list(db.scalars(select(Schedule.id).where(Schedule.campaign_id == c.id)))
    return {"id": c.id, "name": c.name, "description": c.description,
            "start_date": c.start_date.isoformat() if c.start_date else None,
            "end_date": c.end_date.isoformat() if c.end_date else None, "color": c.color, "schedule_ids": scheds}


@router.get("/campaigns")
def list_campaigns(actor: Actor = Depends(require("schedules.read")), db: Session = Depends(get_db)):
    return [_camp_out(db, c) for c in db.scalars(select(Campaign).order_by(Campaign.name))]


@router.post("/campaigns", status_code=201)
def create_campaign(body: CampaignIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    c = Campaign(**body.model_dump())
    db.add(c)
    db.flush()
    audit(db, actor, "campaign.create", "campaign", c.id, {"name": c.name})
    db.commit()
    return _camp_out(db, c)


@router.put("/campaigns/{cid}")
def update_campaign(cid: int, body: CampaignIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    c = get_or_404(db, Campaign, cid, "Campaign")
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    audit(db, actor, "campaign.update", "campaign", c.id)
    db.commit()
    return _camp_out(db, c)


@router.delete("/campaigns/{cid}")
def delete_campaign(cid: int, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    c = get_or_404(db, Campaign, cid, "Campaign")
    db.delete(c)
    audit(db, actor, "campaign.delete", "campaign", cid)
    db.commit()
    return {"ok": True}
