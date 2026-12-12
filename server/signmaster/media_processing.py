"""Media ingestion: hashing, metadata extraction, thumbnails and device-compatible derivatives."""
from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, ImageSequence
from sqlalchemy.orm import Session

from .config import get_settings
from .documents import PDF_EXT, SLIDES_EXT
from .models import MediaAsset, MediaVariant

log = logging.getLogger("signmaster.media")

Image.MAX_IMAGE_PIXELS = 300_000_000  # allow large (e.g. 16K) source images, still bounded

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mpg", ".mpeg", ".ts", ".wmv"}
AUDIO_EXT = {".mp3", ".aac", ".m4a", ".wav", ".ogg"}
ALLOWED_EXT = IMAGE_EXT | VIDEO_EXT | AUDIO_EXT | PDF_EXT | SLIDES_EXT | {".html", ".htm", ".zip"}
SLIDES_MIME = {
    ".ppt": "application/vnd.ms-powerpoint", ".pps": "application/vnd.ms-powerpoint",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".pptm": "application/vnd.ms-powerpoint.presentation.macroEnabled.12",
    ".ppsx": "application/vnd.openxmlformats-officedocument.presentationml.slideshow",
    ".odp": "application/vnd.oasis.opendocument.presentation",
}

# Codecs broadly hardware-decodable on signage players (BrightSign, Tizen, webOS, Android, Chromium).
SAFE_VIDEO_CODECS = {"h264"}
SAFE_CONTAINERS = {"mp4", "mov", "m4v"}
MAX_IMAGE_EDGE = 3840


def classify(filename: str, mime: str | None = None) -> tuple[str, str]:
    ext = Path(filename).suffix.lower()
    mime = mime or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    if ext in IMAGE_EXT:
        kind = "image"
        if ext == ".svg":
            mime = "image/svg+xml"
        elif ext == ".webp":
            mime = "image/webp"  # not in every platform's mimetypes table (older Windows Pythons)
    elif ext in VIDEO_EXT:
        kind = "video"
    elif ext in AUDIO_EXT:
        kind = "audio"
    elif ext == ".pdf":
        kind, mime = "pdf", "application/pdf"
    elif ext in SLIDES_EXT:
        kind, mime = "presentation", SLIDES_MIME[ext]
    elif ext in (".html", ".htm", ".zip"):
        kind = "html"
    else:
        kind = "other"
    return kind, mime


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def storage_path_for(sha: str, ext: str) -> str:
    """Content-addressed relative path: originals/ab/abcdef....ext"""
    return f"originals/{sha[:2]}/{sha}{ext.lower()}"


def ffprobe(path: Path) -> dict[str, Any] | None:
    exe = get_settings().tool("ffprobe")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                             capture_output=True, timeout=120, check=True)
        return json.loads(out.stdout)
    except Exception as exc:  # pragma: no cover - depends on file
        log.warning("ffprobe failed for %s: %s", path, exc)
        return None


def probe_video(path: Path) -> dict[str, Any]:
    info = ffprobe(path)
    if not info:
        return {}
    vstream = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    astream = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    fmt = info.get("format", {})
    dur = fmt.get("duration") or (vstream or {}).get("duration")
    result: dict[str, Any] = {
        "container": fmt.get("format_name"),
        "bit_rate": int(fmt["bit_rate"]) if fmt.get("bit_rate") else None,
        "duration_ms": int(float(dur) * 1000) if dur else None,
    }
    if vstream:
        rate = vstream.get("avg_frame_rate", "0/1")
        try:
            num, den = rate.split("/")
            fps = round(float(num) / float(den), 3) if float(den) else None
        except Exception:
            fps = None
        result.update({
            "video_codec": vstream.get("codec_name"), "profile": vstream.get("profile"),
            "width": vstream.get("width"), "height": vstream.get("height"), "fps": fps,
            "pix_fmt": vstream.get("pix_fmt"),
            "rotation": int((vstream.get("tags") or {}).get("rotate", 0) or 0),
        })
    if astream:
        result["audio_codec"] = astream.get("codec_name")
    return result


