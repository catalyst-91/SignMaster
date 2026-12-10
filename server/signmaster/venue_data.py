"""Venue Event Mode: the database side. Builds the data that room door and wayfinding screens show,
for player manifests, the admin preview, the JSON feed and the standalone web pages.

Every consumer gets the same shape, so a screen draws the same thing wherever it runs. Times are
sent as epoch milliseconds (already converted from the venue's time zone) plus display labels, so a
player only compares numbers and keeps working offline for the days it holds.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import features, venue
from .models import (
    MediaAsset, Player, Site, VenueBackground, VenueBooking, VenueLevel, VenueLocation, VenueRoom, VenueRoute,
)
from .store import get_setting, set_setting

SETTINGS_KEY = "venue"
DAYS_AHEAD = 7  # players hold a week of bookings so they keep working through long outages


def cfg(db: Session) -> dict[str, Any]:
    return venue.settings(get_setting(db, SETTINGS_KEY))


def save_cfg(db: Session, values: dict[str, Any]) -> dict[str, Any]:
    merged = venue.settings({**cfg(db), **values})
    set_setting(db, SETTINGS_KEY, merged)
    return merged


def site_tz(db: Session, site_id: int | None) -> str:
    s = db.get(Site, site_id) if site_id else None
    return (s.timezone if s else None) or get_setting(db, "default_timezone") or "UTC"


def _ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def time_label(dt_utc: datetime, tz: str, fmt: str) -> str:
    local = dt_utc.astimezone(ZoneInfo(tz))
    if fmt == "12h":
        return local.strftime("%I:%M %p").lstrip("0").replace("AM", "am").replace("PM", "pm")
    return local.strftime("%H:%M")


def background_dict(db: Session, bg_id: int | None) -> dict[str, Any] | None:
    bg = db.get(VenueBackground, bg_id) if bg_id else None
    if not bg:
        return None
    return {"id": bg.id, "kind": bg.kind, "media_id": bg.media_id, "value": bg.value}


def booking_dict(db: Session, b: VenueBooking, c: dict[str, Any], tz: str, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    w = venue.booking_window(b, tz, c)
    return {
        "id": b.id, "site_id": b.site_id, "client_name": b.client_name, "title": b.title,
        "logo_media_id": b.logo_media_id, "background_id": b.background_id,
        "date": b.day.isoformat(), "start": b.start_time, "end": b.end_time,
        "show_before_min": b.show_before_min, "hide_after_min": b.hide_after_min,
        "status": b.status, "state": venue.status_at(b.status, w, now),
        "room_ids": sorted(r.room_id for r in b.rooms),
        "show_ms": _ms(w.show), "start_ms": _ms(w.start), "end_ms": _ms(w.end), "hide_ms": _ms(w.hide),
        "start_label": time_label(w.start, tz, c["time_format"]), "end_label": time_label(w.end, tz, c["time_format"]),
        "source": b.source, "external_id": b.external_id,
        "updated_at": b.updated_at.isoformat() if b.updated_at else None,
    }


def bookings_between(db: Session, site_id: int | None, start: date, end: date) -> list[VenueBooking]:
    q = select(VenueBooking).where(VenueBooking.deleted_at.is_(None), VenueBooking.day >= start, VenueBooking.day <= end)
    if site_id is not None:
        q = q.where(VenueBooking.site_id == site_id)
    return list(db.scalars(q.order_by(VenueBooking.day, VenueBooking.start_time)))


def screen_entries(db: Session, site_id: int, c: dict[str, Any], now: datetime, tz: str) -> list[dict[str, Any]]:
    """Bookings that can be on screen from yesterday (midnight crossings) to a week ahead."""
    today = now.astimezone(ZoneInfo(tz)).date()
    out = []
    for b in bookings_between(db, site_id, today - timedelta(days=1), today + timedelta(days=DAYS_AHEAD)):
        if b.status != "scheduled":
            continue
        d = booking_dict(db, b, c, tz, now)
        if d["hide_ms"] <= _ms(now):
            continue
        out.append(d)
    return out


def _levels(db: Session, site_id: int) -> dict[int, VenueLevel]:
    return {lv.id: lv for lv in db.scalars(select(VenueLevel).where(VenueLevel.site_id == site_id))}


def rooms_for_site(db: Session, site_id: int) -> list[VenueRoom]:
    return list(db.scalars(select(VenueRoom).where(VenueRoom.site_id == site_id, VenueRoom.deleted_at.is_(None))
                           .order_by(VenueRoom.name)))


def view(db: Session, kind: str, target_id: int, now: datetime | None = None) -> dict[str, Any] | None:
    """Everything a door or wayfinding display needs. None when the room or location is gone."""
    now = now or datetime.now(timezone.utc)
    c = cfg(db)
    if kind == "door":
        room = db.get(VenueRoom, target_id)
        if not room or room.deleted_at:
            return None
        site_id, loc = room.site_id, None
    elif kind == "wayfinding":
        loc = db.get(VenueLocation, target_id)
        if not loc:
            return None
        site_id, room = loc.site_id, None
    else:
        return None
    tz = site_tz(db, site_id)
    levels = _levels(db, site_id)
    rooms = rooms_for_site(db, site_id)
    entries = screen_entries(db, site_id, c, now, tz)
    room_map: dict[str, Any] = {}
    routes = {}
    if loc is not None:
        routes = {r.room_id: r for r in db.scalars(select(VenueRoute).where(VenueRoute.location_id == loc.id))}
    for r in rooms:
        lvl = levels.get(r.level_id) if r.level_id else None
        d: dict[str, Any] = {"id": r.id, "name": r.name, "level": lvl.label if lvl else None,
                             "background_id": r.background_id, "closed": r.closed}
        if loc is not None:
            d["route"] = venue.resolve_route(loc, r, routes.get(r.id), levels)
        room_map[str(r.id)] = d
    if loc is not None:  # a wayfinding screen lists only rooms it can direct people to
        entries = [{**e, "room_ids": [rid for rid in e["room_ids"] if str(rid) in room_map]} for e in entries]
        entries = [e for e in entries if e["room_ids"]]
    elif room is not None:
        entries = [e for e in entries if room.id in e["room_ids"]]
    bgs = {}
    for bid in {c.get("default_background_id")} | {e["background_id"] for e in entries} | {r.background_id for r in rooms}:
        bd = background_dict(db, bid)
        if bd:
            bgs[str(bid)] = bd
    lvl_here = levels.get(loc.level_id) if loc is not None and loc.level_id else None
    return {
        "kind": kind, "target_id": target_id, "timezone": tz,
        "room": {"id": room.id, "name": room.name, "background_id": room.background_id} if room is not None else None,
        "location": {"id": loc.id, "name": loc.name, "level": lvl_here.label if lvl_here else None,
                     "accessible_only": loc.accessible_only} if loc is not None else None,
        "rooms": room_map, "entries": entries, "backgrounds": bgs,
        "settings": {k: c[k] for k in ("idle", "page_seconds", "time_format", "available_text", "default_background_id", "language")},
        "generated_ms": _ms(now),
    }


def media_ids_in(v: dict[str, Any]) -> set[int]:
    ids = {e["logo_media_id"] for e in v["entries"] if e.get("logo_media_id")}
    ids |= {b["media_id"] for b in v["backgrounds"].values() if b.get("media_id")}
    return ids


def player_role(player: Player) -> dict[str, Any] | None:
    r = (player.options or {}).get("venue") or None
    if not r or r.get("role") not in ("door", "wayfinding"):
        return None
    return r


def manifest_block(db: Session, player: Player, add_media) -> dict[str, Any] | None:
    """The ``venue`` part of a player's manifest, or None when the mode is off or the player has no role."""
    if not features.is_on(db, "venue_mode"):
        return None
    role = player_role(player)
    if not role:
        return None
    target = role.get("room_id") if role["role"] == "door" else role.get("location_id")
    v = view(db, role["role"], int(target)) if target else None
    if v is None:
        return {"role": role["role"], "error": "The room or location this screen is assigned to no longer exists."}
    for mid in media_ids_in(v):
        add_media(mid)
    v.pop("generated_ms", None)  # keeps the manifest version stable between publishes
    v["role"] = role["role"]
    v["mounted"] = role.get("mounted")
    return v


