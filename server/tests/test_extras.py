"""The 1.2.1 additions: phone handoff, queues and call staff, voice/gesture settings, the digital twin,
alert routing, configuration history, themes and ambient mode, and beacon-triggered content."""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from conftest import dev, make_user, login_as, pair_player, upload_png

from signmaster import extras, notify


def on(c, *names):
    for n in names:
        assert c.put(f"/api/v1/system/features/{n}", json={"enabled": True}).status_code == 200


def off(c, *names):
    for n in names:
        assert c.put(f"/api/v1/system/features/{n}", json={"enabled": False}).status_code == 200


def manifest(c, tok):
    return c.get("/api/v1/device/manifest", headers=dev(tok)).json()


def layout(c, elements, name="Board"):
    r = c.post("/api/v1/layouts", json={"name": name, "document": {"elements": elements}})
    assert r.status_code == 201, r.text
    return r.json()


def playlist(c, items, name="Loop"):
    r = c.post("/api/v1/playlists", json={"name": name, "items": items})
    assert r.status_code in (200, 201), r.text
    return r.json()


def show_layout(c, lid, pid):
    r = c.post("/api/v1/schedules", json={"name": "Board", "content_type": "layout", "layout_id": lid, "start_date": "2026-01-01",
                                          "player_ids": [pid]})
    assert r.status_code == 201, r.text


QR = {"id": "q1", "type": "qr", "x": 0, "y": 0, "w": 200, "h": 200, "props": {"data": "{handoff}"}}


def test_everything_new_is_off_hidden_and_leaves_manifests_alone(admin):
    for path in ("/api/v1/queues", "/api/v1/staff-calls", "/api/v1/alert-routes", "/api/v1/history", "/api/v1/theme",
                 "/api/v1/ambient", "/api/v1/beacons/rules"):
        assert admin.get(path).status_code == 404, path
    pid, tok = pair_player(admin, "Lobby")
    assert admin.post("/api/v1/device/call-staff", headers=dev(tok), json={}).status_code == 404
    assert admin.post("/api/v1/device/beacons", headers=dev(tok), json={"beacons": []}).status_code == 404
    assert admin.get("/queue/abc").status_code == 404 and admin.get("/h/abc").status_code == 404
    before = manifest(admin, tok)["version"]
    names = ("queues", "controls", "twin", "alert_routing", "history", "ambient", "beacons")
    on(admin, *names)
    off(admin, *names)
    assert manifest(admin, tok)["version"] == before


# ------------------------------------------------------------------ 1. phone handoff

def test_phone_handoff_qr_and_page(admin):
    on(admin, "interactive")
    pid, tok = pair_player(admin, "Window")
    lay = layout(admin, [QR])
    show_layout(admin, lay["id"], pid)
    m = manifest(admin, tok)
    # no public address yet: the QR is left alone and the manifest says why
    assert "svg" not in m["layouts"][str(lay["id"])]["document"]["elements"][0]["props"]
    assert any("public address" in w for w in m["warnings"])
    admin.put("/api/v1/settings", json={"values": {"public_url": "https://signs.example.com"}})
    m = manifest(admin, tok)
    assert m["layouts"][str(lay["id"])]["document"]["elements"][0]["props"]["svg"].startswith("<svg")
    info = admin.get(f"/api/v1/handoff/players/{pid}").json()
    assert info["link"].startswith("https://signs.example.com/h/")
    link = info["link"].split("/h/")[1]

    # details for what's playing win over the screen's own text
    admin.put(f"/api/v1/handoff/players/{pid}", json={"title": "Window specials", "text": "Ask inside"})
    assert admin.put(f"/api/v1/handoff/players/{pid}", json={"url": "javascript:alert(1)"}).status_code == 422
    page = admin.get(f"/h/{link}")
    assert page.status_code == 200 and "Window specials" in page.text and "Ask inside" in page.text
    assert admin.put(f"/api/v1/handoff/content/layout:{lay['id']}", json={"url": "ftp://x"}).status_code == 422
    r = admin.put(f"/api/v1/handoff/content/layout:{lay['id']}", json={"title": "Burger deal", "text": "Two for $20",
                                                                        "url": "https://example.com/menu"})
    assert r.status_code == 200, r.text
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={"current": {"source": "schedule", "content_type": "layout",
                                                                               "layout_id": lay["id"], "name": "Board"}})
    page = admin.get(f"/h/{link}")
    assert "Burger deal" in page.text and 'href="https://example.com/menu"' in page.text
    assert admin.get(f"/api/v1/handoff/players/{pid}").json()["scans_total"] >= 1  # scans counted, nobody identified
    # a new link retires the old one
    admin.post(f"/api/v1/handoff/players/{pid}/new-link")
    assert "isn't in use" in admin.get(f"/h/{link}").text


