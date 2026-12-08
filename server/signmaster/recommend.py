"""Design recommendations for Studio templates and layouts.

Two jobs:
  * recommend(): rank templates for a purpose, orientation, mood and viewing setup, and give
    sizing advice (minimum text size for the viewing distance and screen size, word budget).
  * design_check(): review a layout document against the same rules (text too small for the
    distance, low contrast, too many words, elements off the canvas, missing content).

Legibility rule used: a comfortable cap height is about 1/250 of the viewing distance for
glanceable signage (about 4 mm per metre); 1/150 (about 7 mm per metre) for text people read
while walking. Cap height is taken as 0.7 of the font size.
"""
from __future__ import annotations

import math
import re
from typing import Any

PURPOSES: dict[str, dict[str, Any]] = {
    "menu": {"label": "Menu board", "hint": "Prices, dishes and specials",
             "tips": ["Keep each screen to about 12 items; split long menus across portrait screens side by side.",
                      "Right-align prices and use one accent colour for them.",
                      "Put photos of the two or three items you most want to sell, not every item."],
             "glance_s": 20, "max_words": 140},
    "info": {"label": "Information board", "hint": "Notices, news, weather, schedules",
             "tips": ["Lead with the single most important message; group the rest in panels.",
                      "Rotate notices with a playlist rather than shrinking text to fit everything.",
                      "A clock and date make people look at the screen more often."],
             "glance_s": 10, "max_words": 80},
    "window": {"label": "Window signage", "hint": "Read from the street or across a mall",
               "tips": ["Six words or fewer for the headline: people walking past read for about 3 seconds.",
                        "Use high contrast and a bright, solid background; glare washes out dark designs.",
                        "Use a high-brightness (2,500+ nit) screen in direct sun."],
               "glance_s": 3, "max_words": 35},
    "promo": {"label": "Promotion", "hint": "Sales, products and offers",
              "tips": ["One offer per screen, with a clear price or saving.",
                       "A countdown adds urgency for limited-time offers.",
                       "End with one action: scan, ask, or buy now."],
              "glance_s": 6, "max_words": 30},
    "event": {"label": "Conference and events", "hint": "Hype screens, speakers, agendas, sponsors",
              "tips": ["Build a playlist: countdown, speaker up next, agenda, sponsors, social wall.",
                       "Use one bold display face and the event colours throughout.",
                       "Show the hashtag and Wi-Fi details on every screen in a fixed spot."],
              "glance_s": 8, "max_words": 50},
    "wayfinding": {"label": "Wayfinding", "hint": "Directions and building directories",
                   "tips": ["Set each screen's facing under Players so arrows point the right way automatically.",
                            "List six destinations or fewer per screen, nearest first.",
                            "Use the same arrow colour and names as the physical signs."],
                   "glance_s": 5, "max_words": 40},
    "room": {"label": "Meeting rooms", "hint": "Room status and bookings",
             "tips": ["Use a colour field for free or busy so it reads from down the corridor.",
                      "Connect the room's calendar (Microsoft 365, Google or iCal) so it updates itself."],
             "glance_s": 4, "max_words": 30},
    "kpi": {"label": "Data and KPIs", "hint": "Leaderboards and live numbers",
            "tips": ["Four headline numbers at most; put detail in a table below.",
                     "Label every number with what it is and the period it covers."],
            "glance_s": 10, "max_words": 60},
    "safety": {"label": "Safety", "hint": "Days without incident, PPE and procedures",
               "tips": ["Yellow on black or white on red reads best for safety information.",
                        "For live alerts use Emergency messages; they override every screen at once."],
               "glance_s": 5, "max_words": 50},
    "social": {"label": "Social wall", "hint": "Instagram, LinkedIn, X and YouTube",
               "tips": ["Connect the account under Integrations; posts refresh on their own.",
                        "Show your hashtag in large type so people know how to appear."],
               "glance_s": 10, "max_words": 60},
    "welcome": {"label": "Welcome screen", "hint": "Receptions and lobbies",
                "tips": ["Name the visitor or group when you can; it's the most-read text on the screen.",
                         "Add a guest Wi-Fi QR code."],
                "glance_s": 6, "max_words": 30},
    "ambient": {"label": "Ambient and idle", "hint": "Quotes, clocks and photos",
                "tips": ["Ambient screens work best with slow movement: long durations, gentle fades."],
                "glance_s": 5, "max_words": 30},
    "media": {"label": "Video and presentations", "hint": "YouTube, Slides, PowerPoint, full-screen media",
              "tips": ["Mute videos unless the screen has a speaker and people stay near it.",
                       "16:9 video in portrait leaves space above and below: use it for a title and a message."],
              "glance_s": 15, "max_words": 40},
}