def needs_transcode(codecs: dict[str, Any]) -> bool:
    container = (codecs.get("container") or "")
    if codecs.get("video_codec") not in SAFE_VIDEO_CODECS:
        return True
    if not any(c in container for c in SAFE_CONTAINERS):
        return True
    if codecs.get("pix_fmt") not in (None, "yuv420p", "yuvj420p"):
        return True
    if (codecs.get("width") or 0) > 3840 or (codecs.get("height") or 0) > 2160:
        return True
    if codecs.get("audio_codec") not in (None, "aac", "mp3"):
        return True
    return False


def _media_root() -> Path:
    return get_settings().media_path


def _abs(rel: str) -> Path:
    return _media_root() / rel


def make_image_thumbnail(src: Path, dest: Path, size: int = 480) -> tuple[int, int] | None:
    try:
        with Image.open(src) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((size, size))
            if im.mode not in ("RGB", "L"):
                bg = Image.new("RGB", im.size, (20, 20, 24))
                im = im.convert("RGBA")
                bg.paste(im, mask=im.split()[-1])
                im = bg
            dest.parent.mkdir(parents=True, exist_ok=True)
            im.save(dest, "JPEG", quality=82)
            return im.size
    except Exception as exc:
        log.warning("thumbnail failed: %s", exc)
        return None


def make_video_thumbnail(src: Path, dest: Path, at_seconds: float = 1.0) -> bool:
    exe = get_settings().tool("ffmpeg")
    if not exe:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run([exe, "-y", "-v", "error", "-ss", str(at_seconds), "-i", str(src), "-frames:v", "1",
                        "-vf", "scale=480:-2", str(dest)], capture_output=True, timeout=120, check=True)
        return dest.exists()
    except Exception:
        try:
            subprocess.run([exe, "-y", "-v", "error", "-i", str(src), "-frames:v", "1", "-vf", "scale=480:-2",
                            str(dest)], capture_output=True, timeout=120, check=True)
            return dest.exists()
        except Exception as exc:  # pragma: no cover
            log.warning("video thumbnail failed: %s", exc)
            return False


def transcode_h264(src: Path, dest: Path, max_w: int = 1920, max_h: int = 1080) -> bool:
    """Create an H.264/AAC MP4 (yuv420p, faststart) - the most broadly compatible signage profile."""
    exe = get_settings().tool("ffmpeg")
    if not exe:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part.mp4")
    vf = f"scale='min({max_w},iw)':'min({max_h},ih)':force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2"
    cmd = [exe, "-y", "-v", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264",
           "-preset", "medium", "-crf", "20", "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p",
           "-vf", vf, "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(tmp)]
    try:
        subprocess.run(cmd, capture_output=True, timeout=6 * 3600, check=True)
        tmp.replace(dest)
        return True
    except Exception as exc:
        log.error("transcode failed for %s: %s", src, exc)
        tmp.unlink(missing_ok=True)
        return False


def resize_image(src: Path, dest: Path, max_edge: int = MAX_IMAGE_EDGE) -> tuple[int, int] | None:
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if im.mode in ("RGBA", "LA", "P"):
            im.save(dest, "PNG", optimize=True)
        else:
            im.convert("RGB").save(dest, "JPEG", quality=90)
        return im.size


def _has_alpha(im: Image.Image) -> bool:
    return im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info)


def resize_webp(src: Path, dest: Path, max_edge: int = MAX_IMAGE_EDGE) -> tuple[int, int]:
    """A smaller still WebP for an oversized WebP, keeping transparency."""
    with Image.open(src) as im:
        im = ImageOps.exif_transpose(im)
        im.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, "WEBP", quality=90, method=4)
        return im.size


def webp_fallback(src: Path, dest_base: Path, animated: bool, max_edge: int = MAX_IMAGE_EDGE) -> tuple[Path, str, tuple[int, int]]:
    """A copy of a WebP for players that can't decode WebP: an animated GIF for animations, a PNG when
    the image has transparency, otherwise a JPEG. Returns (path, mime, size)."""
    dest_base.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        if animated:
            frames, durations = [], []
            for frame in ImageSequence.Iterator(im):
                f = frame.convert("RGBA")
                f.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
                frames.append(f)
                durations.append(int(frame.info.get("duration") or 100))
            out = dest_base.with_suffix(".gif")
            frames[0].save(out, "GIF", save_all=True, append_images=frames[1:], duration=durations,
                           loop=int(im.info.get("loop", 0)), disposal=2)
            return out, "image/gif", frames[0].size
        im = ImageOps.exif_transpose(im)
        im.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        if _has_alpha(im):
            out = dest_base.with_suffix(".png")
            im.convert("RGBA").save(out, "PNG", optimize=True)
            return out, "image/png", im.size
        out = dest_base.with_suffix(".jpg")
        im.convert("RGB").save(out, "JPEG", quality=92)
        return out, "image/jpeg", im.size


