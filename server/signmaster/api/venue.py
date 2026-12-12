"""Venue Event Mode API: rooms, levels, locations, routes, backgrounds, bookings, screen roles,
preview, warnings, import/export, the read-only feed and revocable display pages.

Every route except the feature toggle answers 404 while the mode is off (see features.py). Turning
the mode off keeps all of this data; it simply stops being shown or played.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import features, venue, venue_data
from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import Actor, require
from ..events import hub
from ..models import (
    MediaAsset, MediaVariant, Player, Site, VenueBackground, VenueBooking, VenueBookingRoom, VenueDisplayLink,
    VenueLevel, VenueLocation, VenueRoom, VenueRoute,
)
from ..security import new_token, token_hash
from .common import get_or_404

on = Depends(features.require_feature("venue_mode"))
router = APIRouter(prefix="/venue", tags=["venue event mode"], dependencies=[on])
public = APIRouter(include_in_schema=False)

READ, WRITE, ADMIN = "content.read", "content.write", "system.manage"
ARROW = Literal["up", "down", "left", "right", "up_left", "up_right", "down_left", "down_right"]


def _hhmm(v: str) -> str:
    try:
        venue.parse_hhmm(v)
    except Exception:
        raise ValueError("use HH:MM, for example 09:30")
    h, m = v.split(":")
    return f"{int(h):02d}:{int(m):02d}"


def _site_ok(actor: Actor, site_id: int | None) -> None:
    if not actor.can_site(site_id):
        raise HTTPException(403, "You don't have access to this site")


def _changed(db: Session, actor: Actor, event: str, data: dict[str, Any]) -> None:
    db.commit()
    venue_data.venue_changed(db, actor.id if actor.kind == "user" else None)
    hub.emit(event, data)


# ------------------------------------------------------------------ settings
class SettingsIn(BaseModel):
    show_before_min: int | None = Field(default=None, ge=0, le=24 * 60)
    hide_after_min: int | None = Field(default=None, ge=0, le=24 * 60)
    default_background_id: int | None = None
    idle: Literal["available", "fallback"] | None = None
    page_seconds: int | None = Field(default=None, ge=3, le=120)
    time_format: Literal["24h", "12h"] | None = None
    date_format: str | None = Field(default=None, max_length=20)
    available_text: str | None = Field(default=None, max_length=60)
    language: str | None = Field(default=None, max_length=10)


@router.get("/settings")
def get_venue_settings(actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    return venue_data.cfg(db)


@router.put("/settings")
def put_venue_settings(body: SettingsIn, actor: Actor = Depends(require(ADMIN)), db: Session = Depends(get_db)):
    vals = body.model_dump(exclude_unset=True)
    out = venue_data.save_cfg(db, vals)
    audit(db, actor, "venue.settings", "setting", "venue", vals)
    _changed(db, actor, "venue_changed", {"what": "settings"})
    return out


# -------------------------------------------------------------------- levels
class LevelIn(BaseModel):
    site_id: int
    label: str = Field(min_length=1, max_length=80)
    order: int = 0


def ser_level(lv: VenueLevel) -> dict[str, Any]:
    return {"id": lv.id, "site_id": lv.site_id, "label": lv.label, "order": lv.order}


@router.get("/levels")
def list_levels(site_id: int | None = None, actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    q = select(VenueLevel).order_by(VenueLevel.site_id, VenueLevel.order)
    if site_id:
        q = q.where(VenueLevel.site_id == site_id)
    return [ser_level(lv) for lv in db.scalars(q) if actor.can_site(lv.site_id)]


@router.post("/levels", status_code=201)
def create_level(body: LevelIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    _site_ok(actor, body.site_id)
    get_or_404(db, Site, body.site_id, "Site")
    lv = VenueLevel(**body.model_dump())
    db.add(lv)
    db.flush()
    audit(db, actor, "venue.level.create", "venue_level", lv.id, body.model_dump())
    _changed(db, actor, "venue_changed", {"what": "levels"})
    return ser_level(lv)


@router.put("/levels/{level_id}")
def update_level(level_id: int, body: LevelIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    lv = get_or_404(db, VenueLevel, level_id, "Level")
    _site_ok(actor, lv.site_id)
    lv.label, lv.order = body.label, body.order
    audit(db, actor, "venue.level.update", "venue_level", lv.id, body.model_dump())
    _changed(db, actor, "venue_changed", {"what": "levels"})
    return ser_level(lv)


@router.delete("/levels/{level_id}", status_code=204)
def delete_level(level_id: int, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    lv = get_or_404(db, VenueLevel, level_id, "Level")
    _site_ok(actor, lv.site_id)
    db.delete(lv)
    audit(db, actor, "venue.level.delete", "venue_level", level_id)
    _changed(db, actor, "venue_changed", {"what": "levels"})


# --------------------------------------------------------------------- rooms
class RoomIn(BaseModel):
    site_id: int
    name: str = Field(min_length=1, max_length=120)
    level_id: int | None = None
    capacity: int | None = Field(default=None, ge=0, le=100000)
    x: float | None = None
    y: float | None = None
    background_id: int | None = None
    closed: bool = False


def ser_room(r: VenueRoom) -> dict[str, Any]:
    return {"id": r.id, "site_id": r.site_id, "name": r.name, "level_id": r.level_id, "capacity": r.capacity,
            "x": r.x, "y": r.y, "background_id": r.background_id, "closed": r.closed}


@router.get("/rooms")
def list_rooms(site_id: int | None = None, actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    q = select(VenueRoom).where(VenueRoom.deleted_at.is_(None)).order_by(VenueRoom.name)
    if site_id:
        q = q.where(VenueRoom.site_id == site_id)
    return [ser_room(r) for r in db.scalars(q) if actor.can_site(r.site_id)]


def _check_level(db: Session, site_id: int, level_id: int | None) -> None:
    if level_id is not None:
        lv = db.get(VenueLevel, level_id)
        if not lv or lv.site_id != site_id:
            raise HTTPException(422, "That level isn't in this site")


@router.post("/rooms", status_code=201)
def create_room(body: RoomIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    _site_ok(actor, body.site_id)
    get_or_404(db, Site, body.site_id, "Site")
    _check_level(db, body.site_id, body.level_id)
    r = VenueRoom(**body.model_dump())
    db.add(r)
    db.flush()
    audit(db, actor, "venue.room.create", "venue_room", r.id, body.model_dump())
    _changed(db, actor, "venue_changed", {"what": "rooms"})
    return ser_room(r)


@router.put("/rooms/{room_id}")
def update_room(room_id: int, body: RoomIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    r = get_or_404(db, VenueRoom, room_id, "Room")
    _site_ok(actor, r.site_id)
    _check_level(db, r.site_id, body.level_id)
    for k, v in body.model_dump(exclude={"site_id"}).items():
        setattr(r, k, v)
    audit(db, actor, "venue.room.update", "venue_room", r.id, body.model_dump())
    _changed(db, actor, "venue_changed", {"what": "rooms"})
    return ser_room(r)


@router.delete("/rooms/{room_id}", status_code=204)
def delete_room(room_id: int, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    r = get_or_404(db, VenueRoom, room_id, "Room")
    _site_ok(actor, r.site_id)
    r.deleted_at = datetime.now(timezone.utc)  # soft delete: past bookings keep their room name
    audit(db, actor, "venue.room.delete", "venue_room", room_id)
    _changed(db, actor, "venue_changed", {"what": "rooms"})


# ----------------------------------------------------------------- locations
class LocationIn(BaseModel):
    site_id: int
    name: str = Field(min_length=1, max_length=120)
    level_id: int | None = None
    x: float | None = None
    y: float | None = None
    facing_deg: float | None = Field(default=None, ge=0, lt=360)
    lift_arrow: ARROW | None = None
    stairs_arrow: ARROW | None = None
    accessible_only: bool = False


def ser_location(loc: VenueLocation) -> dict[str, Any]:
    return {"id": loc.id, "site_id": loc.site_id, "name": loc.name, "level_id": loc.level_id, "x": loc.x, "y": loc.y,
            "facing_deg": loc.facing_deg, "lift_arrow": loc.lift_arrow, "stairs_arrow": loc.stairs_arrow,
            "accessible_only": loc.accessible_only}


@router.get("/locations")
def list_locations(site_id: int | None = None, actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    q = select(VenueLocation).order_by(VenueLocation.name)
    if site_id:
        q = q.where(VenueLocation.site_id == site_id)
    return [ser_location(x) for x in db.scalars(q) if actor.can_site(x.site_id)]


@router.post("/locations", status_code=201)
def create_location(body: LocationIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    _site_ok(actor, body.site_id)
    get_or_404(db, Site, body.site_id, "Site")
    _check_level(db, body.site_id, body.level_id)
    loc = VenueLocation(**body.model_dump())
    db.add(loc)
    db.flush()
    audit(db, actor, "venue.location.create", "venue_location", loc.id, body.model_dump())
    _changed(db, actor, "venue_changed", {"what": "locations"})
    return ser_location(loc)


@router.put("/locations/{loc_id}")
def update_location(loc_id: int, body: LocationIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    loc = get_or_404(db, VenueLocation, loc_id, "Location")
    _site_ok(actor, loc.site_id)
    _check_level(db, loc.site_id, body.level_id)
    for k, v in body.model_dump(exclude={"site_id"}).items():
        setattr(loc, k, v)
    audit(db, actor, "venue.location.update", "venue_location", loc.id, body.model_dump())
    _changed(db, actor, "venue_changed", {"what": "locations"})
    return ser_location(loc)


@router.delete("/locations/{loc_id}", status_code=204)
def delete_location(loc_id: int, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    loc = get_or_404(db, VenueLocation, loc_id, "Location")
    _site_ok(actor, loc.site_id)
    db.delete(loc)
    audit(db, actor, "venue.location.delete", "venue_location", loc_id)
    _changed(db, actor, "venue_changed", {"what": "locations"})


# -------------------------------------------------------------------- routes
class RouteIn(BaseModel):
    room_id: int
    arrow: ARROW | None = None  # None removes the manual route (the suggestion applies again)
    via: Literal["same", "lift", "stairs"] = "same"
    target_level_id: int | None = None
    note: str | None = Field(default=None, max_length=200)


def _route_table(db: Session, loc: VenueLocation) -> list[dict[str, Any]]:
    levels = {lv.id: lv for lv in db.scalars(select(VenueLevel).where(VenueLevel.site_id == loc.site_id))}
    manual = {r.room_id: r for r in db.scalars(select(VenueRoute).where(VenueRoute.location_id == loc.id))}
    rows = []
    for room in venue_data.rooms_for_site(db, loc.site_id):
        m = manual.get(room.id)
        resolved = venue.resolve_route(loc, room, m, levels)
        suggestion = venue.suggest_route(loc, room, levels)
        rows.append({"room_id": room.id, "room": room.name,
                     "room_level": levels[room.level_id].label if room.level_id in levels else None,
                     "manual": {"arrow": m.arrow, "via": m.via, "target_level_id": m.target_level_id, "note": m.note} if m else None,
                     "suggested": suggestion, "resolved": resolved})
    return rows


@router.get("/locations/{loc_id}/routes")
def get_routes(loc_id: int, actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    loc = get_or_404(db, VenueLocation, loc_id, "Location")
    _site_ok(actor, loc.site_id)
    return _route_table(db, loc)


@router.put("/locations/{loc_id}/routes")
def put_routes(loc_id: int, body: list[RouteIn], actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    loc = get_or_404(db, VenueLocation, loc_id, "Location")
    _site_ok(actor, loc.site_id)
    rooms = {r.id for r in venue_data.rooms_for_site(db, loc.site_id)}
    for r in body:
        if r.room_id not in rooms:
            raise HTTPException(422, f"Room {r.room_id} isn't in this site")
        if r.target_level_id is not None:
            _check_level(db, loc.site_id, r.target_level_id)
        row = db.scalar(select(VenueRoute).where(VenueRoute.location_id == loc.id, VenueRoute.room_id == r.room_id))
        if r.arrow is None:
            if row:
                db.delete(row)
            continue
        if row is None:
            row = VenueRoute(location_id=loc.id, room_id=r.room_id, arrow=r.arrow)
            db.add(row)
        row.arrow, row.via, row.note = r.arrow, r.via, r.note
        row.target_level_id = r.target_level_id if r.via != "same" else None
    audit(db, actor, "venue.routes.update", "venue_location", loc.id, {"rows": len(body)})
    _changed(db, actor, "venue_changed", {"what": "routes", "location_id": loc.id})
    return _route_table(db, loc)


@router.get("/routes.csv", response_class=PlainTextResponse)
def export_routes(site_id: int, actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    _site_ok(actor, site_id)
    levels = {lv.id: lv.label for lv in db.scalars(select(VenueLevel).where(VenueLevel.site_id == site_id))}
    rows = []
    for loc in db.scalars(select(VenueLocation).where(VenueLocation.site_id == site_id).order_by(VenueLocation.name)):
        for row in _route_table(db, loc):
            m = row["manual"]
            if m:
                rows.append({"location": loc.name, "room": row["room"], "arrow": m["arrow"], "via": m["via"],
                             "target_level": levels.get(m["target_level_id"]) if m["target_level_id"] else "", "note": m["note"]})
    return PlainTextResponse(venue.write_csv(venue.ROUTE_CSV, rows), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="routes.csv"'})


class CsvIn(BaseModel):
    site_id: int
    text: str = Field(max_length=2_000_000)
    format: Literal["csv", "ics"] = "csv"
    dry_run: bool = False


@router.post("/routes/import")
def import_routes(body: CsvIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    _site_ok(actor, body.site_id)
    levels = {lv.label.lower(): lv.id for lv in db.scalars(select(VenueLevel).where(VenueLevel.site_id == body.site_id))}
    rooms = {r.name.lower(): r.id for r in venue_data.rooms_for_site(db, body.site_id)}
    locs = {x.name.lower(): x.id for x in db.scalars(select(VenueLocation).where(VenueLocation.site_id == body.site_id))}
    errors, n = [], 0
    for i, row in enumerate(venue.read_csv(body.text), start=2):
        loc_id, room_id = locs.get(row.get("location", "").lower()), rooms.get(row.get("room", "").lower())
        arrow, via = row.get("arrow", "").lower(), (row.get("via") or "same").lower()
        if not loc_id or not room_id:
            errors.append(f"line {i}: unknown location or room")
            continue
        if arrow not in venue.ARROWS or via not in venue.VIA:
            errors.append(f"line {i}: arrow must be one of {', '.join(venue.ARROWS)}; via one of same, lift, stairs")
            continue
        tl = levels.get((row.get("target_level") or "").lower())
        if not body.dry_run:
            r = db.scalar(select(VenueRoute).where(VenueRoute.location_id == loc_id, VenueRoute.room_id == room_id))
            if r is None:
                r = VenueRoute(location_id=loc_id, room_id=room_id, arrow=arrow)
                db.add(r)
            r.arrow, r.via, r.target_level_id, r.note = arrow, via, tl if via != "same" else None, row.get("note") or None
        n += 1
    if not body.dry_run:
        audit(db, actor, "venue.routes.import", "site", body.site_id, {"rows": n, "errors": len(errors)})
        _changed(db, actor, "venue_changed", {"what": "routes"})
    return {"imported": n, "errors": errors}


# --------------------------------------------------------------- backgrounds
class BackgroundIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["media", "color", "gradient"]
    media_id: int | None = None
    value: str | None = Field(default=None, max_length=300)

    @field_validator("value")
    @classmethod
    def safe_css(cls, v: str | None) -> str | None:
        if v and any(ch in v for ch in ";{}<>\\") or (v and "url(" in v.lower()):
            raise ValueError("only colours and gradients are allowed")
        return v


def ser_bg(b: VenueBackground) -> dict[str, Any]:
    return {"id": b.id, "name": b.name, "kind": b.kind, "media_id": b.media_id, "value": b.value}


@router.get("/backgrounds")
def list_backgrounds(actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    return [ser_bg(b) for b in db.scalars(select(VenueBackground).order_by(VenueBackground.name))]


def _check_bg(db: Session, body: BackgroundIn) -> None:
    if body.kind == "media":
        m = db.get(MediaAsset, body.media_id or 0)
        if not m or m.kind not in ("image", "video"):
            raise HTTPException(422, "Choose an image or video from Media")
    elif not body.value:
        raise HTTPException(422, "Enter a colour or gradient")


@router.post("/backgrounds", status_code=201)
def create_background(body: BackgroundIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    _check_bg(db, body)
    b = VenueBackground(**body.model_dump())
    db.add(b)
    db.flush()
    audit(db, actor, "venue.background.create", "venue_background", b.id, body.model_dump())
    _changed(db, actor, "venue_changed", {"what": "backgrounds"})
    return ser_bg(b)


@router.put("/backgrounds/{bg_id}")
def update_background(bg_id: int, body: BackgroundIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    b = get_or_404(db, VenueBackground, bg_id, "Background")
    _check_bg(db, body)
    for k, v in body.model_dump().items():
        setattr(b, k, v)
    audit(db, actor, "venue.background.update", "venue_background", b.id, body.model_dump())
    _changed(db, actor, "venue_changed", {"what": "backgrounds"})
    return ser_bg(b)


@router.delete("/backgrounds/{bg_id}", status_code=204)
def delete_background(bg_id: int, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    b = get_or_404(db, VenueBackground, bg_id, "Background")
    db.delete(b)
    audit(db, actor, "venue.background.delete", "venue_background", bg_id)
    _changed(db, actor, "venue_changed", {"what": "backgrounds"})


# ------------------------------------------------------------------ bookings
class BookingIn(BaseModel):
    site_id: int
    client_name: str = Field(min_length=1, max_length=200)
    title: str | None = Field(default=None, max_length=200)
    logo_media_id: int | None = None
    room_ids: list[int] = Field(min_length=1, max_length=50)
    date: date
    start: str
    end: str
    show_before_min: int | None = Field(default=None, ge=0, le=24 * 60)
    hide_after_min: int | None = Field(default=None, ge=0, le=24 * 60)
    background_id: int | None = None
    status: Literal["draft", "scheduled", "cancelled"] = "scheduled"
    external_id: str | None = Field(default=None, max_length=300)

    @field_validator("start", "end")
    @classmethod
    def hhmm(cls, v: str) -> str:
        return _hhmm(v)


def _ser_booking(db: Session, b: VenueBooking) -> dict[str, Any]:
    return venue_data.booking_dict(db, b, venue_data.cfg(db), venue_data.site_tz(db, b.site_id))


def _apply_booking(db: Session, b: VenueBooking, body: BookingIn) -> None:
    rooms = {r.id for r in venue_data.rooms_for_site(db, body.site_id)}
    bad = [r for r in body.room_ids if r not in rooms]
    if bad:
        raise HTTPException(422, "One or more rooms aren't in this site")
    if body.logo_media_id is not None:
        m = db.get(MediaAsset, body.logo_media_id)
        if not m or m.kind != "image":
            raise HTTPException(422, "The logo must be an image from Media")
    if body.background_id is not None and not db.get(VenueBackground, body.background_id):
        raise HTTPException(422, "Background not found")
    b.site_id, b.client_name, b.title, b.logo_media_id = body.site_id, body.client_name.strip(), body.title, body.logo_media_id
    b.day, b.start_time, b.end_time = body.date, body.start, body.end
    b.show_before_min, b.hide_after_min, b.background_id, b.status = body.show_before_min, body.hide_after_min, body.background_id, body.status
    b.external_id = body.external_id or b.external_id
    b.rooms = [VenueBookingRoom(room_id=r) for r in dict.fromkeys(body.room_ids)]


def _conflicts_for(db: Session, b: VenueBooking) -> list[dict[str, Any]]:
    tz = venue_data.site_tz(db, b.site_id)
    from datetime import timedelta
    near = venue_data.bookings_between(db, b.site_id, b.day - timedelta(days=1), b.day + timedelta(days=1))
    pairs = venue.find_conflicts([x for x in near if x.id != b.id] + [b], lambda _x: tz, venue_data.cfg(db))
    return [p for p in pairs if b.id in (p["a"], p["b"])]


@router.get("/bookings")
def list_bookings(site_id: int | None = None, start: date | None = None, end: date | None = None,
                  actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    from datetime import timedelta
    today = date.today()
    rows = venue_data.bookings_between(db, site_id, start or today - timedelta(days=7), end or today + timedelta(days=90))
    c = venue_data.cfg(db)
    return [venue_data.booking_dict(db, b, c, venue_data.site_tz(db, b.site_id)) for b in rows if actor.can_site(b.site_id)]


@router.post("/bookings", status_code=201)
def create_booking(body: BookingIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    _site_ok(actor, body.site_id)
    get_or_404(db, Site, body.site_id, "Site")
    b = VenueBooking(source="manual", created_by=actor.name)
    _apply_booking(db, b, body)
    db.add(b)
    db.flush()
    audit(db, actor, "venue.booking.create", "venue_booking", b.id, body.model_dump(mode="json"))
    out = {**_ser_booking(db, b), "conflicts": _conflicts_for(db, b)}
    _changed(db, actor, "venue.booking.created", {"id": b.id, "site_id": b.site_id, "client_name": b.client_name})
    return out


@router.get("/bookings/{booking_id}")
def get_booking(booking_id: int, actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    b = get_or_404(db, VenueBooking, booking_id, "Booking")
    _site_ok(actor, b.site_id)
    return {**_ser_booking(db, b), "conflicts": _conflicts_for(db, b)}


@router.put("/bookings/{booking_id}")
def update_booking(booking_id: int, body: BookingIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    b = get_or_404(db, VenueBooking, booking_id, "Booking")
    if b.deleted_at:
        raise HTTPException(404, "Booking not found")
    _site_ok(actor, b.site_id)
    _site_ok(actor, body.site_id)
    _apply_booking(db, b, body)
    db.flush()
    audit(db, actor, "venue.booking.update", "venue_booking", b.id, body.model_dump(mode="json"))
    out = {**_ser_booking(db, b), "conflicts": _conflicts_for(db, b)}
    _changed(db, actor, "venue.booking.updated", {"id": b.id, "site_id": b.site_id, "client_name": b.client_name})
    return out


@router.delete("/bookings/{booking_id}", status_code=204)
def delete_booking(booking_id: int, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    b = get_or_404(db, VenueBooking, booking_id, "Booking")
    _site_ok(actor, b.site_id)
    b.deleted_at = datetime.now(timezone.utc)
    audit(db, actor, "venue.booking.delete", "venue_booking", booking_id)
    _changed(db, actor, "venue.booking.deleted", {"id": b.id, "site_id": b.site_id})


@router.get("/bookings.csv", response_class=PlainTextResponse)
def export_bookings(site_id: int, actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    _site_ok(actor, site_id)
    from datetime import timedelta
    rooms = {r.id: r.name for r in db.scalars(select(VenueRoom).where(VenueRoom.site_id == site_id))}
    rows = []
    for b in venue_data.bookings_between(db, site_id, date.today() - timedelta(days=30), date.today() + timedelta(days=365)):
        rows.append({"client_name": b.client_name, "title": b.title, "rooms": "; ".join(rooms.get(r.room_id, "?") for r in b.rooms),
                     "date": b.day.isoformat(), "start": b.start_time, "end": b.end_time,
                     "show_before_min": b.show_before_min, "hide_after_min": b.hide_after_min, "status": b.status})
    return PlainTextResponse(venue.write_csv(venue.BOOKING_CSV, rows), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="bookings.csv"'})


@router.post("/bookings/import")
def import_bookings(body: CsvIn, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    """CSV (columns as in the export) or ICS calendar files. Rooms are matched by name. ICS events
    are matched on their UID, so importing the same calendar again updates rather than duplicates."""
    _site_ok(actor, body.site_id)
    get_or_404(db, Site, body.site_id, "Site")
    rooms = {r.name.lower(): r.id for r in venue_data.rooms_for_site(db, body.site_id)}
    tz = venue_data.site_tz(db, body.site_id)
    if body.format == "ics":
        items = [{"client_name": e["client_name"], "rooms": e["rooms"], "date": e["date"], "start": e["start"], "end": e["end"],
                  "status": "cancelled" if e["cancelled"] else "scheduled", "external_id": e["uid"]} for e in venue.parse_ics(body.text, tz)]
    else:
        items = []
        for row in venue.read_csv(body.text):
            items.append({"client_name": row.get("client_name") or row.get("client") or "", "title": row.get("title") or None,
                          "rooms": [x.strip() for x in (row.get("rooms") or row.get("room") or "").replace(",", ";").split(";") if x.strip()],
                          "date": row.get("date"), "start": row.get("start"), "end": row.get("end"),
                          "show_before_min": int(row["show_before_min"]) if (row.get("show_before_min") or "").isdigit() else None,
                          "hide_after_min": int(row["hide_after_min"]) if (row.get("hide_after_min") or "").isdigit() else None,
                          "status": (row.get("status") or "scheduled").lower(), "external_id": row.get("external_id") or None})
    created = updated = 0
    errors: list[str] = []
    for i, it in enumerate(items, start=1):
        unknown = [r for r in it["rooms"] if r.lower() not in rooms]
        if unknown:
            errors.append(f"item {i} ({it.get('client_name')}): no room called {unknown[0]!r}")
            continue
        room_ids = [rooms[r.lower()] for r in it["rooms"]]
        try:
            payload = BookingIn(site_id=body.site_id, client_name=it["client_name"] or "Booking", title=it.get("title"),
                                room_ids=room_ids, date=it["date"], start=it["start"], end=it["end"],
                                show_before_min=it.get("show_before_min"), hide_after_min=it.get("hide_after_min"),
                                status=it["status"] if it["status"] in venue.STATUSES else "scheduled", external_id=it.get("external_id"))
        except Exception as exc:
            errors.append(f"item {i} ({it.get('client_name')}): {str(exc).splitlines()[0][:160]}")
            continue
        if body.dry_run:
            created += 1
            continue
        existing = None
        if payload.external_id:
            existing = db.scalar(select(VenueBooking).where(VenueBooking.site_id == body.site_id,
                                                            VenueBooking.external_id == payload.external_id,
                                                            VenueBooking.deleted_at.is_(None)))
        b = existing or VenueBooking(source=body.format, created_by=actor.name)
        payload.logo_media_id = existing.logo_media_id if existing else None
        payload.background_id = existing.background_id if existing else None
        _apply_booking(db, b, payload)
        if existing:
            updated += 1
        else:
            db.add(b)
            created += 1
    if not body.dry_run:
        db.flush()
        audit(db, actor, "venue.booking.import", "site", body.site_id, {"format": body.format, "created": created, "updated": updated})
        _changed(db, actor, "venue.booking.imported", {"site_id": body.site_id, "created": created, "updated": updated})
    return {"created": created, "updated": updated, "errors": errors}


# ------------------------------------------------------------------- screens
class ScreenRoleIn(BaseModel):
    role: Literal["door", "wayfinding", "none"]
    room_id: int | None = None
    location_id: int | None = None
    mounted: Literal["landscape", "portrait", "landscape_flipped", "portrait_flipped"] | None = None


@router.get("/screens")
def list_screens(actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    out = []
    for p in db.scalars(select(Player).where(Player.revoked_at.is_(None)).order_by(Player.name)):
        if not actor.can_site(p.site_id):
            continue
        r = venue_data.player_role(p) or {}
        out.append({"player_id": p.id, "name": p.name, "site_id": p.site_id, "orientation": p.orientation,
                    "role": r.get("role", "none"), "room_id": r.get("room_id"), "location_id": r.get("location_id"),
                    "mounted": r.get("mounted"), "local": (p.status or {}).get("local_display")})
    return out


@router.put("/screens/{player_id}")
def set_screen_role(player_id: str, body: ScreenRoleIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    _site_ok(actor, p.site_id)
    opts = dict(p.options or {})
    if body.role == "none":
        opts.pop("venue", None)
    elif body.role == "door":
        r = db.get(VenueRoom, body.room_id or 0)
        if not r or r.deleted_at:
            raise HTTPException(422, "Choose a room")
        opts["venue"] = {"role": "door", "room_id": r.id, "mounted": body.mounted}
    else:
        loc = db.get(VenueLocation, body.location_id or 0)
        if not loc:
            raise HTTPException(422, "Choose a location")
        opts["venue"] = {"role": "wayfinding", "location_id": loc.id, "mounted": body.mounted}
    p.options = opts
    audit(db, actor, "venue.screen.assign", "player", p.id, body.model_dump())
    db.commit()
    from ..manifest import publish_player
    publish_player(db, p, created_by=actor.id if actor.kind == "user" else None, note="venue role")
    db.commit()
    return {"player_id": p.id, **(opts.get("venue") or {"role": "none"})}


# ----------------------------------------------------- preview, warnings, feed
@router.get("/preview")
def preview(kind: Literal["door", "wayfinding"], target_id: int, at: datetime | None = None,
            actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    now = (at.astimezone(timezone.utc) if at and at.tzinfo else (at.replace(tzinfo=timezone.utc) if at else None))
    v = venue_data.view(db, kind, target_id, now)
    if v is None:
        raise HTTPException(404, "Room or location not found")
    return v


@router.get("/warnings")
def get_warnings(site_id: int | None = None, actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    return [w for w in venue_data.warnings(db, site_id) if actor.can_site(w.get("site_id"))]


@router.get("/feed")
def feed(site_id: int | None = None, actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    """Read-only feed for other systems (works with an API key): rooms, levels, locations, routes
    and the bookings from yesterday to 90 days ahead."""
    from datetime import timedelta
    sites = [s for s in db.scalars(select(Site)) if (site_id is None or s.id == site_id) and actor.can_site(s.id)]
    c = venue_data.cfg(db)
    out = []
    for s in sites:
        locs = list(db.scalars(select(VenueLocation).where(VenueLocation.site_id == s.id)))
        out.append({
            "site": {"id": s.id, "name": s.name, "timezone": s.timezone},
            "levels": [ser_level(lv) for lv in db.scalars(select(VenueLevel).where(VenueLevel.site_id == s.id).order_by(VenueLevel.order))],
            "rooms": [ser_room(r) for r in venue_data.rooms_for_site(db, s.id)],
            "locations": [{**ser_location(x), "routes": [{"room_id": r["room_id"], **(r["resolved"] or {})} for r in _route_table(db, x)]} for x in locs],
            "bookings": [venue_data.booking_dict(db, b, c, s.timezone)
                         for b in venue_data.bookings_between(db, s.id, date.today() - timedelta(days=1), date.today() + timedelta(days=90))],
        })
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "sites": out}


# ------------------------------------------------------------- display links
class LinkIn(BaseModel):
    kind: Literal["door", "wayfinding"]
    target_id: int
    name: str = Field(min_length=1, max_length=200)


@router.get("/links")
def list_links(actor: Actor = Depends(require(READ)), db: Session = Depends(get_db)):
    return [{"id": x.id, "kind": x.kind, "target_id": x.target_id, "name": x.name, "created_at": x.created_at.isoformat(),
             "last_used_at": x.last_used_at.isoformat() if x.last_used_at else None}
            for x in db.scalars(select(VenueDisplayLink).where(VenueDisplayLink.revoked_at.is_(None)).order_by(VenueDisplayLink.id.desc()))]


@router.post("/links", status_code=201)
def create_link(body: LinkIn, request: Request, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    if venue_data.view(db, body.kind, body.target_id) is None:
        raise HTTPException(422, "Room or location not found")
    token = new_token("vd_", 24)
    link = VenueDisplayLink(token_hash=token_hash(token), kind=body.kind, target_id=body.target_id, name=body.name, created_by=actor.name)
    db.add(link)
    db.flush()
    audit(db, actor, "venue.link.create", "venue_link", link.id, body.model_dump())
    db.commit()
    from ..store import get_setting
    base = (get_setting(db, "public_url") or "").strip().rstrip("/") or str(request.base_url).rstrip("/")
    return {"id": link.id, "url": f"{base}/venue/display/{token}", "token": token}


@router.delete("/links/{link_id}", status_code=204)
def revoke_link(link_id: int, actor: Actor = Depends(require(WRITE)), db: Session = Depends(get_db)):
    link = get_or_404(db, VenueDisplayLink, link_id, "Link")
    link.revoked_at = datetime.now(timezone.utc)
    audit(db, actor, "venue.link.revoke", "venue_link", link_id)
    db.commit()


def _link(db: Session, token: str) -> VenueDisplayLink:
    if not features.is_on(db, "venue_mode"):
        raise HTTPException(404, "Not found")
    link = db.scalar(select(VenueDisplayLink).where(VenueDisplayLink.token_hash == token_hash(token)))
    if not link or link.revoked_at:
        raise HTTPException(404, "Not found")
    return link


@public.get("/venue/display/{token}", response_class=HTMLResponse)
def display_page(token: str, db: Session = Depends(get_db)):
    _link(db, token)
    from pathlib import Path
    page = Path(__file__).resolve().parent.parent / "static" / "venue" / "index.html"
    if not page.exists():
        raise HTTPException(503, "The display page isn't built")
    return HTMLResponse(page.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                                                                   "Referrer-Policy": "no-referrer"})


@public.get("/venue/display/{token}/data.json")
def display_data(token: str, db: Session = Depends(get_db)):
    link = _link(db, token)
    v = venue_data.view(db, link.kind, link.target_id)
    if v is None:
        raise HTTPException(404, "Not found")
    now = datetime.now(timezone.utc)
    if not link.last_used_at or (now - link.last_used_at).total_seconds() > 300:
        link.last_used_at = now
        db.commit()
    v["media"] = {str(m): f"media/{m}" for m in venue_data.media_ids_in(v)}
    return v


@public.get("/venue/display/{token}/media/{media_id}")
def display_media(token: str, media_id: int, db: Session = Depends(get_db)):
    link = _link(db, token)
    v = venue_data.view(db, link.kind, link.target_id)
    if v is None or media_id not in venue_data.media_ids_in(v):
        raise HTTPException(404, "Not found")
    m = db.get(MediaAsset, media_id)
    if m is None:
        raise HTTPException(404, "Not found")
    variant = next((x for x in m.variants if x.profile == "playback"), None)
    root = get_settings().media_path
    path, mime = (root / variant.path, variant.mime) if isinstance(variant, MediaVariant) else (root / m.path, m.mime)
    if not path.exists():
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type=mime, headers={"Cache-Control": "public, max-age=86400"})


# ------------------------------------------------------------- feature toggle
features_router = APIRouter(tags=["features"])


class FlagIn(BaseModel):
    enabled: bool


@features_router.get("/system/features")
def list_features(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    return features.describe(db, actor.hidden_features)


@features_router.put("/system/features/{name}")
def put_feature(name: str, body: FlagIn, actor: Actor = Depends(require(ADMIN)), db: Session = Depends(get_db)):
    features.set_flag(db, name, body.enabled)
    audit(db, actor, "feature.toggle", "feature", name, {"enabled": body.enabled})
    db.commit()
    if name == "venue_mode":
        venue_data.venue_changed(db, actor.id if actor.kind == "user" else None)
    else:
        from ..manifest import content_changed
        content_changed(db, actor.id if actor.kind == "user" else None)
    hub.emit("features_changed", {"name": name, "enabled": body.enabled})
    return {"name": name, "enabled": body.enabled}
