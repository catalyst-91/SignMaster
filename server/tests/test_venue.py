"""Venue Event Mode: time logic, routes, arrows, pagination, flag isolation, API, import, feed."""
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

from conftest import dev, login_as, make_user, pair_player, upload_png, ADMIN
from signmaster import venue

UTC = timezone.utc


# ------------------------------------------------------------------ time logic
def test_window_defaults_and_midnight_crossing():
    w = venue.window(date(2026, 6, 1), "22:00", "01:30", "Australia/Brisbane", 30, 0)
    assert w.start == datetime(2026, 6, 1, 12, 0, tzinfo=UTC)          # 22:00 +10
    assert w.end == datetime(2026, 6, 1, 15, 30, tzinfo=UTC)           # 01:30 next day
    assert w.show == w.start - timedelta(minutes=30) and w.hide == w.end
    same = venue.window(date(2026, 6, 1), "09:00", "09:00", "Australia/Brisbane", 0, 0)
    assert same.end - same.start == timedelta(hours=24)  # equal times mean a full day


def test_daylight_saving_spring_forward_and_autumn():
    tz = "Australia/Sydney"  # clocks go 02:00 -> 03:00 on 4 Oct 2026; 03:00 -> 02:00 on 5 Apr 2026
    gap = venue.window(date(2026, 10, 4), "02:30", "04:00", tz, 0, 0)
    assert gap.start.astimezone(ZoneInfo(tz)).strftime("%H:%M") == "03:00"  # moved to the first real minute
    assert gap.end - gap.start == timedelta(hours=1)
    across = venue.window(date(2026, 10, 3), "23:00", "05:00", tz, 0, 0)
    assert across.end - across.start == timedelta(hours=5)  # one hour lost overnight
    fall = venue.window(date(2026, 4, 5), "01:00", "04:00", tz, 0, 0)
    assert fall.end - fall.start == timedelta(hours=4)  # one hour repeated
    rep = venue.window(date(2026, 4, 5), "02:30", "03:30", tz, 0, 0)
    assert rep.start.astimezone(ZoneInfo(tz)).utcoffset() == timedelta(hours=11)  # first 02:30


def test_status_and_visibility():
    w = venue.window(date(2026, 6, 1), "10:00", "11:00", "UTC", 30, 15)
    at = lambda h, m: datetime(2026, 6, 1, h, m, tzinfo=UTC)
    assert venue.status_at("scheduled", w, at(9, 0)) == "scheduled"
    assert venue.status_at("scheduled", w, at(10, 30)) == "active"
    assert venue.status_at("scheduled", w, at(11, 0)) == "ended"
    assert venue.status_at("cancelled", w, at(10, 30)) == "cancelled"
    assert not venue.visible("scheduled", w, at(9, 29)) and venue.visible("scheduled", w, at(9, 30))
    assert venue.visible("scheduled", w, at(11, 14)) and not venue.visible("scheduled", w, at(11, 15))
    assert not venue.visible("draft", w, at(10, 30))


def _e(id, rooms, s, e, show=None, hide=None, name="C"):
    return {"id": id, "room_ids": rooms, "start_ms": s, "end_ms": e, "show_ms": show if show is not None else s - 10,
            "hide_ms": hide if hide is not None else e, "client_name": name}


def test_door_back_to_back_and_multi_room():
    a, b = _e(1, [1, 2], 100, 200), _e(2, [1], 200, 300, show=150)
    assert venue.door_booking([a, b], 1, 160)["id"] == 1  # running one wins over the next one's early window
    assert venue.door_booking([a, b], 1, 200)["id"] == 2  # hands over exactly at the end time
    assert venue.door_booking([a, b], 2, 150)["id"] == 1  # same booking on its second room
    assert venue.door_booking([a, b], 2, 250) is None
    assert venue.door_booking([a, b], 1, 95)["id"] == 1   # inside the display window before start


def test_wayfinding_rows_sorted_and_paginated():
    rooms = {1: {"name": "Banksia"}, 2: {"name": "Acacia"}}
    rows = venue.wayfinding_entries([_e(1, [1, 2], 100, 200, name="Zed"), _e(2, [1], 50, 80, name="Amy")], 60, rooms)
    assert [(r["id"], r["room_name"]) for r in rows] == [(2, "Banksia")]
    rows = venue.wayfinding_entries([_e(1, [1, 2], 100, 200), _e(2, [1], 95, 300)], 96, rooms)
    assert [(r["id"], r["room_name"]) for r in rows] == [(2, "Banksia"), (1, "Acacia"), (1, "Banksia")]
    for n in range(0, 23):
        for per in range(1, 7):
            pages = venue.paginate(n, per)
            covered = [i for s, e in pages for i in range(s, e)]
            assert covered == list(range(n))
            assert all(e - s <= per for s, e in pages)  # never more than fit, never a split entry
    assert venue.per_page(1000, 240) == 4 and venue.per_page(100, 240) == 1