def venue_changed(db: Session, actor_user_id: int | None = None) -> int:
    """Republish only the screens that show venue content, so booking changes land in seconds."""
    from .manifest import active_players, publish_player
    n = 0
    for p in active_players(db):
        if player_role(p) and publish_player(db, p, created_by=actor_user_id, note="venue change"):
            n += 1
    db.commit()
    return n


def warnings(db: Session, site_id: int | None = None) -> list[dict[str, Any]]:
    """Double-booked rooms, missing logos, rooms a wayfinding screen can't route to, and screens
    assigned to rooms or locations that don't exist."""
    c = cfg(db)
    now = datetime.now(timezone.utc)
    out: list[dict[str, Any]] = []
    sites = [db.get(Site, site_id)] if site_id else list(db.scalars(select(Site)))
    for s in [s for s in sites if s]:
        tz = s.timezone
        today = now.astimezone(ZoneInfo(tz)).date()
        upcoming = bookings_between(db, s.id, today - timedelta(days=1), today + timedelta(days=60))
        by_id = {b.id: b for b in upcoming}
        room_names = {r.id: r.name for r in db.scalars(select(VenueRoom).where(VenueRoom.site_id == s.id))}
        for cf in venue.find_conflicts(upcoming, lambda _b: tz, c):
            a, b = by_id[cf["a"]], by_id[cf["b"]]
            where = ", ".join(room_names.get(r, "?") for r in cf["rooms"])
            out.append({"kind": "double_booked", "site_id": s.id, "booking_ids": [cf["a"], cf["b"]], "room_ids": cf["rooms"],
                        "message": f"{a.client_name} and {b.client_name} are both in {where} on {a.day:%d %b} at overlapping times."})
        for b in upcoming:
            if b.status == "scheduled" and venue.booking_window(b, tz, c).hide > now:
                if not b.logo_media_id or not db.get(MediaAsset, b.logo_media_id):
                    out.append({"kind": "missing_logo", "site_id": s.id, "booking_ids": [b.id],
                                "message": f"{b.client_name} has no logo; the name is shown on its own."})
                if not b.rooms:
                    out.append({"kind": "no_room", "site_id": s.id, "booking_ids": [b.id],
                                "message": f"{b.client_name} isn't in any room."})
        levels = _levels(db, s.id)
        rooms = rooms_for_site(db, s.id)
        for loc in db.scalars(select(VenueLocation).where(VenueLocation.site_id == s.id)):
            routes = {r.room_id: r for r in db.scalars(select(VenueRoute).where(VenueRoute.location_id == loc.id))}
            missing = [r.name for r in rooms if venue.resolve_route(loc, r, routes.get(r.id), levels) is None]
            if missing:
                out.append({"kind": "no_route", "site_id": s.id, "location_id": loc.id,
                            "message": f"{loc.name} has no directions to: {', '.join(missing[:8])}"
                                       + (f" and {len(missing) - 8} more" if len(missing) > 8 else "")})
    for p in db.scalars(select(Player).where(Player.revoked_at.is_(None))):
        role = player_role(p)
        if not role:
            continue
        if role["role"] == "door":
            r = db.get(VenueRoom, role.get("room_id") or 0)
            if not r or r.deleted_at:
                out.append({"kind": "bad_assignment", "player_id": p.id, "message": f"{p.name} is assigned to a room that doesn't exist."})
        else:
            if not db.get(VenueLocation, role.get("location_id") or 0):
                out.append({"kind": "bad_assignment", "player_id": p.id, "message": f"{p.name} is assigned to a location that doesn't exist."})
    return out