def _add_variant(db: Session, asset: MediaAsset, profile: str, path: Path, mime: str,
                 size_wh: tuple[int | None, int | None] = (None, None)) -> MediaVariant:
    for v in list(asset.variants):
        if v.profile == profile:
            asset.variants.remove(v)
    rel = path.relative_to(_media_root()).as_posix()
    var = MediaVariant(asset_id=asset.id, profile=profile, path=rel, mime=mime, width=size_wh[0],
                       height=size_wh[1], size=path.stat().st_size, sha256=sha256_file(path))
    asset.variants.append(var)
    return var


def process_asset(db: Session, asset: MediaAsset) -> None:
    """Extract metadata, build thumbnail and (if required) a device-compatible playback variant."""
    src = _abs(asset.path)
    deriv = _media_root() / "derived" / str(asset.id)
    try:
        if asset.kind == "image":
            if src.suffix.lower() == ".svg":
                asset.meta = {**(asset.meta or {}), "vector": True}
            else:
                with Image.open(src) as im:
                    fmt, mode = im.format, im.mode
                    animated = bool(getattr(im, "is_animated", False)) and getattr(im, "n_frames", 1) > 1
                    im = ImageOps.exif_transpose(im)
                    asset.width, asset.height = im.size
                asset.meta = {**(asset.meta or {}), "format": fmt, "mode": mode, "animated": animated}
                thumb = deriv / f"thumb_v{asset.version}.jpg"
                if make_image_thumbnail(src, thumb):
                    asset.thumbnail_path = thumb.relative_to(_media_root()).as_posix()
                for v in [v for v in asset.variants if v.profile in ("playback", "compat")]:
                    asset.variants.remove(v)  # rebuilt below; a replaced file may need different copies
                too_big = max(asset.width or 0, asset.height or 0) > MAX_IMAGE_EDGE
                if src.suffix.lower() == ".webp":
                    # WebP is played as WebP wherever the player can decode it (every current player
                    # can); the "compat" copy is only sent to players that say they can't.
                    if too_big and not animated:
                        out = deriv / f"playback_v{asset.version}.webp"
                        _add_variant(db, asset, "playback", out, "image/webp", resize_webp(src, out))
                    out, mime, wh = webp_fallback(src, deriv / f"compat_v{asset.version}", animated)
                    _add_variant(db, asset, "compat", out, mime, wh)
                elif too_big or src.suffix.lower() == ".bmp":
                    ext = ".png" if src.suffix.lower() in (".png", ".gif") else ".jpg"
                    out = deriv / f"playback_v{asset.version}{ext}"
                    wh = resize_image(src, out)
                    _add_variant(db, asset, "playback", out, "image/png" if ext == ".png" else "image/jpeg", wh or (None, None))
        elif asset.kind == "video":
            codecs = probe_video(src)
            asset.codecs = codecs
            asset.width, asset.height = codecs.get("width"), codecs.get("height")
            asset.duration_ms = codecs.get("duration_ms")
            thumb = deriv / f"thumb_v{asset.version}.jpg"
            at = min(1.0, (asset.duration_ms or 2000) / 2000)
            if make_video_thumbnail(src, thumb, at):
                asset.thumbnail_path = thumb.relative_to(_media_root()).as_posix()
            if codecs and needs_transcode(codecs):
                out = deriv / f"playback_v{asset.version}.mp4"
                max_w, max_h = (3840, 2160) if (codecs.get("width") or 0) > 1920 else (1920, 1080)
                if transcode_h264(src, out, max_w, max_h):
                    p = probe_video(out)
                    _add_variant(db, asset, "playback", out, "video/mp4", (p.get("width"), p.get("height")))
                    asset.meta = {**(asset.meta or {}), "transcoded": True}
                else:
                    asset.meta = {**(asset.meta or {}), "transcode_failed": True}
            elif not codecs:
                asset.meta = {**(asset.meta or {}), "probe_unavailable": True}
        elif asset.kind == "audio":
            codecs = probe_video(src)
            asset.codecs = codecs
            asset.duration_ms = codecs.get("duration_ms")
        elif asset.kind in ("pdf", "presentation"):
            from .documents import DocumentError
            try:
                process_document(db, asset, src, deriv)
            except DocumentError as exc:
                asset.status, asset.error = "error", str(exc)
                return
        asset.status = "ready"
        asset.error = None
    except Exception as exc:
        log.exception("processing failed for asset %s", asset.id)
        asset.status = "error"
        asset.error = str(exc)[:1000]