# ------------------------------------------------------------------ 2. queues and call staff

def test_queue_take_number_call_next_and_screen_data(admin, client):
    on(admin, "queues")
    pid, tok = pair_player(admin, "Counter")
    q = admin.post("/api/v1/queues", json={"name": "Pharmacy", "prefix": "p"}).json()
    assert q["prefix"] == "P" and q["serving"] is None and q["datasource_id"]
    from starlette.testclient import TestClient
    phone1, phone2 = TestClient(admin.app), TestClient(admin.app)  # two phones, no sign-in
    for ph in (phone1, phone2):
        assert "Take a number" in ph.get(f"/queue/{q['token']}").text
        r = ph.post(f"/queue/{q['token']}", follow_redirects=True)
        assert r.status_code == 200
    assert "P1" in phone1.get(f"/queue/{q['token']}").text
    page2 = phone2.get(f"/queue/{q['token']}").text
    assert "P2" in page2 and "1 ahead of you" in page2
    # taking again from the same phone keeps the same number
    phone1.post(f"/queue/{q['token']}", follow_redirects=True)
    assert admin.get("/api/v1/queues").json()[0]["waiting"] == 2

    r = admin.post(f"/api/v1/queues/{q['id']}/next").json()
    assert r["called"] == "P1" and r["serving"] == "P1" and r["waiting"] == 1
    assert "your turn" in phone1.get(f"/queue/{q['token']}").text
    # the queue is a push data source any layout can show
    ds = admin.get(f"/api/v1/datasources/{q['datasource_id']}").json()
    assert ds["data"]["serving"] == "P1" and ds["data"]["next"] == "P2"
    phone2.post(f"/queue/{q['token']}/leave", follow_redirects=True)
    assert admin.get("/api/v1/queues").json()[0]["waiting"] == 0
    assert admin.get(f"/queue/{q['token']}/state.json").json()["serving"] == "P1"
    admin.post(f"/api/v1/queues/{q['id']}/reset")
    assert admin.get("/api/v1/queues").json()[0]["serving"] is None


@pytest.fixture
def rec(monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "transport", httpx.MockTransport(lambda r: (sent.append(r), httpx.Response(200, json={"ok": True}))[1]))
    monkeypatch.setattr(notify, "SYNC", True)
    return sent


SLACK = {"kind": "slack", "config": {"webhook_url": "https://hooks.slack.com/services/T/B/xyz"}}


