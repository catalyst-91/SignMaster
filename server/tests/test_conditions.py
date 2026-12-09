"""Conditional schedules: weather, data values, switches and sensors."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from conftest import dev, pair_player
from signmaster import conditions as cond


def test_compare_and_pick():
    assert cond.compare("12", "lt", "20") and not cond.compare("$25.50", "lt", "20")
    assert cond.compare("Sold Out", "eq", "sold out") and cond.compare("Open late", "contains", "LATE")
    assert cond.compare("", "empty", None) and cond.compare(0, "not_empty", None)
    assert not cond.compare(None, "eq", "x")
    assert cond.compare(True, "eq", "true")
    data = {"rows": [{"Item": "Pies", "Stock": "3"}, {"Item": "Rolls", "Stock": "40"}], "meta": {"open": True}}
    assert cond.pick(data, "rows.1.Stock") == "40"
    assert cond.pick(data, "rows.stock") == "3"  # first row, any letter case
    assert cond.pick(data, "rows.-1.item") == "Rolls"
    assert cond.pick(data, "meta.open") is True and cond.pick(data, "rows.9.Stock") is None
    found = dict(cond.paths(data))
    assert found["rows.0.Stock"] == "3" and found["meta.open"] is True


def _weather_source(code, temp, chance=10):
    from signmaster.db import SessionLocal
    from signmaster.models import DataSource
    with SessionLocal() as db:
        ds = DataSource(name="Weather", kind="weather", config={"latitude": -27.5, "longitude": 153.0},
                        cached_data={"units": "metric", "current": {"code": code, "temp": temp, "feels_like": temp,
                                                                     "summary": "Rain" if code == 61 else "Clear"},
                                     "daily": [{"precip_prob": chance}]},
                        cached_at=datetime.now(timezone.utc))
        db.add(ds)
        db.commit()
        return ds.id


def _set_weather(ds_id, code, temp):
    from signmaster.db import SessionLocal
    from signmaster.models import DataSource
    with SessionLocal() as db:
        ds = db.get(DataSource, ds_id)
        ds.cached_data = {**ds.cached_data, "current": {"code": code, "temp": temp, "summary": ""}}
        db.commit()


def _tick(now=None):
    from signmaster.db import SessionLocal
    with SessionLocal() as db:
        return cond.tick(db, now)


def test_weather_condition_switches_a_schedule(admin):
    pid, tok = pair_player(admin, "Window")
    ds = _weather_source(61, 18)
    meta = admin.get("/api/v1/conditions/meta").json()
    assert "rain" in meta["weather_tests"]
    assert admin.post("/api/v1/conditions", json={"name": "Hot", "kind": "weather",
                                                  "config": {"datasource_id": ds, "test": "temp_above"}}).status_code == 422
    rain = admin.post("/api/v1/conditions", json={"name": "Raining", "kind": "weather",
                                                  "config": {"datasource_id": ds, "test": "rain"}}).json()
    hot = admin.post("/api/v1/conditions", json={"name": "Hot", "kind": "weather",
                                                 "config": {"datasource_id": ds, "test": "temp_above", "value": 28}}).json()
    assert rain["state"] is True and "Rain" in rain["value"]
    assert hot["state"] is False

    base = admin.post("/api/v1/playlists", json={"name": "Normal", "items": []}).json()
    wet = admin.post("/api/v1/playlists", json={"name": "Umbrellas", "items": []}).json()
    for name, pl, extra in (("Every day", base, {}), ("Rainy days", wet, {"condition_id": rain["id"], "priority": 20})):
        r = admin.post("/api/v1/schedules", json={"name": name, "content_type": "playlist", "playlist_id": pl["id"],
                                                  "start_date": "2026-01-01", "player_ids": [pid], **extra})
        assert r.status_code == 201, r.text
        assert r.json()["condition_id"] == extra.get("condition_id")

    m = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    rule = next(r for r in m["schedules"] if r["name"] == "Rainy days")
    assert rule["condition"] == {"id": rain["id"], "negate": False}
    hb = admin.post("/api/v1/device/heartbeat", json={}, headers=dev(tok)).json()
    assert hb["conditions"] == {str(rain["id"]): True, str(hot["id"]): False}
    assert admin.get(f"/api/v1/players/{pid}/now").json()["content_id"] == wet["id"]

    _set_weather(ds, 0, 31)
    assert _tick() == 2
    hb = admin.post("/api/v1/device/heartbeat", json={}, headers=dev(tok)).json()
    assert hb["conditions"] == {str(rain["id"]): False, str(hot["id"]): True}
    assert admin.get(f"/api/v1/players/{pid}/now").json()["content_id"] == base["id"]
    assert _tick() == 0  # nothing changed, nothing sent
    got = next(c for c in admin.get("/api/v1/conditions").json() if c["id"] == rain["id"])
    assert [h["state"] for h in got["history"]][:2] == [False, True]
    assert got["schedules"][0]["name"] == "Rainy days"

    # A condition in use can't be deleted (the schedule would otherwise play all the time).
    r = admin.delete(f"/api/v1/conditions/{rain['id']}")
    assert r.status_code == 409 and "Rainy days" in r.json()["detail"]
    assert admin.delete(f"/api/v1/conditions/{hot['id']}").status_code == 200


def test_data_condition_from_pushed_values(admin):
    ds = admin.post("/api/v1/datasources", json={"name": "Stock", "kind": "push", "config": {}}).json()
    admin.post(ds["push_url"], json={"items": [{"name": "Pies", "left": 12}]}, headers={"X-Push-Key": ds["push_key"]})
    fields = admin.get(f"/api/v1/conditions/fields/{ds['id']}").json()
    assert {"path": "items.0.left", "sample": "12"} in fields
    c = admin.post("/api/v1/conditions", json={"name": "Pies running low", "kind": "data",
                                               "config": {"datasource_id": ds["id"], "path": "items.0.left", "op": "lt", "value": "5"}}).json()
    assert c["state"] is False and c["value"] == "12"
    admin.post(ds["push_url"], json={"items": [{"name": "Pies", "left": 3}]}, headers={"X-Push-Key": ds["push_key"]})
    assert _tick() == 1
    assert next(x for x in admin.get("/api/v1/conditions").json() if x["id"] == c["id"])["state"] is True
    bad = admin.post("/api/v1/conditions", json={"name": "x", "kind": "data", "config": {"datasource_id": ds["id"], "op": "lt", "value": "5"}})
    assert bad.status_code == 422


def test_switch_by_link_and_button_with_auto_off(admin):
    pid, tok = pair_player(admin, "Counter")
    c = admin.post("/api/v1/conditions", json={"name": "Happy hour", "kind": "switch", "config": {"auto_off_minutes": 60}}).json()
    token = c["token"]
    assert c["state"] is False and token.startswith("smc_")
    assert "token" not in admin.get("/api/v1/conditions").json()[0]

    admin.cookies.clear()  # the link works without signing in
    assert admin.post("/api/v1/condition-hooks/smc_wrong", json={"state": "on"}).status_code == 404
    r = admin.post(f"/api/v1/condition-hooks/{token}", json={"state": "on", "minutes": 30})
    assert r.status_code == 200 and r.json()["state"] is True
    assert admin.post("/api/v1/device/heartbeat", json={}, headers=dev(tok)).json()["conditions"][str(c["id"])] is True
    assert admin.post(f"/api/v1/condition-hooks/{token}?state=toggle").json()["state"] is False
    assert admin.post(f"/api/v1/condition-hooks/{token}?state=maybe").status_code == 422
    admin.post(f"/api/v1/condition-hooks/{token}", json={"state": True})

    # Turns itself off after the default 60 minutes.
    assert _tick(datetime.now(timezone.utc) + timedelta(minutes=30)) == 0
    assert _tick(datetime.now(timezone.utc) + timedelta(minutes=61)) == 1
    assert admin.post("/api/v1/device/heartbeat", json={}, headers=dev(tok)).json()["conditions"][str(c["id"])] is False


def test_switch_from_dashboard_new_link_and_permissions(admin):
    from conftest import login_as, make_user
    c = admin.post("/api/v1/conditions", json={"name": "Event on", "kind": "switch", "config": {}}).json()
    r = admin.post(f"/api/v1/conditions/{c['id']}/set", json={"state": True})
    assert r.json()["state"] is True and r.json()["history"][0]["why"].startswith("turned on by")
    new = admin.post(f"/api/v1/conditions/{c['id']}/link").json()["token"]
    assert admin.post(f"/api/v1/condition-hooks/{c['token']}", json={"state": "off"}).status_code == 404
    assert admin.post(f"/api/v1/condition-hooks/{new}", json={"state": "off"}).status_code == 200
    make_user(admin, "viewer1", "viewer")
    login_as(admin, "viewer1", "Passw0rdLong")
    assert admin.get("/api/v1/conditions").status_code == 200
    assert admin.post(f"/api/v1/conditions/{c['id']}/set", json={"state": True}).status_code == 403


def test_sensor_readings_and_staleness(admin):
    c = admin.post("/api/v1/conditions", json={"name": "Cool room warm", "kind": "sensor",
                                               "config": {"op": "gt", "value": "5", "stale_minutes": 10}}).json()
    assert c["state"] is False and c["error"] == "No reading yet"
    r = admin.post(f"/api/v1/condition-hooks/{c['token']}", json={"value": 7.5})
    assert r.json() == {"ok": True, "state": True, "value": "7.5"}
    assert admin.post(f"/api/v1/condition-hooks/{c['token']}", json={}).status_code == 422
    assert _tick(datetime.now(timezone.utc) + timedelta(minutes=11)) == 1
    got = admin.get("/api/v1/conditions").json()[0]
    assert got["state"] is False and got["error"] == "No reading for 10 minutes"


def test_emergency_schedules_cannot_be_conditional(admin):
    pid, _ = pair_player(admin, "Lobby")
    c = admin.post("/api/v1/conditions", json={"name": "S", "kind": "switch", "config": {}}).json()
    pl = admin.post("/api/v1/playlists", json={"name": "P", "items": []}).json()
    r = admin.post("/api/v1/schedules", json={"name": "E", "content_type": "playlist", "playlist_id": pl["id"], "start_date": "2026-01-01",
                                              "player_ids": [pid], "is_emergency": True, "condition_id": c["id"]})
    assert r.status_code == 422
