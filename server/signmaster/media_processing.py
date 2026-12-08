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

from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from .config import get_settings
from .models import MediaAsset, MediaVariant

log = logging.getLogger("signmaster.media")

Image.MAX_IMAGE_PIXELS = 300_000_000  # allow large (e.g. 16K) source images, still bounded

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mpg", ".mpeg", ".ts", ".wmv"}
AUDIO_EXT = {".mp3", ".aac", ".m4a", ".wav", ".ogg"}
ALLOWED_EXT = IMAGE_EXT | VIDEO_EXT | AUDIO_EXT | {".pdf", ".html", ".htm", ".zip"}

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
    elif ext in VIDEO_EXT:
        kind = "video"
    elif ext in AUDIO_EXT:
        kind = "audio"
    elif ext == ".pdf":
        kind, mime = "pdf", "application/pdf"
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
                    im = ImageOps.exif_transpose(im)
                    asset.width, asset.height = im.size
                    asset.meta = {**(asset.meta or {}), "format": im.format, "mode": im.mode}
                thumb = deriv / f"thumb_v{asset.version}.jpg"
                if make_image_thumbnail(src, thumb):
                    asset.thumbnail_path = thumb.relative_to(_media_root()).as_posix()
                if max(asset.width or 0, asset.height or 0) > MAX_IMAGE_EDGE or src.suffix.lower() in (".bmp", ".webp"):
                    ext = ".png" if src.suffix.lower() in (".png", ".gif", ".webp") else ".jpg"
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