# ---------------------------------------------------------------- routes/arrows
def test_route_resolution_same_lift_stairs_accessible():
    levels = {1: NS(label="Ground"), 2: NS(label="Level 2")}
    loc = NS(level_id=1, x=0, y=0, facing_deg=180, lift_arrow="left", stairs_arrow="right", accessible_only=False)
    east = NS(level_id=1, x=10, y=0)   # screen faces south, so the viewer faces north: east is to their right
    up = NS(level_id=2, x=0, y=10)
    r = venue.resolve_route(loc, east, None, levels)
    assert r["via"] == "same" and r["arrow"] == "right" and r["source"] == "suggested" and r["target_level"] is None
    r = venue.resolve_route(loc, up, None, levels)
    assert r["via"] == "stairs" and r["arrow"] == "right" and r["target_level"] == "Level 2"
    manual = NS(arrow="up_left", via="lift", target_level_id=None)
    r = venue.resolve_route(loc, up, manual, levels)
    assert (r["arrow"], r["via"], r["target_level"], r["source"]) == ("up_left", "lift", "Level 2", "manual")
    acc = NS(**{**loc.__dict__, "accessible_only": True})
    r = venue.resolve_route(acc, up, NS(arrow="down", via="stairs", target_level_id=2), levels)
    assert (r["via"], r["arrow"]) == ("lift", "left")  # accessible screens never send people by stairs
    assert venue.resolve_route(NS(level_id=1, x=None, y=None, facing_deg=None, lift_arrow=None, stairs_arrow=None,
                                  accessible_only=False), east, None, levels) is None


def test_arrows_every_orientation_combination():
    for mounted in venue.ORIENT_DEG:
        for arrow in venue.ARROWS:
            assert venue.content_arrow(arrow, mounted, mounted) == arrow  # upright content: unchanged
            for current in venue.ORIENT_DEG:
                drawn = venue.content_arrow(arrow, current, mounted)
                # drawn arrow turned by the content rotation relative to the mounting = the stated arrow
                back = venue.rotate_arrow(drawn, venue.ORIENT_DEG[current] - venue.ORIENT_DEG[mounted])
                assert back == arrow
    assert venue.rotate_arrow("up", 90) == "right" and venue.rotate_arrow("up_left", 180) == "down_right"
    assert venue.content_arrow("left", "landscape_flipped", "landscape") == "right"


def test_ics_parse_with_timezones_and_cancellations():
    ics = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:abc-1\r\nSUMMARY:Acme\\, Inc board\r\nLOCATION:Banksia\\, Acacia\r\n"
           "DTSTART;TZID=Australia/Brisbane:20260601T090000\r\nDTEND;TZID=Australia/Brisbane:20260601T103000\r\nEND:VEVENT\r\n"
           "BEGIN:VEVENT\r\nUID:abc-2\r\nSUMMARY:Lunch\r\nLOCATION:Acacia\r\nDTSTART:20260601T020000Z\r\nDTEND:20260601T030000Z\r\n"
           "STATUS:CANCELLED\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    ev = venue.parse_ics(ics, "Australia/Brisbane")
    assert ev[0] == {"uid": "abc-1", "client_name": "Acme, Inc board", "rooms": ["Banksia", "Acacia"], "date": "2026-06-01",
                     "start": "09:00", "end": "10:30", "cancelled": False}
    assert (ev[1]["start"], ev[1]["end"], ev[1]["cancelled"]) == ("12:00", "13:00", True)


# --------------------------------------------------------------------- API
def _enable(c):
    assert c.put("/api/v1/system/features/venue_mode", json={"enabled": True}).status_code == 200