def test_call_staff_from_screen_alerts_and_is_rate_limited(admin, rec):
    on(admin, "queues")
    pid, tok = pair_player(admin, "Kiosk")
    admin.post("/api/v1/notifications/channels", json={**SLACK, "name": "Floor", "events": ["call_staff"]})
    m = manifest(admin, tok)
    assert m["player"]["call_staff"] is True
    r = admin.post("/api/v1/device/call-staff", headers=dev(tok), json={"source": "touch", "note": "Aisle 4"})
    assert r.status_code == 201
    assert len(rec) == 1 and b"Help needed at Kiosk" in rec[0].content and b"Aisle 4" in rec[0].content
    again = admin.post("/api/v1/device/call-staff", headers=dev(tok), json={})
    assert again.json().get("repeat") is True and len(rec) == 1  # a second press is the same call
    calls = admin.get("/api/v1/staff-calls").json()
    assert len(calls) == 1 and calls[0]["player"] == "Kiosk"
    admin.post(f"/api/v1/staff-calls/{calls[0]['id']}/done")
    assert admin.get("/api/v1/staff-calls").json() == []


def test_call_staff_is_a_touch_action(admin):
    on(admin, "queues")
    el = {"id": "b", "type": "text", "x": 0, "y": 0, "w": 10, "h": 10, "props": {"text": "Help"}, "actions": [{"do": "call_staff"}]}
    r = admin.post("/api/v1/layouts", json={"name": "Help", "document": {"elements": [el]}})
    assert r.status_code == 201, r.text
    bad = {**el, "actions": [{"do": "call_the_police"}]}
    assert admin.post("/api/v1/layouts", json={"name": "Bad", "document": {"elements": [bad]}}).status_code == 422


# ------------------------------------------------------------------ 3. voice and gesture control

def test_controls_reach_the_player_only_when_on(admin):
    pid, tok = pair_player(admin, "Touch")
    assert "controls" not in manifest(admin, tok)["player"]
    on(admin, "controls")
    assert manifest(admin, tok)["player"]["controls"] == {"gestures": True, "voice": False, "lang": "en-AU"}
    admin.patch(f"/api/v1/players/{pid}", json={"options": {"controls": {"voice": True, "gestures": False, "lang": "en-GB"}}})
    assert manifest(admin, tok)["player"]["controls"] == {"gestures": False, "voice": True, "lang": "en-GB"}


# ------------------------------------------------------------------ 4. digital twin

def test_twin_places_screens_and_shows_live_state(admin):
    on(admin, "twin")
    site = admin.post("/api/v1/sites", json={"name": "Mall", "timezone": "Australia/Brisbane"}).json()
    pid, tok = pair_player(admin, "Atrium", site_id=site["id"])
    t = admin.get(f"/api/v1/twin/sites/{site['id']}").json()
    assert t["screens"][0]["placed"] is False and t["plan"]["width_m"] == 50
    admin.put(f"/api/v1/twin/sites/{site['id']}/plan", json={"width_m": 80, "height_m": 40})
    admin.put(f"/api/v1/twin/players/{pid}", json={"x": 12.5, "y": 8, "facing_deg": 90, "floor": "G"})
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={"current": {"source": "schedule", "name": "Spring sale"}})
    s = admin.get(f"/api/v1/twin/sites/{site['id']}").json()
    a = s["screens"][0]
    assert s["plan"]["width_m"] == 80 and a["placed"] and a["x"] == 12.5 and a["facing_deg"] == 90
    assert a["online"] is True and a["showing"] == "Spring sale"
    # the same position feeds wayfinding
    assert admin.get(f"/api/v1/players/{pid}").json()["options"]["wayfinding"]["x"] == 12.5


# ------------------------------------------------------------------ 5. alert routing

def test_route_matching_rules():
    r = {"events": ["player_offline"], "site_ids": [1], "severity": [], "hours": ["22:00", "06:00"], "days": "67", "channel_ids": [9]}
    sat_night = datetime(2026, 12, 12, 23, 0)  # Saturday
    assert extras.route_matches(r, "player_offline", 1, "warning", sat_night)
    assert not extras.route_matches(r, "player_offline", 2, "warning", sat_night)  # other site
    assert not extras.route_matches(r, "player_offline", 1, "warning", datetime(2026, 12, 12, 12, 0))  # midday
    assert not extras.route_matches(r, "player_offline", 1, "warning", datetime(2026, 12, 10, 23, 0))  # Thursday
    assert not extras.route_matches(r, "health", 1, "warning", sat_night)


