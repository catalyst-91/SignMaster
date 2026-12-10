"""Venue Event Mode: room bookings shown on room door screens and wayfinding screens.

Times
-----
A booking holds a local date and ``HH:MM`` start and end in its site's time zone. An end at or
before the start means the booking runs past midnight into the next day. Local times are turned
into instants with ``zoneinfo``, so daylight-saving changes are handled: a start inside the
spring-forward gap moves forward to the first real minute, and in the repeated autumn hour the
first occurrence is used.

Display window
--------------
A booking appears ``show_before_min`` minutes before it starts (venue default 30) and disappears
``hide_after_min`` minutes after it ends (venue default 0). Draft and cancelled bookings never show.

Arrows
------
Route arrows are written as the person standing in front of the installed screen sees them:
``up`` means straight ahead, ``left`` means to their left. The player draws content upright for
that person whatever the panel's rotation, so an arrow is drawn unchanged when the screen's
orientation matches how it is mounted. If a screen's local orientation differs from the mounting
recorded for its location (``mounted``), the arrow is turned by the difference so it still points
the right way in the room; see ``content_arrow``.
"""
from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

ARROWS = ["up", "up_right", "right", "down_right", "down", "down_left", "left", "up_left"]  # 45° steps clockwise
VIA = ("same", "lift", "stairs")
STATUSES = ("draft", "scheduled", "cancelled")
ORIENT_DEG = {"landscape": 0, "portrait": 90, "landscape_flipped": 180, "portrait_flipped": 270}

DEFAULTS: dict[str, Any] = {
    "show_before_min": 30,
    "hide_after_min": 0,
    "default_background_id": None,
    "idle": "available",        # available | fallback
    "page_seconds": 10,
    "time_format": "24h",       # 24h | 12h
    "date_format": "d MMM",
    "available_text": "Available",
    "language": "en",
}


def settings(raw: dict[str, Any] | None) -> dict[str, Any]:
    out = dict(DEFAULTS)
    out.update({k: v for k, v in (raw or {}).items() if k in DEFAULTS})
    return out


# ------------------------------------------------------------------- times
def parse_hhmm(v: str) -> time:
    h, m = str(v).split(":")
    t = time(int(h), int(m))
    return t


def local_instant(day: date, t: time, tz: ZoneInfo) -> datetime:
    """The UTC instant for a local wall-clock time. A time inside a spring-forward gap moves to the
    first minute after the gap; in a repeated autumn hour the first occurrence is used."""
    naive = datetime.combine(day, t)
    probe = naive
    for _ in range(181):
        utc = probe.replace(tzinfo=tz, fold=0).astimezone(timezone.utc)
        if utc.astimezone(tz).replace(tzinfo=None) == probe:
            return utc
        probe += timedelta(minutes=1)
    return naive.replace(tzinfo=tz).astimezone(timezone.utc)


@dataclass(frozen=True)
class Window:
    show: datetime
    start: datetime
    end: datetime
    hide: datetime


def window(day: date, start: str, end: str, tz_name: str, show_before_min: int, hide_after_min: int) -> Window:
    tz = ZoneInfo(tz_name)
    st, et = parse_hhmm(start), parse_hhmm(end)
    s = local_instant(day, st, tz)
    e = local_instant(day + timedelta(days=1) if et <= st else day, et, tz)
    return Window(s - timedelta(minutes=max(0, show_before_min)), s, e, e + timedelta(minutes=max(0, hide_after_min)))


def booking_window(b: Any, tz_name: str, cfg: dict[str, Any]) -> Window:
    sb = b.show_before_min if b.show_before_min is not None else cfg["show_before_min"]
    ha = b.hide_after_min if b.hide_after_min is not None else cfg["hide_after_min"]
    return window(b.day, b.start_time, b.end_time, tz_name, int(sb), int(ha))


def status_at(stored: str, w: Window, now: datetime) -> str:
    """draft | cancelled | scheduled | active | ended"""
    if stored in ("draft", "cancelled"):
        return stored
    if now < w.start:
        return "scheduled"
    if now < w.end:
        return "active"
    return "ended"


def visible(stored: str, w: Window, now: datetime) -> bool:
    return stored == "scheduled" and w.show <= now < w.hide