MOODS = {"calm", "warm", "bold", "fresh", "premium", "playful", "alert"}


def _phys_height_mm(width_px: int, height_px: int, diag_in: float) -> float:
    return diag_in * 25.4 * height_px / math.hypot(width_px, height_px)


def min_font_px(distance_m: float, diag_in: float, width_px: int, height_px: int, reading: bool = False) -> int:
    """Smallest font size (in layout pixels) that stays legible at distance_m on this screen."""
    cap_mm = distance_m * 1000 / (150 if reading else 250)
    px_per_mm = height_px / _phys_height_mm(width_px, height_px, diag_in)
    return max(12, math.ceil(cap_mm * px_per_mm / 0.7))


def advice(purpose: str, orientation: str, distance_m: float, screen_in: float) -> dict[str, Any]:
    p = PURPOSES.get(purpose, PURPOSES["info"])
    w, h = (1920, 1080) if orientation != "portrait" else (1080, 1920)
    glance = min_font_px(distance_m, screen_in, w, h)
    read = min_font_px(distance_m, screen_in, w, h, reading=True)
    out = {"purpose": purpose, "label": p["label"], "tips": list(p["tips"]),
           "min_text_px": glance, "body_text_px": read, "headline_px": max(read * 2, glance * 3),
           "max_words": p["max_words"], "glance_seconds": p["glance_s"], "width": w, "height": h}
    if read > 90:
        out["tips"].insert(0, f"At {distance_m:g} m a {screen_in:g}-inch screen needs very large text "
                              f"({read}px body). Consider a bigger screen or fewer, larger messages.")
    return out


# ------------------------------------------------------------------ document analysis
_HEX = re.compile(r"^#([0-9a-f]{3}|[0-9a-f]{6})$", re.I)
TEXT_TYPES = {"text", "clock", "date", "countdown", "countup", "ticker", "rss", "weather", "datatable", "datavalue",
              "menu", "wayfinding", "calendar", "social", "quote"}
NEEDS_SOURCE = {"weather", "rss", "datatable", "datavalue", "calendar", "social", "powerbi"}
NEEDS_MEDIA = {"image", "video", "audio"}


def _rgb(c: str | None) -> tuple[float, float, float] | None:
    if not c or not isinstance(c, str):
        return None
    c = c.strip()
    if _HEX.match(c):
        h = c[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]
    m = re.match(r"rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)", c)
    if m and (m.group(4) is None or float(m.group(4)) >= 0.9):
        return tuple(float(m.group(i)) / 255 for i in (1, 2, 3))  # type: ignore[return-value]
    return None


def _lum(rgb: tuple[float, float, float]) -> float:
    def ch(v: float) -> float:
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str | None, b: str | None) -> float | None:
    ra, rb = _rgb(a), _rgb(b)
    if ra is None or rb is None:
        return None
    la, lb = sorted((_lum(ra), _lum(rb)), reverse=True)
    return round((la + 0.05) / (lb + 0.05), 2)


def _words(e: dict[str, Any]) -> int:
    p = e.get("props") or {}
    n = len(str(p.get("text") or "").split())
    for s in p.get("sections") or []:
        for it in (s or {}).get("items") or []:
            n += len(str(it.get("name", "")).split()) + len(str(it.get("description", "")).split()) + 1
    return n


