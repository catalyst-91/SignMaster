from datetime import date, datetime, timedelta, timezone

from conftest import dev, pair_player, upload_png


def _schedule(admin, name, playlist_id, player_ids=(), group_ids=(), **kw):
    body = {"name": name, "content_type": "playlist", "playlist_id": playlist_id, "start_date": "2026-01-01",
            "player_ids": list(player_ids), "group_ids": list(group_ids), **kw}
    r = admin.post("/api/v1/schedules", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_manifest_contains_scheduled_content_and_checksums(admin):
    pid, tok = pair_player(admin, "Lobby")
    m = upload_png(admin)
    lay = admin.post("/api/v1/layouts", json={"name": "Welcome", "document": {"elements": [
        {"id": "a", "type": "image", "x": 0, "y": 0, "w": 100, "h": 100, "props": {"media_id": m["id"]}},
        {"id": "q", "type": "qr", "x": 0, "y": 0, "w": 100, "h": 100, "props": {"data": "https://example.com"}}]}}).json()
    pl = admin.post("/api/v1/playlists", json={"name": "Main", "items": [
        {"item_type": "media", "media_id": m["id"], "duration_ms": 8000},
        {"item_type": "layout", "layout_id": lay["id"]}]}).json()
    _schedule(admin, "All day", pl["id"], [pid])
    r = admin.get("/api/v1/device/manifest", headers=dev(tok))
    man = r.json()
    assert man["protocol"] == 1 and man["player"]["timezone"] == "Australia/Brisbane"
    assert str(pl["id"]) in man["playlists"] and str(lay["id"]) in man["layouts"]
    media = man["media"][str(m["id"])]
    assert media["sha256"] == m["sha256"] and media["url"].startswith("/api/v1/device/media/")
    assert "<svg" in man["layouts"][str(lay["id"])]["document"]["elements"][1]["props"]["svg"]
    # ETag/304
    etag = r.headers["etag"]
    assert admin.get("/api/v1/device/manifest", headers={**dev(tok), "If-None-Match": etag}).status_code == 304
    # media download with range (resumable)
    full = admin.get(media["url"], headers=dev(tok))
    assert full.status_code == 200 and len(full.content) == media["size"]
    part = admin.get(media["url"], headers={**dev(tok), "Range": "bytes=0-9"})
    assert part.status_code == 206 and len(part.content) == 10


def test_players_are_independent(admin):
    a, ta = pair_player(admin, "A")
    b, tb = pair_player(admin, "B")
    m = upload_png(admin)
    pl = admin.post("/api/v1/playlists", json={"name": "P", "items": [{"item_type": "media", "media_id": m["id"]}]}).json()
    vb_before = admin.get("/api/v1/device/manifest", headers=dev(tb)).json()["version"]
    _schedule(admin, "Only A", pl["id"], [a])
    admin.patch(f"/api/v1/players/{a}", json={"orientation": "portrait", "resolution_override": "1080x1920"})
    ma = admin.get("/api/v1/device/manifest", headers=dev(ta)).json()
    mb = admin.get("/api/v1/device/manifest", headers=dev(tb)).json()
    assert ma["player"]["orientation"] == "portrait" and ma["schedules"]
    assert mb["version"] == vb_before and not mb["schedules"] and mb["player"]["orientation"] == "landscape"


def test_group_schedules_and_bulk_update(admin):
    a, ta = pair_player(admin, "A")
    b, tb = pair_player(admin, "B")
    g = admin.post("/api/v1/groups", json={"name": "Foyer", "player_ids": [a, b]}).json()
    pl = admin.post("/api/v1/playlists", json={"name": "G"}).json()
    _schedule(admin, "Group", pl["id"], group_ids=[g["id"]])
    for t in (ta, tb):
        s = admin.get("/api/v1/device/manifest", headers=dev(t)).json()["schedules"]
        assert s[0]["specificity"] == 1
    admin.post("/api/v1/players/bulk", json={"player_ids": [a, b], "changes": {"volume": 30}})
    assert all(p["volume"] == 30 for p in admin.get("/api/v1/players").json())


def test_heartbeat_marks_online_activates_deployment_and_returns_commands(admin):
    pid, tok = pair_player(admin, "Lobby")
    man = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    admin.post(f"/api/v1/players/{pid}/commands", json={"command": "identify"})
    hb = admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={
        "manifest_version": man["version"], "deployment_status": "active", "display_state": "ACTIVE",
        "display_power": "unknown", "resolution": "1920x1080", "storage_free": 10_000_000,
        "current": {"type": "media", "media_id": None}}).json()
    assert hb["commands"][0]["command"] == "identify" and hb["server_time_ms"] > 0
    p = admin.get(f"/api/v1/players/{pid}").json()
    assert p["online"] and p["active_manifest_version"] == man["version"]
    assert p["display"]["commanded"] == "ACTIVE" and p["display"]["power_confirmable"] is False
    deps = admin.get(f"/api/v1/players/{pid}/deployments").json()
    assert deps[0]["status"] == "active"
    assert admin.post(f"/api/v1/device/commands/{hb['commands'][0]['id']}/ack", headers=dev(tok), json={}).json()["ok"]