# ------------------------------------------------------------------ arrows
def rotate_arrow(arrow: str, degrees: int) -> str:
    if arrow not in ARROWS:
        return arrow
    steps = round((degrees % 360) / 45)
    return ARROWS[(ARROWS.index(arrow) + steps) % 8]


def content_arrow(arrow: str, current: str, mounted: str | None = None) -> str:
    """The arrow to draw in content space so it points the stated way in the room.

    Content is rotated by the current orientation. When that matches the mounting, content is
    upright for the viewer and the arrow is unchanged. Otherwise the content is turned by
    (current - mounted) relative to the viewer, so the arrow is turned back by that amount."""
    m = ORIENT_DEG.get(mounted or current, 0)
    c = ORIENT_DEG.get(current, 0)
    return rotate_arrow(arrow, m - c)


def arrow_from_bearing(rel_deg: float) -> str:
    """Viewer-relative angle (0 = ahead, 90 = right) to the nearest of the eight arrows."""
    return ARROWS[int(((rel_deg % 360) + 22.5) // 45) % 8]


def suggest_route(loc: Any, room: Any, levels: dict[int, Any]) -> dict[str, Any] | None:
    """A suggested route from coordinates and levels, or None when there isn't enough data."""
    same = loc.level_id == room.level_id or loc.level_id is None or room.level_id is None
    if same:
        if None in (loc.x, loc.y, room.x, room.y, loc.facing_deg):
            return None
        bearing = math.degrees(math.atan2(room.x - loc.x, room.y - loc.y)) % 360
        forward = (loc.facing_deg + 180) % 360
        return {"arrow": arrow_from_bearing(bearing - forward), "via": "same", "target_level_id": None}
    via = "lift" if loc.accessible_only or not loc.stairs_arrow else "stairs"
    arrow = loc.lift_arrow if via == "lift" else loc.stairs_arrow
    if not arrow:
        return None
    return {"arrow": arrow, "via": via, "target_level_id": room.level_id}


def resolve_route(loc: Any, room: Any, route: Any | None, levels: dict[int, Any]) -> dict[str, Any] | None:
    """What a wayfinding screen at ``loc`` shows for ``room``: a manual route wins over a suggestion.
    A screen marked accessible-only never sends people by stairs."""
    if route is not None:
        r = {"arrow": route.arrow, "via": route.via,
             "target_level_id": route.target_level_id if route.via != "same" else None, "source": "manual"}
        if r["via"] != "same" and r["target_level_id"] is None:
            r["target_level_id"] = room.level_id
    else:
        s = suggest_route(loc, room, levels)
        if s is None:
            return None
        r = {**s, "source": "suggested"}
    if loc.accessible_only and r["via"] == "stairs":
        r["via"] = "lift"
        r["arrow"] = loc.lift_arrow or r["arrow"]
    lvl = levels.get(r["target_level_id"]) if r["target_level_id"] else None
    r["target_level"] = lvl.label if lvl else None
    return r


# --------------------------------------------------------------- selection
def door_booking(entries: list[dict[str, Any]], room_id: int, now_ms: int) -> dict[str, Any] | None:
    """The booking a room door shows now: the one in progress, else the next one inside its window.
    Back-to-back bookings hand over at the end time of the first."""
    mine = [e for e in entries if room_id in e["room_ids"] and e["show_ms"] <= now_ms < e["hide_ms"]]
    if not mine:
        return None
    running = [e for e in mine if e["start_ms"] <= now_ms < e["end_ms"]]
    if running:
        return max(running, key=lambda e: e["start_ms"])
    upcoming = [e for e in mine if e["start_ms"] > now_ms]
    if upcoming:
        return min(upcoming, key=lambda e: e["start_ms"])
    return max(mine, key=lambda e: e["end_ms"])  # in its hide-after tail


def wayfinding_entries(entries: list[dict[str, Any]], now_ms: int, rooms: dict[int, dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per (visible booking, room), sorted by start time then room name."""
    rows = []
    for e in entries:
        if not (e["show_ms"] <= now_ms < e["hide_ms"]):
            continue
        for rid in e["room_ids"]:
            room = rooms.get(rid)
            if room is None:
                continue
            rows.append({**e, "room_id": rid, "room_name": room["name"]})
    rows.sort(key=lambda r: (r["start_ms"], r["room_name"].lower(), r["client_name"].lower()))
    return rows


def paginate(n_items: int, per_page: int) -> list[tuple[int, int]]:
    """Whole entries only: pages of (start, end) indexes."""
    per_page = max(1, per_page)
    return [(i, min(i + per_page, n_items)) for i in range(0, n_items, per_page)] or [(0, 0)]


def per_page(available_px: float, row_px: float) -> int:
    return max(1, int(available_px // max(1.0, row_px)))


# --------------------------------------------------------------- conflicts
def overlaps(a: Window, b: Window) -> bool:
    return a.start < b.end and b.start < a.end


def find_conflicts(bookings: Iterable[Any], tz_for: Any, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Pairs of bookings that share a room at overlapping times (drafts and cancelled ignored)."""
    live = [b for b in bookings if b.status == "scheduled" and b.deleted_at is None]
    wins = {b.id: booking_window(b, tz_for(b), cfg) for b in live}
    out = []
    for i, a in enumerate(live):
        ra = {r.room_id for r in a.rooms}
        for b in live[i + 1:]:
            shared = ra & {r.room_id for r in b.rooms}
            if shared and overlaps(wins[a.id], wins[b.id]):
                out.append({"a": a.id, "b": b.id, "rooms": sorted(shared)})
    return out


# ------------------------------------------------------------- import/export
BOOKING_CSV = ["client_name", "title", "rooms", "date", "start", "end", "show_before_min", "hide_after_min", "status"]
ROUTE_CSV = ["location", "room", "arrow", "via", "target_level", "note"]


def read_csv(text: str) -> list[dict[str, str]]:
    return [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(io.StringIO(text))]


def write_csv(header: list[str], rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=header, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in header})
    return buf.getvalue()


def _unfold(text: str) -> list[str]:
    out: list[str] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line[:1] in (" ", "\t") and out:
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def _ics_unescape(v: str) -> str:
    return v.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def _ics_time(value: str, params: dict[str, str], tz: ZoneInfo) -> datetime | None:
    v = value.strip()
    try:
        if len(v) == 8:  # all-day
            return datetime.strptime(v, "%Y%m%d").replace(tzinfo=tz)
        if v.endswith("Z"):
            return datetime.strptime(v, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).astimezone(tz)
        naive = datetime.strptime(v, "%Y%m%dT%H%M%S")
        zone = params.get("TZID")
        try:
            z = ZoneInfo(zone) if zone else tz
        except Exception:
            z = tz
        return naive.replace(tzinfo=z).astimezone(tz)
    except ValueError:
        return None


def parse_ics(text: str, tz_name: str) -> list[dict[str, Any]]:
    """VEVENTs as booking dicts in the site's local time: uid, client_name (SUMMARY), rooms
    (LOCATION, split on , or ;), date, start, end, cancelled. Recurring events are not expanded."""
    tz = ZoneInfo(tz_name)
    events, cur = [], None
    for line in _unfold(text):
        if line == "BEGIN:VEVENT":
            cur = {}
            continue
        if line == "END:VEVENT":
            if cur is not None:
                events.append(cur)
            cur = None
            continue
        if cur is None or ":" not in line:
            continue
        head, value = line.split(":", 1)
        name, *ps = head.split(";")
        params = dict(p.split("=", 1) for p in ps if "=" in p)
        cur[name.upper()] = (value, params)
    out = []
    for ev in events:
        st = _ics_time(*ev["DTSTART"], tz) if "DTSTART" in ev else None
        en = _ics_time(*ev["DTEND"], tz) if "DTEND" in ev else None
        if st is None:
            continue
        if en is None:
            en = st + timedelta(hours=1)
        summary = _ics_unescape(ev.get("SUMMARY", ("", {}))[0]).strip() or "Booking"
        loc = _ics_unescape(ev.get("LOCATION", ("", {}))[0])
        out.append({
            "uid": ev.get("UID", ("", {}))[0].strip() or None,
            "client_name": summary[:200],
            "rooms": [r.strip() for r in loc.replace(";", ",").split(",") if r.strip()],
            "date": st.date().isoformat(), "start": st.strftime("%H:%M"), "end": en.strftime("%H:%M"),
            "cancelled": ev.get("STATUS", ("", {}))[0].strip().upper() == "CANCELLED",
        })
    return out