def _behind(els: list[dict[str, Any]], i: int, bg: str | None) -> str | None:
    """Colour of the topmost solid shape under element i, else the layout background."""
    e = els[i]
    cx, cy = e.get("x", 0) + e.get("w", 0) / 2, e.get("y", 0) + e.get("h", 0) / 2
    for o in reversed(els[:i]):
        if o.get("hidden") or o.get("type") != "shape" or (o.get("props") or {}).get("start_hidden"):
            continue
        if o.get("x", 0) <= cx <= o.get("x", 0) + o.get("w", 0) and o.get("y", 0) <= cy <= o.get("y", 0) + o.get("h", 0):
            fill = (o.get("style") or {}).get("fill")
            if _rgb(fill):
                return fill
            if fill:      # gradient or translucent: can't judge
                return None
    return bg


def analyse(doc: dict[str, Any], width: int, height: int) -> dict[str, Any]:
    els = [e for e in doc.get("elements") or [] if isinstance(e, dict) and not e.get("hidden")]
    sizes = [((e.get("style") or {}).get("fontSize") or 0) for e in els if e.get("type") in TEXT_TYPES]
    sizes = [s for s in sizes if s]
    return {"elements": len(els), "words": sum(_words(e) for e in els),
            "min_font": min(sizes) if sizes else None, "types": sorted({e.get("type") for e in els})}


def design_check(doc: dict[str, Any], width: int, height: int, distance_m: float = 3.0, screen_in: float = 55.0,
                 purpose: str | None = None, datasources: set[int] | None = None) -> dict[str, Any]:
    """Findings for a layout, most important first. Each finding: level (error|warn|tip), element id, message."""
    findings: list[dict[str, Any]] = []
    els = [e for e in doc.get("elements") or [] if isinstance(e, dict)]
    bg = (doc.get("background") or {}).get("color")
    glance = min_font_px(distance_m, screen_in, width, height)
    p = PURPOSES.get(purpose or "", None)
    total_words = 0
    for i, e in enumerate(els):
        if e.get("hidden"):
            continue
        name = e.get("name") or e.get("type")
        st, pr = e.get("style") or {}, e.get("props") or {}
        t = e.get("type")
        x, y, w, h = e.get("x", 0), e.get("y", 0), e.get("w", 0), e.get("h", 0)
        if x >= width or y >= height or x + w <= 0 or y + h <= 0:
            findings.append({"level": "warn", "id": e.get("id"), "message": f"{name} is outside the canvas and won't be seen."})
            continue
        if t in TEXT_TYPES:
            fs = st.get("fontSize") or 0
            if fs and fs < glance:
                findings.append({"level": "warn", "id": e.get("id"),
                                 "message": f"{name}: {fs}px text is hard to read from {distance_m:g} m on a {screen_in:g}-inch screen. "
                                            f"Use at least {glance}px."})
            behind = st.get("fill") if _rgb(st.get("fill")) else _behind(els, i, bg)
            ratio = contrast(st.get("color"), behind)
            if ratio is not None and ratio < 3:
                findings.append({"level": "error" if ratio < 2 else "warn", "id": e.get("id"),
                                 "message": f"{name}: low contrast ({ratio}:1) against what's behind it. Aim for 4.5:1."})
        if t in NEEDS_SOURCE and not pr.get("datasource_id") and not pr.get("embed_url"):
            findings.append({"level": "tip", "id": e.get("id"), "message": f"{name} has no data source yet; connect one under Integrations."})
        elif t in NEEDS_SOURCE and datasources is not None and pr.get("datasource_id") not in datasources and pr.get("datasource_id"):
            findings.append({"level": "error", "id": e.get("id"), "message": f"{name} uses a data source that no longer exists."})
        if t in NEEDS_MEDIA and not pr.get("media_id"):
            findings.append({"level": "tip", "id": e.get("id"), "message": f"{name} is empty; choose a file from the media library."})
        if t == "youtube" and not pr.get("video_id"):
            findings.append({"level": "tip", "id": e.get("id"), "message": f"{name} has no video yet."})
        if t in ("slides", "office") and not pr.get("url"):
            findings.append({"level": "tip", "id": e.get("id"), "message": f"{name} has no file link yet."})
        for a in e.get("actions") or []:
            if a.get("do") in ("show", "hide", "toggle") and not a.get("target"):
                findings.append({"level": "warn", "id": e.get("id"), "message": f"{name}: a touch action has no target element."})
        total_words += _words(e)
    if p and total_words > p["max_words"]:
        findings.append({"level": "warn", "id": None,
                         "message": f"About {total_words} words on screen. For a {p['label'].lower()} aim for {p['max_words']} or fewer; "
                                    "split the rest across a playlist."})
    visible = [e for e in els if not e.get("hidden")]
    if len(visible) > 40:
        findings.append({"level": "tip", "id": None, "message": f"{len(visible)} elements: busy screens are hard to scan. Group or remove some."})
    if not visible:
        findings.append({"level": "tip", "id": None, "message": "The layout is empty. Add elements from the left panel."})
    order = {"error": 0, "warn": 1, "tip": 2}
    findings.sort(key=lambda f: order[f["level"]])
    return {"findings": findings, "min_text_px": glance, "words": total_words,
            "score": max(0, 100 - sum({"error": 20, "warn": 8, "tip": 2}[f["level"]] for f in findings))}