def _setup(c):
    site = c.get("/api/v1/sites").json()[0]
    g = c.post("/api/v1/venue/levels", json={"site_id": site["id"], "label": "Ground", "order": 0}).json()
    l2 = c.post("/api/v1/venue/levels", json={"site_id": site["id"], "label": "Level 2", "order": 2}).json()
    r1 = c.post("/api/v1/venue/rooms", json={"site_id": site["id"], "name": "Banksia", "level_id": g["id"], "x": 10, "y": 0}).json()
    r2 = c.post("/api/v1/venue/rooms", json={"site_id": site["id"], "name": "Acacia", "level_id": l2["id"]}).json()
    loc = c.post("/api/v1/venue/locations", json={"site_id": site["id"], "name": "Foyer", "level_id": g["id"], "x": 0, "y": 0,
                                                  "facing_deg": 180, "lift_arrow": "left"}).json()
    return site, g, l2, r1, r2, loc


def test_feature_flag_isolation(admin):
    assert admin.get("/api/v1/venue/rooms").status_code == 404  # off by default: the routes don't exist
    flags = {f["name"]: f["enabled"] for f in admin.get("/api/v1/system/features").json()}
    assert flags["venue_mode"] is False
    _enable(admin)
    site, *_rest, r1, r2, loc = _setup(admin)
    pid, tok = pair_player(admin, "Door 1")
    admin.put(f"/api/v1/venue/screens/{pid}", json={"role": "door", "room_id": r1["id"]})
    assert admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["venue"]["role"] == "door"
    other, otok = pair_player(admin, "Lobby TV")
    assert "venue" not in admin.get("/api/v1/device/manifest", headers=dev(otok)).json()  # unrelated screens untouched
    admin.put("/api/v1/system/features/venue_mode", json={"enabled": False})
    assert "venue" not in admin.get("/api/v1/device/manifest", headers=dev(tok)).json()  # stops playing
    assert admin.get("/api/v1/venue/rooms").status_code == 404
    _enable(admin)
    assert [r["name"] for r in admin.get("/api/v1/venue/rooms").json()] == ["Acacia", "Banksia"]  # data kept


def test_bookings_manifest_routes_and_conflicts(admin):
    _enable(admin)
    site, g, l2, r1, r2, loc = _setup(admin)
    logo = upload_png(admin, "logo.png")
    tz = ZoneInfo(site["timezone"])
    now = datetime.now(tz)
    start = (now + timedelta(minutes=10)).strftime("%H:%M")
    end = (now + timedelta(minutes=70)).strftime("%H:%M")
    body = {"site_id": site["id"], "client_name": "Acme", "logo_media_id": logo["id"], "room_ids": [r1["id"], r2["id"]],
            "date": now.date().isoformat(), "start": start, "end": end}
    b = admin.post("/api/v1/venue/bookings", json=body)
    assert b.status_code == 201, b.text
    b = b.json()
    assert b["state"] == "scheduled" and b["conflicts"] == []
    clash = admin.post("/api/v1/venue/bookings", json={**body, "client_name": "Globex", "logo_media_id": None, "room_ids": [r2["id"]]}).json()
    assert clash["conflicts"] and clash["conflicts"][0]["rooms"] == [r2["id"]]
    kinds = {w["kind"] for w in admin.get("/api/v1/venue/warnings").json()}
    assert "double_booked" in kinds and "missing_logo" in kinds  # Globex has no logo
    admin.delete(f"/api/v1/venue/bookings/{clash['id']}")

    pid, tok = pair_player(admin, "Foyer screen")
    admin.put(f"/api/v1/venue/screens/{pid}", json={"role": "wayfinding", "location_id": loc["id"]})
    man = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    v = man["venue"]
    assert v["role"] == "wayfinding" and [e["client_name"] for e in v["entries"]] == ["Acme"]
    assert str(logo["id"]) in man["media"]  # the logo is downloaded with the content
    rt = v["rooms"][str(r1["id"])]["route"]
    assert (rt["via"], rt["arrow"]) == ("same", "right")
    rt2 = v["rooms"][str(r2["id"])]["route"]
    assert (rt2["via"], rt2["arrow"], rt2["target_level"]) == ("lift", "left", "Level 2")
    # manual override wins and reaches the screen straight away
    admin.put(f"/api/v1/venue/locations/{loc['id']}/routes", json=[{"room_id": r1["id"], "arrow": "up", "via": "same"}])
    v = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["venue"]
    assert v["rooms"][str(r1["id"])]["route"]["arrow"] == "up"
    csv_out = admin.get(f"/api/v1/venue/routes.csv?site_id={site['id']}").text
    assert "Foyer,Banksia,up,same" in csv_out

    prev = admin.get(f"/api/v1/venue/preview?kind=door&target_id={r2['id']}").json()
    assert prev["room"]["name"] == "Acacia" and prev["entries"][0]["client_name"] == "Acme"
    feed = admin.get("/api/v1/venue/feed").json()["sites"][0]
    assert feed["bookings"][0]["room_ids"] == sorted([r1["id"], r2["id"]])


