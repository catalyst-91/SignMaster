"""PDFs and presentations: turn each page or slide into an image players can show.

PDF pages are rasterised with pdftoppm (poppler). PowerPoint and OpenDocument presentations are
first converted to PDF with LibreOffice running headless, then rasterised the same way.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from .config import get_settings

log = logging.getLogger("signmaster.documents")

PDF_EXT = {".pdf"}
SLIDES_EXT = {".ppt", ".pptx", ".pptm", ".pps", ".ppsx", ".odp"}
DOCUMENT_EXT = PDF_EXT | SLIDES_EXT
MAX_PAGES = 200


class DocumentError(Exception):
    """A document couldn't be turned into pages. The message is shown to the person uploading."""


def _soffice() -> str | None:
    s = get_settings()
    for name in ("soffice", "libreoffice"):
        found = s.tool(name)
        if found:
            return found
    candidates = []
    if sys.platform == "win32":
        candidates = [Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
                      Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe")]
    elif sys.platform == "darwin":
        candidates = [Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")]
    return next((str(p) for p in candidates if p.exists()), None)


def _poppler(name: str) -> str | None:
    """A poppler tool on PATH or next to the server, or in the poppler folder the Windows installer adds."""
    found = get_settings().tool(name) or shutil.which(name)
    if found or sys.platform != "win32":
        return found
    folder = Path(sys.executable).parent / "poppler"
    return next((str(p) for p in folder.rglob(f"{name}.exe")), None) if folder.is_dir() else None


def _pdftoppm() -> str | None:
    return _poppler("pdftoppm")


def tools_available() -> dict[str, bool]:
    return {"pdf": _pdftoppm() is not None, "slides": _soffice() is not None and _pdftoppm() is not None}


def _work_dir() -> Path:
    d = get_settings().data_dir / "tmp" / f"doc-{uuid.uuid4().hex}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _page_size(pdf: Path) -> tuple[float, float] | None:
    """Width and height of the first page in points, from pdfinfo, or None."""
    tool = _poppler("pdfinfo")
    if not tool:
        return None
    try:
        out = subprocess.run([tool, str(pdf)], check=True, capture_output=True, timeout=60).stdout.decode("utf-8", "replace")
    except (subprocess.SubprocessError, OSError):
        return None
    for line in out.splitlines():
        if line.startswith("Page size:"):
            parts = line.split(":", 1)[1].split()
            try:
                w, h = float(parts[0]), float(parts[2])
            except (IndexError, ValueError):
                return None
            rot = next((ln for ln in out.splitlines() if ln.startswith("Page rot:")), "")
            if rot.split(":")[-1].strip() in ("90", "270"):
                w, h = h, w
            return (w, h) if w > 0 and h > 0 else None
    return None


def pdf_to_pngs(pdf: Path, long_edge: int = 1920, max_pages: int = MAX_PAGES, out_dir: Path | None = None) -> list[Path]:
    """Rasterise PDF pages. Returns [] when poppler is missing or the file can't be read."""
    tool = _pdftoppm()
    if not tool:
        return []
    prefix = (out_dir or _work_dir()) / "page"
    size = ["-scale-to", str(long_edge)]
    page = _page_size(pdf)
    if page:  # give both sides exactly, so a 16:9 slide comes out 1920x1080 rather than 1920x1081
        w, h = page
        x, y = (long_edge, round(long_edge * h / w)) if w >= h else (round(long_edge * w / h), long_edge)
        size = ["-scale-to-x", str(x), "-scale-to-y", str(y)]
    try:
        subprocess.run([tool, "-png", *size, "-l", str(max_pages), str(pdf), str(prefix)],
                       check=True, capture_output=True, timeout=600)
    except (subprocess.SubprocessError, OSError) as exc:
        log.warning("pdftoppm failed for %s: %s", pdf, exc)
        return []
    # pdftoppm pads page numbers to the width of the page count, so sort numerically.
    return sorted(prefix.parent.glob(prefix.name + "-*.png"), key=lambda p: int(p.stem.rsplit("-", 1)[1]))


def slides_to_pdf(src: Path, ext: str, out_dir: Path) -> Path:
    """Convert a presentation to PDF with LibreOffice. Raises DocumentError."""
    exe = _soffice()
    if not exe:
        raise DocumentError("PowerPoint files need LibreOffice on the server. Install LibreOffice, "
                            "or save the presentation as a PDF and upload that instead.")
    # LibreOffice picks the import filter from the extension, so give the file its real one.
    named = out_dir / f"slides{ext}"
    shutil.copyfile(src, named)
    # A private profile lets several conversions run at once and never touches a desktop profile.
    profile = (out_dir / "lo-profile").resolve().as_uri()
    cmd = [exe, f"-env:UserInstallation={profile}", "--headless", "--norestore", "--nolockcheck",
           "--convert-to", "pdf", "--outdir", str(out_dir), str(named)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=600)
    except subprocess.TimeoutExpired as exc:
        raise DocumentError("The presentation took too long to convert. Try saving it as a PDF and uploading that.") from exc
    except (subprocess.SubprocessError, OSError) as exc:
        log.warning("LibreOffice failed for %s: %s", src, exc)
        raise DocumentError("LibreOffice couldn't open this presentation. Check it opens in PowerPoint, "
                            "or save it as a PDF and upload that.") from exc
    pdf = out_dir / "slides.pdf"
    if not pdf.exists():
        raise DocumentError("LibreOffice couldn't open this presentation. Check it opens in PowerPoint, "
                            "or save it as a PDF and upload that.")
    return pdf


def to_page_images(src: Path, ext: str, long_edge: int = 1920) -> tuple[list[Path], Path]:
    """Turn a PDF or presentation into one PNG per page or slide.

    Returns (pngs, work_dir); the caller deletes work_dir once the PNGs are stored. Raises DocumentError.
    """
    ext = ext.lower()
    if ext not in DOCUMENT_EXT:
        raise DocumentError("Not a PDF or presentation")
    work = _work_dir()
    try:
        if not _pdftoppm():
            raise DocumentError("PDFs and presentations need poppler (pdftoppm) on the server to turn pages into images.")
        pdf = slides_to_pdf(src, ext, work) if ext in SLIDES_EXT else src
        pngs = pdf_to_pngs(pdf, long_edge, out_dir=work)
        if not pngs:
            raise DocumentError("No pages could be read from this file. It may be damaged or password protected.")
        return pngs, work
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise
