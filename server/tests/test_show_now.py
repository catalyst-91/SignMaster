"""Show this now: content on chosen screens for a set time, then back to the schedule."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from conftest import dev, login_as, make_user, pair_player


def _layout(admin, name="Guest welcome"):
    return admin.post("/api/v1/layouts", json={"name": name, "width": 1920, "height": 1080,
                                               "document": {"version": 1, "background": {}, "elements": []}}).json()


def test_show_now_reaches_the_manifest_and_beats_the_schedule(admin):
    pid, tok = pair_player(admin, "Lobby")
    other, otok = pair_player(admin, "Back office")
    pl = admin.post("/api/v1/playlists", json={"name": "Normal", "items": []}).json()
    admin.post("/api/v1/schedules", json={"name": "All day", "content_type": "playlist", "playlist_id": pl["id"],
                                          "start_date": "2026-01-01", "player_ids": [pid, other]})
    lay = _layout(admin)
    r = admin.post("/api/v1/players/show-now", json={"player_ids": [pid], "content_type": "layout",
                                                      "content_id": lay["id"], "minutes": 30})
    assert r.status_code == 200, r.text
    assert r.json()["updated"] == 1 and r.json()["name"] == "Guest welcome"

    m = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    t = m["player"]["takeover"]
    assert t["type"] == "layout" and t["id"] == lay["id"] and str(lay["id"]) in m["layouts"]
    left = t["until_ms"] / 1000 - datetime.now(timezone.utc).timestamp()
    assert 29 * 60 < left <= 30 * 60
    assert admin.get("/api/v1/device/manifest", headers=dev(otok)).json()["player"]["takeover"] is None

    now = admin.get(f"/api/v1/players/{pid}/now").json()
    assert now["source"] == "takeover" and now["content_id"] == lay["id"]
    later = (datetime.now(timezone.utc) + timedelta(minutes=31)).isoformat()
    assert admin.get(f"/api/v1/players/{pid}/now", params={"at": later}).json()["source"] == "schedule"

    active = admin.get("/api/v1/players/show-now/active").json()
    assert len(active) == 1 and active[0]["players"] == [{"id": pid, "name": "Lobby"}]

    assert admin.post("/api/v1/players/show-now/stop", json={"player_ids": [pid]}).json() == {"stopped": 1}
    assert admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["player"]["takeover"] is None
    assert admin.get("/api/v1/players/show-now/active").json() == []


def test_finished_show_now_is_tidied_and_checks(client, admin):
    pid, tok = pair_player(admin, "Lobby")
    lay = _layout(admin)
    w = lambda **b: admin.post("/api/v1/players/show-now", json={"content_type": "layout", "content_id": lay["id"],
                                                                   "minutes": 15, **b})
    assert w().status_code == 422  # no screens
    assert w(player_ids=[pid], minutes=0).status_code == 422
    assert admin.post("/api/v1/players/show-now", json={"player_ids": [pid], "content_type": "layout",
                                                         "content_id": 9999, "minutes": 5}).status_code == 404
    assert w(all_players=True).json()["updated"] == 1

    from signmaster.db import SessionLocal
    from signmaster.jobs import clear_finished_takeovers
    from signmaster.models import Player
    with SessionLocal() as db:
        p = db.get(Player, pid)
        p.takeover = {**p.takeover, "until": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()}
        db.commit()
        assert clear_finished_takeovers(db) == 1
        assert db.get(Player, pid).takeover is None

    admin.put("/api/v1/settings", json={"values": {"require_approval": True}})
    make_user(client, "editor3", "editor")
    login_as(client, "editor3", "Passw0rdLong")
    draft = _layout(client, "Draft")
    r = client.post("/api/v1/players/show-now", json={"player_ids": [pid], "content_type": "layout",
                                                       "content_id": draft["id"], "minutes": 5})
    assert r.status_code == 409 and "approval" in r.json()["detail"]
    from conftest import ADMIN
    login_as(client, ADMIN["username"], ADMIN["password"])
    make_user(client, "viewer3", "viewer")
    login_as(client, "viewer3", "Passw0rdLong")
    assert client.post("/api/v1/players/show-now", json={"player_ids": [pid], "content_type": "layout",
                                                          "content_id": lay["id"], "minutes": 5}).status_code == 403
