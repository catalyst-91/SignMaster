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
from ..models import Layout, MediaAsset, MediaFolder, MediaVersion, Playlist, PlaylistItem, Schedule  # noqa: F401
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


def ingest_file(db: Session, actor: Actor, tmp: Path, name: str, content_type: str | None, folder_id: int | None,
                tags: list[str], require_approval: bool) -> tuple[MediaAsset, bool]:
    """Store an uploaded temp file content-addressed and create (or reuse) its asset. Returns (asset, duplicate)."""
    rel, sha, size = store_upload(tmp, name)
    dup = db.scalar(select(MediaAsset).where(MediaAsset.sha256 == sha).limit(1))
    if dup:
        return dup, True
    kind, mime = classify(name, content_type)
    asset = MediaAsset(name=Path(name).stem, original_name=name, kind=kind, mime=mime, path=rel, size=size,
                       sha256=sha, folder_id=folder_id, tags=tags,
                       approval_status="pending" if require_approval and not actor.can("content.approve") else "approved",
                       created_by=actor.user.id if actor.user else None)
    db.add(asset)
    db.flush()
    db.add(MediaVersion(asset_id=asset.id, version=1, path=rel, sha256=sha, size=size, original_name=name))
    enqueue(db, "process_media", {"asset_id": asset.id})
    audit(db, actor, "media.upload", "media", asset.id, {"name": name, "size": size})
    hub.emit("media.uploaded", {"id": asset.id, "name": asset.name, "kind": kind})
    return asset, False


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
        asset, dup = ingest_file(db, actor, tmp, name, f.content_type, folder_id,
                                 [t.strip() for t in tags.split(",") if t.strip()], require_approval)
        results.append({**ser_media(asset), "duplicate": dup})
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
def media_file(asset_id: int, variant: str | None = None, actor: Actor = Depends(require("media.read")),
               db: Session = Depends(get_db)):
    """Original file, or a processed variant (for example ``variant=playback``) for dashboard previews."""
    m = get_or_404(db, MediaAsset, asset_id, "Media")
    v = next((x for x in m.variants if x.profile == variant), None) if variant else None
    if v is not None:
        vp = get_settings().media_path / v.path
        if vp.exists():
            return FileResponse(vp, media_type=v.mime, headers={"Cache-Control": "private, max-age=86400"})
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


# ---------------------------------------------------------------- design import (Canva and similar exports)
def _image_size(path: Path) -> tuple[int, int] | None:
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:
        return None


def _pdf_to_pngs(pdf: Path, long_edge: int = 1920, max_pages: int = 50) -> list[Path]:
    """Rasterise PDF pages with pdftoppm (poppler). Returns [] when poppler is unavailable."""
    import shutil
    import subprocess
    tool = get_settings().tool("pdftoppm") or shutil.which("pdftoppm")
    if not tool:
        return []
    prefix = new_tmp_path()
    try:
        subprocess.run([tool, "-png", "-scale-to", str(long_edge), "-l", str(max_pages), str(pdf), str(prefix)],
                       check=True, capture_output=True, timeout=300)
    except (subprocess.SubprocessError, OSError):
        return []
    return sorted(prefix.parent.glob(prefix.name + "-*.png"))