def test_import_csv_and_ics_and_permissions(admin):
    _enable(admin)
    site, g, l2, r1, r2, loc = _setup(admin)
    csv = "client_name,rooms,date,start,end\nInitech,Banksia,2030-01-02,09:00,10:00\nHooli,Nowhere,2030-01-02,09:00,10:00\n"
    dry = admin.post("/api/v1/venue/bookings/import", json={"site_id": site["id"], "text": csv, "dry_run": True}).json()
    assert dry["created"] == 1 and "Nowhere" in dry["errors"][0]
    assert admin.post("/api/v1/venue/bookings/import", json={"site_id": site["id"], "text": csv}).json()["created"] == 1
    ics = ("BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:x1\nSUMMARY:Umbrella\nLOCATION:Acacia\nDTSTART:20300103T000000Z\n"
           "DTEND:20300103T010000Z\nEND:VEVENT\nEND:VCALENDAR\n")
    assert admin.post("/api/v1/venue/bookings/import", json={"site_id": site["id"], "text": ics, "format": "ics"}).json()["created"] == 1
    again = admin.post("/api/v1/venue/bookings/import", json={"site_id": site["id"], "text": ics.replace("Umbrella", "Umbrella Corp"), "format": "ics"}).json()
    assert again == {"created": 0, "updated": 1, "errors": []}  # same UID updates instead of duplicating
    rows = admin.get("/api/v1/venue/bookings?start=2030-01-01&end=2030-01-05").json()
    assert sorted(r["client_name"] for r in rows) == ["Initech", "Umbrella Corp"]

    make_user(admin, "viewer1", "viewer")
    login_as(admin, "viewer1", "Passw0rdLong")
    assert admin.get("/api/v1/venue/rooms").status_code == 200
    assert admin.post("/api/v1/venue/rooms", json={"site_id": site["id"], "name": "X"}).status_code == 403
    assert admin.put("/api/v1/system/features/venue_mode", json={"enabled": False}).status_code == 403
    login_as(admin, ADMIN["username"], ADMIN["password"])


def test_display_link_is_revocable(admin):
    _enable(admin)
    site, g, l2, r1, r2, loc = _setup(admin)
    link = admin.post("/api/v1/venue/links", json={"kind": "door", "target_id": r1["id"], "name": "Banksia door"}).json()
    token = link["token"]
    admin.cookies.clear()  # the page works without signing in
    data = admin.get(f"/venue/display/{token}/data.json")
    assert data.status_code == 200 and data.json()["room"]["name"] == "Banksia"
    assert admin.get("/venue/display/vd_wrong/data.json").status_code == 404
    login_as(admin, ADMIN["username"], ADMIN["password"])
    admin.delete(f"/api/v1/venue/links/{link['id']}")
    assert admin.get(f"/venue/display/{token}/data.json").status_code == 404


def test_validation(admin):
    _enable(admin)
    site, g, l2, r1, r2, loc = _setup(admin)
    bad = admin.post("/api/v1/venue/bookings", json={"site_id": site["id"], "client_name": "A", "room_ids": [r1["id"]],
                                                     "date": "2030-01-01", "start": "25:00", "end": "10:00"})
    assert bad.status_code == 422
    assert admin.post("/api/v1/venue/backgrounds", json={"name": "x", "kind": "color", "value": "red;}body{"}).status_code == 422
    assert admin.post("/api/v1/venue/backgrounds", json={"name": "Navy", "kind": "gradient",
                                                         "value": "linear-gradient(#012, #034)"}).status_code == 201


def test_display_page_is_embeddable_and_not_indexed(admin):
    from pathlib import Path
    page = Path(__file__).resolve().parent.parent / "signmaster" / "static" / "venue" / "index.html"
    if not page.exists():
        pytest.skip("player not built (cd player && npm run build)")
    _enable(admin)
    site, g, l2, r1, r2, loc = _setup(admin)
    token = admin.post("/api/v1/venue/links", json={"kind": "wayfinding", "target_id": loc["id"], "name": "Foyer"}).json()["token"]
    r = admin.get(f"/venue/display/{token}")
    assert r.status_code == 200 and "<script>" in r.text
    assert "X-Frame-Options" not in r.headers and r.headers["X-Robots-Tag"] == "noindex"