def store_upload(tmp_file: Path, original_name: str) -> tuple[str, str, int]:
    """Move a completed upload into content-addressed storage. Returns (rel_path, sha256, size)."""
    sha = sha256_file(tmp_file)
    rel = storage_path_for(sha, Path(original_name).suffix or ".bin")
    dest = _abs(rel)
    size = tmp_file.stat().st_size
    if dest.exists():
        tmp_file.unlink(missing_ok=True)
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp_file), dest)
    return rel, sha, size


def new_tmp_path() -> Path:
    p = get_settings().data_dir / "tmp" / f"upload-{uuid.uuid4().hex}"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _new_page_asset(db: Session, parent: MediaAsset, png: Path, name: str) -> MediaAsset:
    rel, sha, size = store_upload(png, name + ".png")
    from . import trash
    from sqlalchemy import select
    existing = db.scalar(select(MediaAsset).where(MediaAsset.sha256 == sha, trash.alive(MediaAsset)).limit(1))
    if existing is not None:
        return existing  # the same page uploaded before (or in another deck): store it once
    from .models import MediaVersion
    page = MediaAsset(name=name, original_name=name + ".png", kind="image", mime="image/png", path=rel, size=size,
                      sha256=sha, folder_id=parent.folder_id, tags=list(parent.tags or []),
                      approval_status=parent.approval_status, created_by=parent.created_by)
    db.add(page)
    db.flush()
    db.add(MediaVersion(asset_id=page.id, version=1, path=rel, sha256=sha, size=size, original_name=page.original_name))
    process_asset(db, page)
    return page


def process_document(db: Session, asset: MediaAsset, src: Path, deriv: Path) -> None:
    """Turn a PDF or presentation into one image per page and, unless turned off, a playlist of them.
    Uploading a new version refreshes the same playlist. Raises DocumentError."""
    from .documents import to_page_images
    from .models import Playlist, PlaylistItem

    opts = dict((asset.meta or {}).get("document") or {})
    seconds = max(1, int(opts.get("page_seconds") or 10))
    pngs, work = to_page_images(src, src.suffix)
    try:
        word = "slide" if asset.kind == "presentation" else "page"
        pages = [_new_page_asset(db, asset, png, f"{asset.name} {word} {i + 1}") for i, png in enumerate(pngs)]
    finally:
        shutil.rmtree(work, ignore_errors=True)
    first = pages[0]
    asset.width, asset.height = first.width, first.height
    if first.thumbnail_path:
        thumb = deriv / f"thumb_v{asset.version}.jpg"
        thumb.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_abs(first.thumbnail_path), thumb)
        asset.thumbnail_path = thumb.relative_to(_media_root()).as_posix()
    playlist_id = (asset.meta or {}).get("playlist_id")
    if opts.get("make_playlist", True):
        pl = db.get(Playlist, playlist_id) if playlist_id else None
        if pl is None or pl.deleted_at is not None:
            pl = Playlist(name=asset.name, approval_status=asset.approval_status)
            db.add(pl)
            db.flush()
        else:
            for it in list(pl.items):
                db.delete(it)
            db.flush()
        for i, page in enumerate(pages):
            db.add(PlaylistItem(playlist_id=pl.id, position=i, item_type="media", media_id=page.id,
                                duration_ms=seconds * 1000, transition="fade", fit="contain"))
        playlist_id = pl.id
    asset.meta = {**(asset.meta or {}), "pages": len(pages), "page_ids": [p.id for p in pages],
                  "playlist_id": playlist_id}