def test_alert_routes_choose_channels(admin, rec):
    on(admin, "queues", "alert_routing")
    site = admin.post("/api/v1/sites", json={"name": "Store 1", "timezone": "Australia/Brisbane"}).json()
    pid, tok = pair_player(admin, "Front", site_id=site["id"])
    a = admin.post("/api/v1/notifications/channels", json={**SLACK, "name": "Everyone", "events": ["call_staff"]}).json()
    b = admin.post("/api/v1/notifications/channels", json={**SLACK, "name": "Store 1 manager",
                                                            "config": {"webhook_url": "https://hooks.slack.com/services/T/B/mgr"},
                                                            "events": []}).json()
    assert admin.put("/api/v1/alert-routes", json={"routes": [{"events": ["nope"], "channel_ids": [b["id"]]}]}).status_code == 422
    assert admin.put("/api/v1/alert-routes", json={"routes": [{"events": ["call_staff"], "channel_ids": [99999]}]}).status_code == 422
    admin.put("/api/v1/alert-routes", json={"routes": [{"name": "Store 1 help", "events": ["call_staff"], "site_ids": [site["id"]],
                                                         "channel_ids": [b["id"]]}]})
    t = admin.post("/api/v1/alert-routes/test", json={"event": "call_staff", "site_id": site["id"]}).json()
    assert t["routed"] and [c["name"] for c in t["channels"]] == ["Store 1 manager"]
    admin.post("/api/v1/device/call-staff", headers=dev(tok), json={})
    # the rule matched, so only the manager heard (even though "Everyone" subscribes and the manager doesn't)
    assert [r.url.path for r in rec] == ["/services/T/B/mgr"]
    t = admin.post("/api/v1/alert-routes/test", json={"event": "call_staff", "site_id": None}).json()
    assert t["routed"] is False  # no rule matches: channels' own choices apply
    assert a["id"]


# ------------------------------------------------------------------ 6. configuration history

def test_history_records_diffs_and_restores(admin):
    m = upload_png(admin)
    pl = playlist(admin, [{"item_type": "media", "media_id": m["id"], "duration_ms": 5000}], name="Breakfast")
    admin.put(f"/api/v1/playlists/{pl['id']}", json={"name": "Before history", "items": []})  # not kept: history is off
    on(admin, "history")
    admin.put(f"/api/v1/playlists/{pl['id']}", json={"name": "Breakfast menu", "shuffle": True,
                                                     "items": [{"item_type": "media", "media_id": m["id"], "duration_ms": 8000}]})
    vs = admin.get(f"/api/v1/history/playlist/{pl['id']}").json()
    assert [v["version"] for v in vs] == [2, 1]  # the state found at the first save, then the save
    assert vs[1]["name"] == "Before history" and vs[0]["actor"] == "admin"
    d = admin.get("/api/v1/history/diff", params={"a": vs[1]["id"], "b": vs[0]["id"]}).json()
    paths = {c["path"]: c for c in d["changes"]}
    assert paths["name"]["before"] == "Before history" and paths["name"]["after"] == "Breakfast menu"
    assert paths["shuffle"]["change"] == "changed"
    # saving the same thing again adds nothing
    admin.put(f"/api/v1/playlists/{pl['id']}", json={"name": "Breakfast menu", "shuffle": True,
                                                     "items": [{"item_type": "media", "media_id": m["id"], "duration_ms": 8000}]})
    assert len(admin.get(f"/api/v1/history/playlist/{pl['id']}").json()) == 2
    r = admin.post(f"/api/v1/history/versions/{vs[1]['id']}/restore")
    assert r.status_code == 200, r.text
    assert admin.get(f"/api/v1/playlists/{pl['id']}").json()["name"] == "Before history"
    assert len(admin.get(f"/api/v1/history/playlist/{pl['id']}").json()) == 3  # the restore is itself a version


