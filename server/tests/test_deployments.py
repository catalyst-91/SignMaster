from conftest import dev, pair_player, upload_png


def _heartbeat_active(admin, tok):
    v = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["version"]
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={"manifest_version": v, "deployment_status": "active"})
    return v


def test_preflight_reports_issues(admin):
    pid, tok = pair_player(admin, "Lobby")
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={"storage_free": 10, "cache_bytes": 0})
    m = upload_png(admin, size=(400, 400))
    pl = admin.post("/api/v1/playlists", json={"name": "P", "items": [{"item_type": "media", "media_id": m["id"]}]}).json()
    admin.post("/api/v1/schedules", json={"name": "S", "content_type": "playlist", "playlist_id": pl["id"],
                                          "start_date": "2026-01-01", "player_ids": [pid]})
    r = admin.post("/api/v1/deployments/preflight", json={"player_ids": [pid]}).json()
    assert not r["ok"] and any("Insufficient storage" in i["message"] for i in r["players"][0]["issues"])


def test_manual_publish_staged_rollout_and_rollback(admin):
    admin.put("/api/v1/settings", json={"values": {"auto_publish": False}})
    test_p, test_tok = pair_player(admin, "Test")
    other, other_tok = pair_player(admin, "Prod")
    v_test0 = _heartbeat_active(admin, test_tok)
    v_other0 = _heartbeat_active(admin, other_tok)
    pl = admin.post("/api/v1/playlists", json={"name": "New"}).json()
    admin.post("/api/v1/schedules", json={"name": "S", "content_type": "playlist", "playlist_id": pl["id"],
                                          "start_date": "2026-01-01", "player_ids": [test_p, other]})
    # auto-publish off: nothing changes for players yet
    assert admin.get("/api/v1/device/manifest", headers=dev(other_tok)).json()["version"] == v_other0
    r = admin.post("/api/v1/deployments/publish", json={"player_ids": [test_p, other], "test_player_ids": [test_p]}).json()
    rid = r["rollout_id"]
    assert admin.get("/api/v1/device/manifest", headers=dev(test_tok)).json()["version"] != v_test0
    assert admin.get("/api/v1/device/manifest", headers=dev(other_tok)).json()["version"] == v_other0
    # promotion blocked until the test player confirms activation
    assert admin.post(f"/api/v1/rollouts/{rid}/promote").status_code == 409
    _heartbeat_active(admin, test_tok)
    assert admin.post(f"/api/v1/rollouts/{rid}/promote").json()["status"] == "promoted"
    v_other1 = _heartbeat_active(admin, other_tok)
    assert v_other1 != v_other0
    # rollback the production player to its previous deployment
    rb = admin.post("/api/v1/deployments/rollback", json={"player_id": other}).json()
    assert rb["version"] == v_other0
    assert admin.get("/api/v1/device/manifest", headers=dev(other_tok)).json()["version"] == v_other0


def test_cancel_rollout_rolls_back_test_players(admin):
    admin.put("/api/v1/settings", json={"values": {"auto_publish": False}})
    a, ta = pair_player(admin, "A")
    b, _ = pair_player(admin, "B")
    v0 = _heartbeat_active(admin, ta)
    pl = admin.post("/api/v1/playlists", json={"name": "New"}).json()
    admin.post("/api/v1/schedules", json={"name": "S", "content_type": "playlist", "playlist_id": pl["id"],
                                          "start_date": "2026-01-01", "player_ids": [a, b]})
    rid = admin.post("/api/v1/deployments/publish", json={"player_ids": [a, b], "test_player_ids": [a]}).json()["rollout_id"]
    assert admin.get("/api/v1/device/manifest", headers=dev(ta)).json()["version"] != v0
    assert admin.post(f"/api/v1/rollouts/{rid}/cancel").json()["status"] == "cancelled"
    assert admin.get("/api/v1/device/manifest", headers=dev(ta)).json()["version"] == v0