def recommend(templates: list[dict[str, Any]], purpose: str | None = None, orientation: str | None = None,
              mood: str | None = None, distance_m: float = 3.0, screen_in: float = 55.0,
              available_kinds: set[str] | None = None, limit: int = 12) -> dict[str, Any]:
    """Rank templates. Each result carries the reasons it scored well or poorly."""
    adv = advice(purpose or "info", orientation or "landscape", distance_m, screen_in)
    ranked = []
    for t in templates:
        score, why = 0.0, []
        t_orient = t.get("orientation") or ("portrait" if t.get("height", 0) > t.get("width", 0) else "landscape")
        if purpose:
            if t.get("purpose") == purpose:
                score += 10
            elif purpose in (t.get("tags") or []):
                score += 5
            else:
                continue
        if orientation:
            if t_orient == orientation:
                score += 5
            else:
                score -= 6
        if mood and t.get("mood"):
            if t["mood"] == mood:
                score += 3  # no reason text: the person chose this look, repeating it adds nothing
        needs = t.get("needs") or []
        if needs and available_kinds is not None:
            have = [n for n in needs if n in available_kinds]
            if have:
                score += 2
                why.append("Uses a data source you've already connected")
            else:
                score -= 1
                why.append("Needs a data source: " + ", ".join(needs))
        doc = t.get("document")
        if doc:
            a = analyse(doc, t.get("width", 1920), t.get("height", 1080))
            mf = a["min_font"]
            if mf:
                need = min_font_px(distance_m, screen_in, t.get("width", 1920), t.get("height", 1080))
                if mf >= need:
                    score += 2
                    why.append("Text is large enough for your viewing distance")
                else:
                    score -= 2
                    why.append(f"Smallest text ({mf}px) is under {need}px; enlarge it after creating")
            if a["words"] > adv["max_words"]:
                score -= 1
        ranked.append({"key": t["key"], "name": t["name"], "score": round(score, 1), "reasons": why,
                       "width": t.get("width"), "height": t.get("height"), "category": t.get("category"),
                       "purpose": t.get("purpose"), "theme": t.get("theme"), "mood": t.get("mood"), "orientation": t_orient,
                       "description": t.get("description", ""), "builtin": t.get("builtin", True)})
    ranked.sort(key=lambda r: (-r["score"], r["name"]))
    # Prefer variety: no more than two variants of the same design in the top results.
    out, seen = [], {}
    for r in ranked:
        base = r["key"].rsplit("-", 2)[0] if r["builtin"] else r["key"]
        if seen.get(base, 0) >= 2:
            continue
        seen[base] = seen.get(base, 0) + 1
        out.append(r)
        if len(out) >= limit:
            break
    return {"advice": adv, "results": out}