def test_history_for_layouts_schedules_players_settings_and_permissions(admin, client):
    on(admin, "history")
    lay = layout(admin, [], name="Menu")
    admin.put(f"/api/v1/layouts/{lay['id']}", json={"name": "Menu v2", "document": {"elements": []}})
    assert len(admin.get(f"/api/v1/history/layout/{lay['id']}").json()) == 2
    pid, _ = pair_player(admin, "Bar")
    admin.patch(f"/api/v1/players/{pid}", json={"volume": 20})
    pv = admin.get(f"/api/v1/history/player/{pid}").json()
    assert len(pv) == 2
    admin.patch(f"/api/v1/players/{pid}", json={"volume": 70})
    admin.post(f"/api/v1/history/versions/{pv[0]['id']}/restore")
    assert admin.get(f"/api/v1/players/{pid}").json()["volume"] == 20
    admin.put("/api/v1/settings", json={"values": {"idle_message": "Back soon"}})
    sv = admin.get("/api/v1/history/settings/server").json()
    assert sv and sv[0]["name"] == "Server settings"
    r = admin.post("/api/v1/schedules", json={"name": "Lunch", "content_type": "layout", "layout_id": lay["id"], "start_date": "2026-01-01",
                                                 "player_ids": [pid]})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    admin.put(f"/api/v1/schedules/{sid}", json={"name": "Lunch", "content_type": "layout", "layout_id": lay["id"], "start_date": "2026-01-01",
                                               "priority": 50, "player_ids": [pid]})
    assert len(admin.get(f"/api/v1/history/schedule/{sid}").json()) == 2
    # a viewer can read history but not restore settings
    make_user(admin, "viewer1", "viewer")
    login_as(client, "viewer1", "Passw0rdLong")
    assert client.post(f"/api/v1/history/versions/{sv[0]['id']}/restore").status_code == 403


def test_diff_helper():
    a = {"name": "A", "items": [{"d": 1}], "gone": 1}
    b = {"name": "B", "items": [{"d": 2}], "new": True}
    ch = {c["path"]: c["change"] for c in extras.diff(a, b)}
    assert ch == {"name": "changed", "items[0].d": "changed", "gone": "removed", "new": "added"}


# ------------------------------------------------------------------ 7. themes and ambient

def test_theme_colours_resolve_in_layouts_with_site_override(admin):
    site = admin.post("/api/v1/sites", json={"name": "North", "timezone": "Australia/Brisbane"}).json()
    pid, tok = pair_player(admin, "North 1", site_id=site["id"])
    el = {"id": "t", "type": "text", "x": 0, "y": 0, "w": 10, "h": 10, "props": {"text": "Hi"}, "style": {"color": "theme:primary"}}
    lay = layout(admin, [el])
    show_layout(admin, lay["id"], pid)
    # resolved even with the feature off, so a layout using theme colours never shows broken values
    style = manifest(admin, tok)["layouts"][str(lay["id"])]["document"]["elements"][0]["style"]
    assert style["color"] == extras.THEME_DEFAULT["primary"]
    on(admin, "ambient")
    assert admin.put("/api/v1/theme", json={"colours": {"primary": "red"}}).status_code == 422
    admin.put("/api/v1/theme", json={"colours": {"primary": "#AA0000"}})
    assert manifest(admin, tok)["layouts"][str(lay["id"])]["document"]["elements"][0]["style"]["color"] == "#aa0000"
    admin.put(f"/api/v1/theme/sites/{site['id']}", json={"colours": {"primary": "#00aa00"}})
    assert manifest(admin, tok)["layouts"][str(lay["id"])]["document"]["elements"][0]["style"]["color"] == "#00aa00"
    # the saved layout keeps the reference, only the manifest is resolved
    assert admin.get(f"/api/v1/layouts/{lay['id']}").json()["document"]["elements"][0]["style"]["color"] == "theme:primary"


