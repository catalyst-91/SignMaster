from conftest import dev, pair_player, upload_png

from signmaster.health import evaluate
from signmaster.wayfinding import compute


def test_wayfinding_relative_arrows():
    site = {"wayfinding": {"destinations": [
        {"name": "Cafe", "x": 0, "y": 10},       # north of the screen
        {"name": "Toilets", "x": 10, "y": 0},    # east
        {"name": "Boardroom", "x": 0, "y": -5, "floor": 2},
        {"name": "Exit", "bearing_deg": 270},    # fixed bearing: west
    ]}}
    # screen faces south, so a reader looks north: north is ahead, east is right
    wf = compute(site, {"enabled": True, "x": 0, "y": 0, "facing_deg": 180, "floor": 1})
    by = {d["name"]: d for d in wf["destinations"]}
    assert by["Cafe"]["direction"] == "ahead" and by["Cafe"]["distance_m"] == 10
    assert by["Toilets"]["direction"] == "right"
    assert by["Boardroom"]["direction"] == "behind" and by["Boardroom"]["level_change"] == "up"
    assert by["Exit"]["direction"] == "left"
    # rotate the screen: facing east means the reader looks west, the cafe (north) is to the right
    wf = compute(site, {"enabled": True, "x": 0, "y": 0, "facing_deg": 90})
    assert {d["name"]: d["direction"] for d in wf["destinations"]}["Cafe"] == "right"
    # overrides win; disabled returns nothing
    wf = compute(site, {"enabled": True, "x": 0, "y": 0, "facing_deg": 180, "overrides": {"Cafe": 90}})
    assert {d["name"]: d["direction"] for d in wf["destinations"]}["Cafe"] == "right"
    assert compute(site, {"enabled": False}) is None


def test_health_evaluation():
    assert evaluate({"storage_total": 32e9, "storage_free": 20e9}, {}) == []
    kinds = lambda st: {i["kind"] for i in evaluate(st, {})}
    assert kinds({"storage_total": 32e9, "storage_free": 2e9}) == {"storage_low"}
    assert kinds({"storage_total": 32e9, "storage_free": 1e8}) == {"storage_full"}
    assert kinds({"health": {"fps": 9, "long_tasks": 14}}) == {"performance_poor"}
    assert kinds({"health": {"stall_seconds": 45, "stalled_item": "promo.mp4"}}) == {"playback_stalled"}
    assert kinds({"health": {"not_playing_seconds": 600}}) == {"not_playing"}
    assert kinds({"health": {"memory_used": 95, "memory_limit": 100}}) == {"memory_high"}
    assert kinds({"download": {"failures": 4}}) == {"download_failing"}


def test_heartbeat_raises_and_resolves_health_alerts(admin):
    pid, tok = pair_player(admin)
    r = admin.post("/api/v1/device/heartbeat", headers=dev(tok),
                   json={"storage_total": 16_000_000_000, "storage_free": 500_000_000, "health": {"fps": 8}})
    assert r.status_code == 200
    alerts = admin.get("/api/v1/alerts").json()
    assert {a["kind"] for a in alerts} >= {"storage_low", "performance_poor"}
    p = admin.get(f"/api/v1/players/{pid}").json()
    assert p["status"]["health_state"] == "warning" and len(p["status"]["health_issues"]) == 2
    # repeated heartbeat does not duplicate alerts
    admin.post("/api/v1/device/heartbeat", headers=dev(tok),
               json={"storage_total": 16_000_000_000, "storage_free": 500_000_000, "health": {"fps": 8}})
    assert len([a for a in admin.get("/api/v1/alerts").json() if a["kind"] == "storage_low"]) == 1
    admin.post("/api/v1/device/heartbeat", headers=dev(tok),
               json={"storage_total": 16_000_000_000, "storage_free": 9_000_000_000, "health": {"fps": 60}})
    assert not [a for a in admin.get("/api/v1/alerts").json() if a["kind"] in ("storage_low", "performance_poor")]
    assert admin.get(f"/api/v1/players/{pid}").json()["status"]["health_state"] == "healthy"