def test_failed_deployment_reported_raises_alert(admin):
    pid, tok = pair_player(admin, "Lobby")
    pl = admin.post("/api/v1/playlists", json={"name": "P"}).json()
    _schedule(admin, "S", pl["id"], [pid])
    v = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["version"]
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={"deployment_status": "failed", "failed_version": v,
                                                                   "failure_reason": "checksum mismatch"})
    alerts = admin.get("/api/v1/alerts").json()
    assert any(a["kind"] == "deployment_failed" for a in alerts)


def test_display_override_blackout_and_resume(admin):
    pid, tok = pair_player(admin, "Lobby")
    r = admin.post("/api/v1/players/display", json={"player_ids": [pid], "state": "BLACKOUT", "duration_minutes": 30})
    assert r.status_code == 200
    man = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    assert man["player"]["manual_display"]["state"] == "BLACKOUT" and man["player"]["manual_display"]["until_ms"]
    assert admin.get(f"/api/v1/players/{pid}/now").json()["state"] == "BLACKOUT"
    admin.post("/api/v1/players/display", json={"player_ids": [pid], "state": "SCHEDULE"})
    assert admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["player"]["manual_display"] is None


def test_emergency_override(admin):
    pid, tok = pair_player(admin, "Lobby")
    lay = admin.post("/api/v1/layouts", json={"name": "Evacuate", "document": {"elements": []}}).json()
    r = admin.post("/api/v1/emergency", json={"content_type": "layout", "layout_id": lay["id"], "all_players": True,
                                              "duration_minutes": 30})
    assert r.status_code == 201, r.text
    now = admin.get(f"/api/v1/players/{pid}/now").json()
    assert now["source"] == "emergency" and now["content_id"] == lay["id"]
    assert admin.delete("/api/v1/emergency").json()["cleared"] == 1


def test_schedule_conflicts_and_timeline(admin):
    pid, _ = pair_player(admin, "Lobby")
    p1 = admin.post("/api/v1/playlists", json={"name": "P1"}).json()
    p2 = admin.post("/api/v1/playlists", json={"name": "P2"}).json()
    _schedule(admin, "Morning", p1["id"], [pid], start_time="08:00", end_time="12:00")
    s2 = _schedule(admin, "Late morning", p2["id"], [pid], start_time="11:00", end_time="13:00")
    assert s2["conflicts"] and s2["conflicts"][0]["other_name"] == "Morning"
    today = date.today().isoformat()
    tl = admin.get(f"/api/v1/schedule-timeline?start={today}&end={today}").json()
    lane = tl["lanes"][0]
    assert len(lane["occurrences"]) == 2
    winners = [s for s in lane["segments"] if s["source"] == "schedule"]
    assert winners[-1]["schedule_id"] == s2["id"]  # newer wins the overlap


def test_schedule_validation(admin):
    pid, _ = pair_player(admin, "Lobby")
    bad = {"name": "x", "content_type": "playlist", "playlist_id": 999, "start_date": "2026-01-01", "player_ids": [pid]}
    assert admin.post("/api/v1/schedules", json=bad).status_code == 422
    bad2 = {"name": "x", "content_type": "blackout", "start_date": "2026-01-01", "end_date": "2025-01-01", "player_ids": [pid]}
    assert admin.post("/api/v1/schedules", json=bad2).status_code == 422
    ok = {"name": "Night", "content_type": "blackout", "start_date": "2026-01-01", "start_time": "22:00",
          "end_time": "06:00", "days_of_week": "43210", "player_ids": [pid]}
    r = admin.post("/api/v1/schedules", json=ok).json()
    assert r["days_of_week"] == "01234"


def test_copy_schedules_between_players(admin):
    a, _ = pair_player(admin, "A")
    b, tb = pair_player(admin, "B")
    pl = admin.post("/api/v1/playlists", json={"name": "P"}).json()
    _schedule(admin, "S", pl["id"], [a])
    assert admin.post("/api/v1/schedules/copy", json={"from_player_id": a, "to_player_ids": [b], "mode": "clone"}).json()["copied"] == 1
    assert len(admin.get("/api/v1/device/manifest", headers=dev(tb)).json()["schedules"]) == 1


def test_proof_of_play_and_reports(admin):
    pid, tok = pair_player(admin, "Lobby")
    m = upload_png(admin)
    started = datetime.now(timezone.utc) - timedelta(minutes=5)
    ev = {"uid": "e1", "content_type": "media", "media_id": m["id"], "name": "red", "started_at": started.isoformat(),
          "duration_ms": 10000}
    assert admin.post("/api/v1/device/events", headers=dev(tok), json={"events": [ev, ev]}).json()["accepted"] == 1
    assert admin.post("/api/v1/device/events", headers=dev(tok), json={"events": [ev]}).json()["accepted"] == 0
    q = f"start={(started - timedelta(hours=1)).isoformat()}&end={(started + timedelta(hours=1)).isoformat()}".replace("+", "%2B")
    rep = admin.get(f"/api/v1/reports/playback?{q}").json()
    assert rep["total_plays"] == 1 and rep["evidence"] == "confirmed" and rep["by_content"][0]["total_ms"] == 10000
    csv = admin.get(f"/api/v1/reports/playback.csv?{q}").text
    assert "Lobby" in csv and "confirmed" in csv


