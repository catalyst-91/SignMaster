"""Automatic content checks for layouts: text contrast against its background (WCAG 2.1), text and
key elements outside the safe area, text too small to read at a distance, and flashing animations
(more than three flashes a second can trigger seizures; WCAG 2.3.1)."""
from __future__ import annotations

import re
from typing import Any


def _rgb(c: str | None) -> tuple[float, float, float] | None:
    if not c or not isinstance(c, str):
        return None
    c = c.strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", c)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    m = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*[\d.]+)?\s*\)", c)
    if m:
        return tuple(int(m.group(i)) for i in (1, 2, 3))  # type: ignore[return-value]
    named = {"white": (255, 255, 255), "black": (0, 0, 0), "red": (255, 0, 0), "yellow": (255, 255, 0)}
    return named.get(c)


def luminance(rgb: tuple[float, float, float]) -> float:
    def ch(v: float) -> float:
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float | None:
    ra, rb = _rgb(a), _rgb(b)
    if not ra or not rb:
        return None
    la, lb = sorted((luminance(ra), luminance(rb)), reverse=True)
    return round((la + 0.05) / (lb + 0.05), 2)


def _inside(el: dict[str, Any], x0: float, y0: float, x1: float, y1: float) -> bool:
    return el.get("x", 0) >= x0 - 0.5 and el.get("y", 0) >= y0 - 0.5 and el.get("x", 0) + el.get("w", 0) <= x1 + 0.5 and el.get("y", 0) + el.get("h", 0) <= y1 + 0.5


def check_layout(doc: dict[str, Any], width: int, height: int, safe_pct: float = 5.0, min_text_px: float | None = None) -> list[dict[str, Any]]:
    """Findings: {"level": "error"|"warning", "element": id, "check": ..., "message": ...}."""
    out: list[dict[str, Any]] = []
    bg = (doc.get("background") or {}).get("color") or "#000000"
    sx, sy = width * safe_pct / 100, height * safe_pct / 100
    min_px = min_text_px if min_text_px is not None else round(height * 0.025)  # ~27px on 1080p
    elements = doc.get("elements") or []
    for el in elements:
        if el.get("hidden"):
            continue
        st = el.get("style") or {}
        eid, name = el.get("id"), el.get("name") or el.get("type")
        is_text = el.get("type") in ("text", "ticker", "clock", "date", "countdown", "countup", "quote", "menu")
        if is_text:
            under = _backdrop(el, elements, bg)
            ratio = contrast(st.get("color") or "#ffffff", under)
            size = float(st.get("fontSize") or st.get("font_size") or 48)
            if ratio is not None:
                need = 3.0 if size >= 48 else 4.5  # large text may be 3:1
                if ratio < need:
                    out.append({"level": "error" if ratio < 3 else "warning", "element": eid, "check": "contrast",
                                "message": f"{name}: text contrast is {ratio}:1, below {need}:1. Hard to read, especially from a distance or in sunlight."})
            if size < min_px:
                out.append({"level": "warning", "element": eid, "check": "text_size",
                            "message": f"{name}: {size:g}px text is small for a screen read from a few metres away (aim for {min_px}px or more)."})
            if not _inside(el, sx, sy, width - sx, height - sy):
                out.append({"level": "warning", "element": eid, "check": "safe_area",
                            "message": f"{name}: text runs into the outer {safe_pct:g}% of the screen, which some TVs crop."})
        anim = el.get("animation") or {}
        flashes = _flash_rate(anim, st)
        if flashes > 3:
            out.append({"level": "error", "element": eid, "check": "flashing",
                        "message": f"{name}: flashes about {flashes:g} times a second. More than 3 a second can trigger seizures."})
    return out


def _backdrop(el: dict[str, Any], elements: list[dict[str, Any]], bg: str) -> str:
    """Colour behind a text element: the topmost shape fully under it, else the layout background."""
    under = bg
    for other in elements:
        if other is el:
            break
        if other.get("type") in ("shape", "rect", "box") and not other.get("hidden"):
            ox, oy, ow, oh = other.get("x", 0), other.get("y", 0), other.get("w", 0), other.get("h", 0)
            if ox <= el.get("x", 0) and oy <= el.get("y", 0) and ox + ow >= el.get("x", 0) + el.get("w", 0) and oy + oh >= el.get("y", 0) + el.get("h", 0):
                c = (other.get("style") or {}).get("background") or (other.get("style") or {}).get("fill")
                if _rgb(c):
                    under = c
    return under


def _flash_rate(anim: dict[str, Any], style: dict[str, Any]) -> float:
    if anim.get("in") in ("flash", "blink") or style.get("blink") or anim.get("loop") in ("flash", "blink"):
        period_ms = float(anim.get("duration_ms") or style.get("blink_ms") or 1000)
        return round(1000 / max(1.0, period_ms), 1)
    return 0.0
