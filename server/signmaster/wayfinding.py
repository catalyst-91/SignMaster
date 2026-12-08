"""Wayfinding: turns site destinations + a screen's position and facing into on-screen arrows.

Coordinates are a north-up site plan in metres (x grows east, y grows north). A screen stores the
compass direction its front faces (``facing_deg``: 0 = north, 90 = east). A person reading the
screen faces the opposite way, so "straight ahead" for them is ``facing_deg + 180``. Each
destination gets an arrow angle relative to the viewer: 0 = ahead (up arrow), 90 = right,
180 = behind, 270 = left. Destinations may give a fixed ``bearing_deg`` instead of coordinates,
and a screen may override the arrow for a destination when the walking route is not a straight line.
"""
from __future__ import annotations

import math
from typing import Any

ARROWS = [(22.5, "ahead"), (67.5, "ahead-right"), (112.5, "right"), (157.5, "behind-right"),
          (202.5, "behind"), (247.5, "behind-left"), (292.5, "left"), (337.5, "ahead-left"), (360.1, "ahead")]


def direction_word(angle: float) -> str:
    a = angle % 360
    for limit, word in ARROWS:
        if a < limit:
            return word
    return "ahead"


def bearing(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.degrees(math.atan2(x2 - x1, y2 - y1)) % 360


def compute(site_options: dict[str, Any] | None, screen: dict[str, Any] | None) -> dict[str, Any] | None:
    screen = screen or {}
    if not screen.get("enabled"):
        return None
    wf = (site_options or {}).get("wayfinding") or {}
    dests = wf.get("destinations") or []
    facing = float(screen.get("facing_deg") or 0)
    forward = (facing + 180) % 360
    sx, sy = screen.get("x"), screen.get("y")
    floor = screen.get("floor")
    overrides = screen.get("overrides") or {}
    out = []
    for d in dests:
        name = str(d.get("name") or "").strip()
        if not name or d.get("hidden"):
            continue
        dist = None
        if name in overrides:
            angle = float(overrides[name]) % 360
        elif d.get("bearing_deg") is not None:
            angle = (float(d["bearing_deg"]) - forward) % 360
        elif sx is not None and sy is not None and d.get("x") is not None and d.get("y") is not None:
            angle = (bearing(float(sx), float(sy), float(d["x"]), float(d["y"])) - forward) % 360
            dist = round(math.hypot(float(d["x"]) - float(sx), float(d["y"]) - float(sy)))
        else:
            continue
        item: dict[str, Any] = {"name": name, "angle": round(angle, 1), "direction": direction_word(angle),
                                "icon": d.get("icon") or "", "note": d.get("note") or "", "distance_m": dist,
                                "floor": d.get("floor"), "category": d.get("category") or ""}
        dfloor = d.get("floor")
        if floor is not None and dfloor is not None and str(dfloor) != str(floor):
            try:
                item["level_change"] = "up" if float(dfloor) > float(floor) else "down"
            except ValueError:
                item["level_change"] = "change"
        out.append(item)
    order = wf.get("sort") or "distance"
    if order == "name":
        out.sort(key=lambda i: i["name"].lower())
    elif order == "distance":
        out.sort(key=lambda i: (i["distance_m"] is None, i["distance_m"] or 0, i["name"].lower()))
    return {"facing_deg": facing, "floor": floor, "here_label": screen.get("label") or wf.get("here_label") or "You are here",
            "destinations": out}