def test_ambient_mode_in_manifest_with_its_content(admin):
    on(admin, "ambient")
    pid, tok = pair_player(admin, "Lounge")
    m = upload_png(admin)
    pl = playlist(admin, [{"item_type": "media", "media_id": m["id"], "duration_ms": 30000}], name="Calm")
    assert admin.put("/api/v1/ambient", json={"enabled": True, "hours": ["25:00", "06:00"]}).status_code == 422
    admin.put("/api/v1/ambient", json={"enabled": True, "hours": ["22:00", "06:00"], "content": {"type": "playlist", "id": pl["id"]}, "dim": 0.4})
    man = manifest(admin, tok)
    a = man["player"]["ambient"]
    assert a["hours"] == ["22:00", "06:00"] and a["dim"] == 0.4 and a["content"] == {"type": "playlist", "id": pl["id"]}
    assert str(pl["id"]) in man["playlists"] and str(m["id"]) in man["media"]  # downloaded for offline use
    admin.put(f"/api/v1/ambient/players/{pid}", json={"enabled": False})
    assert "ambient" not in manifest(admin, tok)["player"]


# ------------------------------------------------------------------ 8. beacons

def test_beacons_show_content_with_cooldown_and_respect_people(admin):
    on(admin, "beacons")
    pid, tok = pair_player(admin, "Entrance")
    m = upload_png(admin, name="welcome.png")
    pl = playlist(admin, [{"item_type": "media", "media_id": m["id"], "duration_ms": 10000}], name="Welcome")
    assert admin.put("/api/v1/beacons/rules", json={"rules": [{"beacon_id": ""}]}).status_code == 422
    admin.put("/api/v1/beacons/rules", json={"rules": [{"name": "VIP", "beacon_id": "ab:cd", "min_rssi": -70,
                                                         "content": {"type": "playlist", "id": pl["id"]}, "minutes": 2, "cooldown_min": 10}]})
    far = admin.post("/api/v1/device/beacons", headers=dev(tok), json={"beacons": [{"id": "ab:cd", "rssi": -90}]}).json()
    assert far["shown"] == []  # too far away
    near = admin.post("/api/v1/device/beacons", headers=dev(tok), json={"beacons": [{"id": "ab:cd", "rssi": -50}]}).json()
    assert near["shown"][0]["content"] == "Welcome"
    to = manifest(admin, tok)["player"]["takeover"]
    assert to["type"] == "playlist" and to["id"] == pl["id"]
    # cooling down: seen again straight away changes nothing
    r = admin.post("/api/v1/beacons/simulate", json={"player_id": pid, "beacons": [{"id": "ab:cd", "rssi": -40}]}).json()
    assert r["shown"] == [] and r["simulated"] is True


def test_beacons_never_replace_content_a_person_chose(admin):
    on(admin, "beacons")
    pid, tok = pair_player(admin, "Foyer")
    m = upload_png(admin)
    pl = playlist(admin, [{"item_type": "media", "media_id": m["id"], "duration_ms": 10000}], name="Promo")
    admin.put("/api/v1/beacons/rules", json={"rules": [{"beacon_id": "b1", "content": {"type": "playlist", "id": pl["id"]}}]})
    from signmaster.db import SessionLocal
    from signmaster.models import Player
    with SessionLocal() as db:
        p = db.get(Player, pid)
        now = datetime.now(timezone.utc)
        p.takeover = {"type": "playlist", "id": pl["id"], "name": "Chosen", "started": now.isoformat(),
                      "until": (now + timedelta(minutes=30)).isoformat(), "by": "admin"}
        db.commit()
    r = admin.post("/api/v1/beacons/sighting", json={"player_id": pid, "beacons": [{"id": "b1", "rssi": -30}]}).json()
    assert r["shown"] == []
