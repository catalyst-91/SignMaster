"""Shared media library."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import Actor, require
from ..events import hub
from ..jobs import enqueue
from ..manifest import content_changed
from ..media_processing import ALLOWED_EXT, classify, new_tmp_path, store_upload
from ..models import Layout, MediaAsset, MediaFolder, MediaVersion, Playlist, PlaylistItem, Schedule
from ..store import get_setting
from .common import get_or_404, ser_media

router = APIRouter(tags=["media"])
CHUNK = 1024 * 1024


async def _save_upload(file: UploadFile) -> tuple[Path, int]:
    limit = get_settings().max_upload_mb * 1024 * 1024
    tmp = new_tmp_path()
    size = 0
    with open(tmp, "wb") as out:
        while chunk := await file.read(CHUNK):
            size += len(chunk)
            if size > limit:
                out.close()
                tmp.unlink(missing_ok=True)
                raise HTTPException(413, f"File exceeds maximum upload size of {get_settings().max_upload_mb} MB")
            out.write(chunk)
    return tmp, size


def _check_quota(db: Session, incoming: int) -> None:
    quota_mb = int(get_setting(db, "storage_quota_mb") or 0)
    if quota_mb:
        used = sum(db.scalars(select(MediaAsset.size)))
        if used + incoming > quota_mb * 1024 * 1024:
            raise HTTPException(507, "Storage quota exceeded")


@router.post("/media", status_code=201)
async def upload_media(files: list[UploadFile] = File(...), folder_id: int | None = Form(None),
                       tags: str = Form(""), actor: Actor = Depends(require("media.write")),
                       db: Session = Depends(get_db)):
    """Upload one or more files. Identical content (same SHA-256) is detected and reused."""
    results = []
    require_approval = bool(get_setting(db, "require_approval"))
    for f in files:
        name = Path(f.filename or "upload.bin").name
        if Path(name).suffix.lower() not in ALLOWED_EXT:
            results.append({"name": name, "error": "Unsupported file type"})
            continue
        tmp, size = await _save_upload(f)
        try:
            _check_quota(db, size)
        except HTTPException:
            tmp.unlink(missing_ok=True)
            raise
        rel, sha, size = store_upload(tmp, name)
        dup = db.scalar(select(MediaAsset).where(MediaAsset.sha256 == sha).limit(1))
        if dup:
            results.append({**ser_media(dup), "duplicate": True})
            continue
        kind, mime = classify(name, f.content_type)
        asset = MediaAsset(name=Path(name).stem, original_name=name, kind=kind, mime=mime, path=rel, size=size,
                           sha256=sha, folder_id=folder_id, tags=[t.strip() for t in tags.split(",") if t.strip()],
                           approval_status="pending" if require_approval and not actor.can("content.approve") else "approved",
                           created_by=actor.user.id if actor.user else None)
        db.add(asset)
        db.flush()
        db.add(MediaVersion(asset_id=asset.id, version=1, path=rel, sha256=sha, size=size, original_name=name))
        enqueue(db, "process_media", {"asset_id": asset.id})
        audit(db, actor, "media.upload", "media", asset.id, {"name": name, "size": size})
        results.append({**ser_media(asset), "duplicate": False})
        hub.emit("media.uploaded", {"id": asset.id, "name": asset.name, "kind": kind})
    db.commit()
    return results


@router.get("/media")
def list_media(q: str | None = None, kind: str | None = None, folder_id: int | None = None, tag: str | None = None,
               include_expired: bool = True, actor: Actor = Depends(require("media.read")), db: Session = Depends(get_db)):
    stmt = select(MediaAsset).order_by(MediaAsset.created_at.desc())
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(MediaAsset.name.ilike(like), MediaAsset.original_name.ilike(like)))
    if kind:
        stmt = stmt.where(MediaAsset.kind == kind)
    if folder_id is not None:
        stmt = stmt.where(MediaAsset.folder_id == folder_id)
    rows = list(db.scalars(stmt))
    if tag:
        rows = [m for m in rows if tag in (m.tags or [])]
    if not include_expired:
        now = datetime.now().astimezone()
        rows = [m for m in rows if not m.expires_at or m.expires_at > now]
    return [ser_media(m) for m in rows]


def media_usage(db: Session, asset_id: int) -> dict[str, Any]:
    pls = db.scalars(select(Playlist).join(PlaylistItem, PlaylistItem.playlist_id == Playlist.id)
                     .where(PlaylistItem.media_id == asset_id).distinct())
    layouts = []
    for lay in db.scalars(select(Layout)):
        doc = lay.document or {}
        ids = {int(e.get("props", {}).get("media_id")) for e in doc.get("elements", [])
               if str(e.get("props", {}).get("media_id", "")).isdigit()}
        if (doc.get("background") or {}).get("media_id"):
            ids.add(int(doc["background"]["media_id"]))
        if asset_id in ids:
            layouts.append({"id": lay.id, "name": lay.name})
    scheds = db.scalars(select(Schedule).where(Schedule.media_id == asset_id))
    playlists = [{"id": p.id, "name": p.name} for p in pls]
    schedules = [{"id": s.id, "name": s.name, "enabled": s.enabled} for s in scheds]
    return {"playlists": playlists, "layouts": layouts, "schedules": schedules,
            "in_use": bool(playlists or layouts or schedules)}


@router.get("/media/{asset_id}")
def get_media(asset_id: int, actor: Actor = Depends(require("media.read")), db: Session = Depends(get_db)):
    m = get_or_404(db, MediaAsset, asset_id, "Media")
    versions = db.scalars(select(MediaVersion).where(MediaVersion.asset_id == m.id).order_by(MediaVersion.version.desc()))
    return {**ser_media(m), "usage": media_usage(db, m.id),
            "versions": [{"version": v.version, "sha256": v.sha256, "size": v.size, "original_name": v.original_name,
                          "created_at": v.created_at.isoformat()} for v in versions]}


class MediaPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    folder_id: int | None = None
    tags: list[str] | None = None
    expires_at: datetime | None = None
    clear_expiry: bool = False


@router.patch("/media/{asset_id}")
def update_media(asset_id: int, body: MediaPatch, actor: Actor = Depends(require("media.write")),
                 db: Session = Depends(get_db)):
    m = get_or_404(db, MediaAsset, asset_id, "Media")
    data = body.model_dump(exclude_unset=True)
    for k in ("name", "folder_id", "tags", "expires_at"):
        if k in data:
            setattr(m, k, data[k])
    if body.clear_expiry:
        m.expires_at = None
    audit(db, actor, "media.update", "media", m.id, {k: str(v) for k, v in data.items()})
    db.commit()
    content_changed(db)
    return ser_media(m)


@router.post("/media/{asset_id}/replace")
async def replace_media(asset_id: int, file: UploadFile = File(...), actor: Actor = Depends(require("media.write")),
                        db: Session = Depends(get_db)):
    """Upload a new version of an asset. All playlists/layouts/schedules using it pick up the new version."""
    m = get_or_404(db, MediaAsset, asset_id, "Media")
    name = Path(file.filename or m.original_name).name
    kind, mime = classify(name, file.content_type)
    if kind != m.kind:
        raise HTTPException(422, f"Replacement must be the same kind ({m.kind})")
    tmp, _ = await _save_upload(file)
    rel, sha, size = store_upload(tmp, name)
    m.version += 1
    m.path, m.sha256, m.size, m.mime, m.original_name = rel, sha, size, mime, name
    m.status, m.thumbnail_path = "processing", None
    m.variants.clear()
    db.add(MediaVersion(asset_id=m.id, version=m.version, path=rel, sha256=sha, size=size, original_name=name))
    enqueue(db, "process_media", {"asset_id": m.id})
    audit(db, actor, "media.replace", "media", m.id, {"version": m.version})
    db.commit()
    return ser_media(m)


@router.post("/media/{asset_id}/approve")
def approve_media(asset_id: int, approved: bool = True, actor: Actor = Depends(require("content.approve")),
                  db: Session = Depends(get_db)):
    m = get_or_404(db, MediaAsset, asset_id, "Media")
    m.approval_status = "approved" if approved else "rejected"
    m.approved_by = actor.user.id if actor.user else None
    audit(db, actor, "media.approve" if approved else "media.reject", "media", m.id)
    db.commit()
    content_changed(db)
    return ser_media(m)


@router.delete("/media/{asset_id}")
def delete_media(asset_id: int, force: bool = Query(False), actor: Actor = Depends(require("media.write")),
                 db: Session = Depends(get_db)):
    m = get_or_404(db, MediaAsset, asset_id, "Media")
    usage = media_usage(db, m.id)
    if usage["in_use"] and not force:
        raise HTTPException(409, detail={"message": "Media is in use. Pass force=true to delete anyway.", "usage": usage})
    # Physical files are kept if another asset shares the same content hash.
    others = db.scalar(select(MediaAsset.id).where(MediaAsset.sha256 == m.sha256, MediaAsset.id != m.id).limit(1))
    root = get_settings().media_path
    paths = [root / v.path for v in m.variants]
    if m.thumbnail_path:
        paths.append(root / m.thumbnail_path)
    if not others:
        paths.append(root / m.path)
    audit(db, actor, "media.delete", "media", m.id, {"name": m.name, "forced": force, "usage": usage})
    db.delete(m)
    db.commit()
    for p in paths:
        p.unlink(missing_ok=True)
    content_changed(db)
    return {"ok": True}


@router.get("/media/{asset_id}/thumbnail")
def media_thumbnail(asset_id: int, actor: Actor = Depends(require("media.read")), db: Session = Depends(get_db)):
    m = get_or_404(db, MediaAsset, asset_id, "Media")
    if not m.thumbnail_path:
        raise HTTPException(404, "No thumbnail")
    return FileResponse(get_settings().media_path / m.thumbnail_path, media_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=86400"})


@router.get("/media/{asset_id}/file")
def media_file(asset_id: int, actor: Actor = Depends(require("media.read")), db: Session = Depends(get_db)):
    m = get_or_404(db, MediaAsset, asset_id, "Media")
    path = get_settings().media_path / m.path
    if not path.exists():
        raise HTTPException(410, "File missing")
    return FileResponse(path, media_type=m.mime, headers={"Cache-Control": "private, max-age=86400"})


# ----------------------------------------------------------------- folders
class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    parent_id: int | None = None


@router.get("/media-folders")
def list_folders(actor: Actor = Depends(require("media.read")), db: Session = Depends(get_db)):
    return [{"id": f.id, "name": f.name, "parent_id": f.parent_id} for f in db.scalars(select(MediaFolder).order_by(MediaFolder.name))]


@router.post("/media-folders", status_code=201)
def create_folder(body: FolderIn, actor: Actor = Depends(require("media.write")), db: Session = Depends(get_db)):
    f = MediaFolder(name=body.name, parent_id=body.parent_id)
    db.add(f)
    db.commit()
    return {"id": f.id, "name": f.name, "parent_id": f.parent_id}


@router.delete("/media-folders/{fid}")
def delete_folder(fid: int, actor: Actor = Depends(require("media.write")), db: Session = Depends(get_db)):
    f = get_or_404(db, MediaFolder, fid, "Folder")
    db.delete(f)
    db.commit()
    return {"ok": True}