def test_layout_validation_and_optimistic_concurrency(admin):
    assert admin.post("/api/v1/layouts", json={"name": "x", "document": {"elements": [{"id": "1", "type": "bogus"}]}}).status_code == 422
    lay = admin.post("/api/v1/layouts", json={"name": "L", "document": {"elements": []}}).json()
    body = {"name": "L2", "document": {"elements": []}}
    assert admin.put(f"/api/v1/layouts/{lay['id']}", json=body, headers={"If-Match": "1"}).status_code == 200
    assert admin.put(f"/api/v1/layouts/{lay['id']}", json=body, headers={"If-Match": "1"}).status_code == 409


def test_templates_instantiate(admin):
    t = admin.get("/api/v1/templates").json()
    assert len(t) >= 10
    lay = admin.post("/api/v1/templates/instantiate", json={"key": t[0]["key"], "name": "From template"}).json()
    assert lay["document"]["elements"]


def test_approval_workflow_excludes_unapproved(admin):
    from conftest import login_as, make_user
    pid, tok = pair_player(admin, "Lobby")
    admin.put("/api/v1/settings", json={"values": {"require_approval": True}})
    make_user(admin, "editor1", "editor")
    login_as(admin, "editor1", "Passw0rdLong")
    pl = admin.post("/api/v1/playlists", json={"name": "Draft"}).json()
    assert pl["approval_status"] == "pending"
    _schedule(admin, "S", pl["id"], [pid])
    man = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    assert not man["schedules"] and any("not approved" in w for w in man["warnings"])
    login_as(admin, "admin", "Sup3rSecretPass")
    admin.post(f"/api/v1/playlists/{pl['id']}/approve")
    assert admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["schedules"]


def test_sync_group_in_manifest(admin):
    a, ta = pair_player(admin, "A")
    b, tb = pair_player(admin, "B")
    sg = admin.post("/api/v1/sync-groups", json={"name": "Wall", "player_ids": [a, b]}).json()
    ma = admin.get("/api/v1/device/manifest", headers=dev(ta)).json()["player"]["sync"]
    mb = admin.get("/api/v1/device/manifest", headers=dev(tb)).json()["player"]["sync"]
    assert ma == mb == {"group_id": sg["id"], "epoch_ms": sg["epoch_ms"]} and sg["epoch_ms"] % 60000 == 0


def test_push_datasource(admin):
    ds = admin.post("/api/v1/datasources", json={"name": "Carpark", "kind": "push", "config": {}}).json()
    url, key = ds["push_url"], ds["push_key"]
    admin.cookies.clear()
    assert admin.post(url, json={"free": 12}, headers={"X-Push-Key": "bad"}).status_code == 401
    r = admin.post(url, json={"free": 12, "total": 80}, headers={"X-Push-Key": key})
    assert r.json()["data"] == {"free": 12, "total": 80}
    r = admin.post(url + "?merge=1", json={"free": 9}, headers={"X-Push-Key": key})
    assert r.json()["data"] == {"free": 9, "total": 80}


def test_automation_trigger_with_api_key(admin):
    pid, tok = pair_player(admin, "Lobby")
    key = admin.post("/api/v1/api-keys", json={"name": "zap", "role": "editor"}).json()["key"]
    admin.cookies.clear()
    h = {"Authorization": f"Bearer {key}"}
    r = admin.post("/api/v1/integrations/trigger", headers=h, json={"action": "display", "all_players": True, "state": "BLACKOUT"})
    assert r.status_code == 200 and r.json()["updated"] == 1
    m = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    assert m["player"]["manual_display"]["state"] == "BLACKOUT"


def test_monitoring_endpoints(admin):
    pair_player(admin, "Lobby")
    ov = admin.get("/api/v1/monitoring/overview").json()
    assert ov["players_total"] == 1 and ov["players_online"] == 0
    assert len(admin.get("/api/v1/monitoring/wall").json()) == 1
    assert admin.get("/api/v1/system/status").json()["ffmpeg"] in (True, False)


def test_offline_detection_alerts(admin):
    from signmaster.db import session_scope
    from signmaster.jobs import check_offline_players
    from signmaster.models import Player
    pid, tok = pair_player(admin, "Lobby")
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={})
    with session_scope() as db:
        db.get(Player, pid).last_heartbeat_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    with session_scope() as db:
        assert check_offline_players(db) == [pid]
    assert any(a["kind"] == "player_offline" for a in admin.get("/api/v1/alerts").json())
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={})
    assert not any(a["kind"] == "player_offline" for a in admin.get("/api/v1/alerts").json())
