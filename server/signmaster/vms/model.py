"""Manufacturer-neutral description of a message sign and what to show on it."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal

Justify = Literal["left", "centre", "right"]
SignKind = Literal["character", "line", "full"]


@dataclass(frozen=True)
class SignProfile:
    """What a sign can physically show.

    ``kind`` follows NTCIP 1203: a *character* matrix has fixed character cells, a *line* matrix has
    fixed rows of free width, and a *full* matrix is a free pixel grid. ``rows`` and ``cols`` are
    the text lines and characters per line in the sign's default font.
    """
    id: str
    name: str
    kind: SignKind
    rows: int
    cols: int
    width_px: int = 0
    height_px: int = 0
    colour: Literal["mono", "tricolour", "rgb"] = "mono"
    max_pages: int = 6
    min_page_seconds: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)


# Example profiles for common sign shapes. Real signs report their own size once a driver is
# adopted (VmsDriver.profile()), so these are starting points for previews, not a catalogue.
PROFILES: dict[str, SignProfile] = {p.id: p for p in (
    SignProfile("trailer-3x8", "Portable trailer, 3 lines × 8 characters", "character", 3, 8,
                colour="mono", max_pages=4),
    SignProfile("trailer-full-3x12", "Portable trailer, full matrix (about 3 lines × 12 characters)", "full", 3, 12,
                width_px=96, height_px=48, colour="rgb", max_pages=6),
    SignProfile("overhead-3x18", "Overhead gantry, 3 lines × 18 characters", "line", 3, 18,
                colour="mono", max_pages=3),
    SignProfile("venue-2x16", "Venue or car park board, 2 lines × 16 characters", "character", 2, 16,
                colour="tricolour", max_pages=8),
)}


@dataclass
class VmsPage:
    lines: list[str]
    justify: Justify = "centre"
    on_seconds: float = 3.0
    off_seconds: float = 0.0
    flash: bool = False


@dataclass
class VmsMessage:
    pages: list[VmsPage]
    priority: int = 128           # 1 (lowest) … 255 (highest), as in NTCIP 1203 activation
    duration_minutes: int | None = None  # None = until replaced
    beacons: bool = False

    @classmethod
    def from_dict(cls, d: dict) -> "VmsMessage":
        pages = [VmsPage(**p) for p in d.get("pages", [])]
        return cls(pages=pages, priority=int(d.get("priority", 128)),
                   duration_minutes=d.get("duration_minutes"), beacons=bool(d.get("beacons", False)))

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class FitProblem:
    page: int | None
    line: int | None
    message: str


def check_fit(msg: VmsMessage, profile: SignProfile) -> list[FitProblem]:
    """Everything that stops ``msg`` showing as written on ``profile``. Empty list = it fits."""
    out: list[FitProblem] = []
    if not msg.pages:
        out.append(FitProblem(None, None, "The message has no pages"))
    if len(msg.pages) > profile.max_pages:
        out.append(FitProblem(None, None, f"{len(msg.pages)} pages, the sign shows at most {profile.max_pages}"))
    if not 1 <= msg.priority <= 255:
        out.append(FitProblem(None, None, "Priority must be between 1 and 255"))
    for pi, page in enumerate(msg.pages, 1):
        if len(page.lines) > profile.rows:
            out.append(FitProblem(pi, None, f"{len(page.lines)} lines, the sign has {profile.rows}"))
        if page.on_seconds < profile.min_page_seconds and len(msg.pages) > 1:
            out.append(FitProblem(pi, None, f"Shown for {page.on_seconds:g} s, at least {profile.min_page_seconds:g} s is needed"))
        for li, text in enumerate(page.lines, 1):
            if len(text) > profile.cols:
                out.append(FitProblem(pi, li, f"\"{text}\" is {len(text)} characters, the line holds {profile.cols}"))
            if profile.kind == "character" and any(ord(c) > 126 for c in text):
                out.append(FitProblem(pi, li, "Character-matrix signs only show plain ASCII letters, digits and punctuation"))
    return out


__all__ = ["SignProfile", "VmsPage", "VmsMessage", "FitProblem", "PROFILES", "check_fit"]