@router.post("/import/design", status_code=201)
async def import_design(file: UploadFile = File(...), name: str = Form(""), make_playlist: bool = Form(True),
                        page_seconds: int = Form(10), actor: Actor = Depends(require("content.write")),
                        db: Session = Depends(get_db)):
    """Import a design exported from Canva (or any editor) as PNG, JPEG, SVG, PDF or MP4.
    Each page becomes a full-bleed Studio layout; multi-page designs also get a playlist."""
    fname = Path(file.filename or "design").name
    ext = Path(fname).suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".svg", ".pdf", ".mp4", ".webp"}:
        raise HTTPException(422, "Export the design as PNG, JPEG, SVG, PDF or MP4")
    tmp, size = await _save_upload(file)
    _check_quota(db, size)
    base = name or Path(fname).stem
    pages: list[tuple[Path, str]] = []
    if ext == ".pdf":
        pngs = _pdf_to_pngs(tmp)
        if not pngs:
            tmp.unlink(missing_ok=True)
            raise HTTPException(422, "PDF import needs poppler (pdftoppm) on the server. Export the design as PNG or MP4 instead.")
        tmp.unlink(missing_ok=True)
        pages = [(p, f"{base} page {i + 1}.png") for i, p in enumerate(pngs)]
    else:
        pages = [(tmp, fname)]
    require_approval = bool(get_setting(db, "require_approval"))
    layouts = []
    for i, (path, pname) in enumerate(pages):
        dims = _image_size(path) if ext != ".mp4" and ext != ".svg" else None
        asset, _ = ingest_file(db, actor, path, pname, None, None, ["imported"], require_approval)
        w, h = dims or (asset.width or 1920, asset.height or 1080)
        scale = 1920 / max(w, h)
        W, H = max(64, round(w * scale)), max(64, round(h * scale))
        el_type = "video" if asset.kind == "video" else "image"
        doc = {"version": 1, "background": {"color": "#000000"}, "elements": [{
            "id": "imported", "type": el_type, "name": pname, "x": 0, "y": 0, "w": W, "h": H, "rotation": 0, "opacity": 1,
            "locked": True, "hidden": False, "style": {}, "props": {"media_id": asset.id, "fit": "contain"},
            "animation": {"in": "none", "out": "none"}, "timeline": {"start_ms": 0, "end_ms": None}}]}
        lay = Layout(name=base if len(pages) == 1 else f"{base} page {i + 1}", width=W, height=H,
                     duration_ms=max(1, page_seconds) * 1000, document=doc,
                     approval_status="pending" if require_approval and not actor.can("content.approve") else "approved")
        db.add(lay)
        db.flush()
        layouts.append(lay)
    playlist_id = None
    if make_playlist and len(layouts) > 1:
        pl = Playlist(name=base, approval_status=layouts[0].approval_status)
        db.add(pl)
        db.flush()
        for i, lay in enumerate(layouts):
            db.add(PlaylistItem(playlist_id=pl.id, position=i, item_type="layout", layout_id=lay.id,
                                duration_ms=lay.duration_ms, transition="fade", fit="contain"))
        playlist_id = pl.id
    audit(db, actor, "design.import", "layout", layouts[0].id if layouts else None, {"file": fname, "pages": len(layouts)})
    db.commit()
    content_changed(db)
    return {"layout_ids": [lay.id for lay in layouts], "playlist_id": playlist_id, "pages": len(layouts)}


_COLOR = r"^#[0-9a-fA-F]{6}$"


@router.get("/tools/qr")
def qr_tool(data: str = Query(..., min_length=1, max_length=2000), fmt: str = Query("svg", pattern="^(svg|png)$"),
            dark: str = Query("#000000", pattern=_COLOR), light: str = Query("#ffffff", pattern=_COLOR),
            error: str = Query("m", pattern="^[lmqhLMQH]$"), scale: int = Query(10, ge=1, le=40), border: int = Query(2, ge=0, le=10),
            download: bool = False, actor: Actor = Depends(require("content.read"))):
    """QR code generator: SVG or PNG, custom colours and error correction."""
    import io

    import segno
    from fastapi.responses import Response
    try:
        qr = segno.make(data, error=error.lower())
    except Exception as exc:  # data too long for a QR code at this error level
        raise HTTPException(422, f"Cannot encode this text as a QR code: {exc}")
    buf = io.BytesIO()
    if fmt == "png":
        qr.save(buf, kind="png", scale=scale, border=border, dark=dark, light=light)
        media_type = "image/png"
    else:
        qr.save(buf, kind="svg", scale=scale, border=border, dark=dark, light=light, xmldecl=False)
        media_type = "image/svg+xml"
        size = qr.symbol_size(scale=scale, border=border)
        svg = buf.getvalue().replace(b"<svg ", f'<svg viewBox="0 0 {size[0]} {size[1]}" '.encode(), 1)
        buf = io.BytesIO(svg)
    headers = {"Content-Disposition": f'attachment; filename="qr-code.{fmt}"'} if download else {}
    return Response(buf.getvalue(), media_type=media_type, headers=headers)


@router.get("/tools/qr.svg")
def qr_preview(data: str = Query("", max_length=2000), actor: Actor = Depends(require("content.read"))):
    """QR code preview for the Studio (players receive the same SVG in their manifest)."""
    from fastapi.responses import Response
    from ..manifest import _qr_svg
    return Response(_qr_svg(data), media_type="image/svg+xml")