def test_emergency_broadcast_targets_and_clear(admin):
    pid1, tok1 = pair_player(admin, "A")
    pid2, tok2 = pair_player(admin, "B")
    r = admin.post("/api/v1/broadcasts", json={"title": "Evacuate", "message": "Leave now", "level": "evacuation",
                                              "scope": "players", "target_ids": [pid1]})
    assert r.status_code == 201, r.text
    assert r.json()["players"] == 1
    bid = r.json()["id"]
    hb1 = admin.post("/api/v1/device/heartbeat", headers=dev(tok1), json={}).json()
    hb2 = admin.post("/api/v1/device/heartbeat", headers=dev(tok2), json={}).json()
    assert [b["title"] for b in hb1["emergency"]] == ["Evacuate"] and hb2["emergency"] == []
    assert len(admin.get("/api/v1/broadcasts").json()) == 1
    assert admin.post(f"/api/v1/broadcasts/{bid}/clear").json()["active"] is False
    assert admin.post("/api/v1/device/heartbeat", headers=dev(tok1), json={}).json()["emergency"] == []
    assert admin.post("/api/v1/broadcasts", json={"title": "x", "scope": "sites"}).status_code == 422
    assert len(admin.get("/api/v1/broadcasts/presets").json()) >= 4


def test_fallback_screensaver_and_wayfinding_in_manifest(admin):
    upload_png(admin)
    mid = admin.get("/api/v1/media").json()[0]["id"]
    pid, tok = pair_player(admin)
    site_id = admin.get("/api/v1/sites").json()[0]["id"]
    site = admin.get("/api/v1/sites").json()[0]
    r = admin.put(f"/api/v1/sites/{site_id}", json={**site, "options": {"wayfinding": {"destinations": [{"name": "Lifts", "x": 5, "y": 0}]}}})
    assert r.status_code == 200
    r = admin.patch(f"/api/v1/players/{pid}", json={"site_id": site_id, "options": {
        "fallback": {"type": "media", "id": mid},
        "screensaver": {"mode": "wallpaper", "media_ids": [mid]},
        "wayfinding": {"enabled": True, "x": 0, "y": 0, "facing_deg": 180}}})
    assert r.status_code == 200, r.text
    m = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    pl = m["player"]
    assert pl["fallback"] == {"type": "media", "id": mid}
    assert pl["screensaver"]["mode"] == "wallpaper" and str(mid) in m["media"]
    assert pl["wayfinding"]["destinations"][0]["direction"] == "right"
    # site update without options keeps them
    admin.put(f"/api/v1/sites/{site_id}", json={"name": "HQ2", "timezone": "Australia/Brisbane"})
    assert admin.get("/api/v1/sites").json()[0]["options"]["wayfinding"]["destinations"][0]["name"] == "Lifts"


def test_layout_accepts_new_widgets_and_validates_touch_actions(admin):
    els = [{"id": f"e{i}", "type": t, "x": 0, "y": 0, "w": 100, "h": 100, "props": {}} for i, t in enumerate(
        ["quote", "countup", "radar", "menu", "wayfinding", "calendar", "social", "slides", "office", "audio"])]
    els.append({"id": "btn", "type": "text", "x": 0, "y": 0, "w": 100, "h": 50, "props": {"text": "Go"},
                "actions": [{"do": "show", "target": "e0"}, {"do": "go_layout", "id": 1}]})
    r = admin.post("/api/v1/layouts", json={"name": "Widgets", "document": {"elements": els}})
    assert r.status_code == 201, r.text
    bad = admin.post("/api/v1/layouts", json={"name": "Bad", "document": {"elements": [
        {"id": "a", "type": "text", "actions": [{"do": "format_disk"}]}]}})
    assert bad.status_code == 422
