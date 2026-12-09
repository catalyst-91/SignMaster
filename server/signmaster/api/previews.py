"""Preview links: a private, expiring link that plays one layout without signing in.

Send it to whoever needs to check a design (a manager, a client); they can say it looks good or ask
for changes, and that comes back to the Studio. Only a hash of the link is stored.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..datasources import payload as ds_payload
from ..db import get_db
from ..deps import Actor, client_ip, require
from ..events import hub
from ..manifest import _Collector
from ..models import DataSource, Layout, MediaAsset, PreviewLink
from ..ratelimit import limiter
from ..security import new_token, token_hash
from ..store import get_setting
from .common import get_or_404, iso

router = APIRouter(tags=["previews"])
MAX_FEEDBACK = 50


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _ser(link: PreviewLink) -> dict[str, Any]:
    state = "revoked" if link.revoked_at else ("expired" if _aware(link.expires_at) <= _now() else "active")
    return {"id": link.id, "layout_id": link.layout_id, "note": link.note, "created_by": link.created_by,
            "created_at": iso(link.created_at), "expires_at": iso(link.expires_at), "state": state,
            "views": link.views, "last_viewed_at": iso(link.last_viewed_at), "feedback": link.feedback or []}


class LinkIn(BaseModel):
    days: int = Field(7, ge=1, le=30)
    note: str | None = Field(None, max_length=200)


@router.post("/layouts/{lid}/preview-links", status_code=201)
def create_link(lid: int, body: LinkIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    lay = get_or_404(db, Layout, lid, "Layout")
    token = new_token("pv_", 24)
    link = PreviewLink(token_hash=token_hash(token), layout_id=lay.id, note=(body.note or "").strip() or None,
                       created_by=actor.name, expires_at=_now() + timedelta(days=body.days), feedback=[])
    db.add(link)
    db.flush()
    audit(db, actor, "preview_link.create", "layout", lay.id, {"link": link.id, "days": body.days, "note": link.note})
    db.commit()
    # The token is only ever returned here.
    return {**_ser(link), "token": token, "path": f"/preview/{token}"}


@router.get("/layouts/{lid}/preview-links")
def list_links(lid: int, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    get_or_404(db, Layout, lid, "Layout")
    rows = db.scalars(select(PreviewLink).where(PreviewLink.layout_id == lid).order_by(PreviewLink.created_at.desc()))
    return [_ser(r) for r in rows]


@router.delete("/preview-links/{link_id}")
def revoke_link(link_id: int, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    link = get_or_404(db, PreviewLink, link_id, "Preview link")
    if not link.revoked_at:
        link.revoked_at = _now()
        audit(db, actor, "preview_link.revoke", "layout", link.layout_id, {"link": link.id})
        db.commit()
    return _ser(link)


# ------------------------------------------------------------------ public (no sign-in)
def _open(db: Session, token: str, request: Request) -> PreviewLink:
    if not limiter.hit(f"preview:{client_ip(request)}", 120, 60):
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")
    link = db.scalar(select(PreviewLink).where(PreviewLink.token_hash == token_hash(token)))
    if link is None or link.revoked_at:
        raise HTTPException(404, "This preview link isn't valid. Ask for a new one.")
    if _aware(link.expires_at) <= _now():
        raise HTTPException(410, "This preview link has expired. Ask for a new one.")
    lay = db.get(Layout, link.layout_id)
    if lay is None or lay.deleted_at is not None:
        raise HTTPException(404, "This design has been deleted.")
    return link


def _collect(db: Session, link: PreviewLink) -> _Collector:
    col = _Collector(db, require_approval=False)  # it's being previewed so it can be approved
    col.add_layout(link.layout_id)
    return col


@router.get("/preview/{token}")
def open_preview(token: str, request: Request, db: Session = Depends(get_db)):
    link = _open(db, token, request)
    col = _collect(db, link)
    lay = col.layouts.get(link.layout_id)
    if lay is None:
        raise HTTPException(409, "This design can't be shown right now. " + "; ".join(col.warnings[:3]))
    media = {str(k): {**v, "url": f"/api/v1/preview/{token}/media/{k}"} for k, v in col.media.items()}
    data = {}
    for ds_id in col.datasources:
        ds = db.get(DataSource, ds_id)
        if ds is not None:
            data[str(ds_id)] = ds_payload(ds)["data"]
    link.views = (link.views or 0) + 1
    link.last_viewed_at = _now()
    db.commit()
    return {"layout": lay, "layouts": {str(k): v for k, v in col.layouts.items()},
            "playlists": {str(k): v for k, v in col.playlists.items()}, "media": media,
            "datasources": {str(k): v for k, v in col.datasources.items()}, "data": data,
            "timezone": get_setting(db, "default_timezone") or "UTC",
            "expires_at": iso(link.expires_at), "feedback": link.feedback or [],
            "approval_status": db.get(Layout, link.layout_id).approval_status}


@router.get("/preview/{token}/media/{media_id}")
def preview_media(token: str, media_id: int, request: Request, db: Session = Depends(get_db)):
    link = _open(db, token, request)
    col = _collect(db, link)
    if media_id not in col.media:
        raise HTTPException(404, "Not part of this design")
    m = db.get(MediaAsset, media_id)
    root = get_settings().media_path
    v = next((x for x in m.variants if x.profile == "playback"), None)
    path, mime = (root / v.path, v.mime) if v is not None and (root / v.path).exists() else (root / m.path, m.mime)
    if not path.exists():
        raise HTTPException(410, "File missing")
    return FileResponse(path, media_type=mime, headers={"Cache-Control": "private, max-age=3600"})


class FeedbackIn(BaseModel):
    verdict: str = Field(pattern="^(approve|changes)$")
    name: str = Field(min_length=1, max_length=80)
    comment: str = Field("", max_length=1000)


@router.post("/preview/{token}/feedback")
def leave_feedback(token: str, body: FeedbackIn, request: Request, db: Session = Depends(get_db)):
    link = _open(db, token, request)
    if not limiter.hit(f"preview-fb:{link.id}", 20, 3600):
        raise HTTPException(429, "That's a lot of feedback for one link. Try again later.")
    entry = {"verdict": body.verdict, "name": body.name.strip(), "comment": body.comment.strip(), "at": _now().isoformat()}
    link.feedback = ([*(link.feedback or []), entry])[-MAX_FEEDBACK:]
    lay = db.get(Layout, link.layout_id)
    audit(db, None, "preview_link.feedback", "layout", link.layout_id, {"link": link.id, **entry})
    db.commit()
    hub.emit("preview_feedback", {"layout_id": lay.id, "layout": lay.name, **entry})
    return {"ok": True, "feedback": link.feedback}
