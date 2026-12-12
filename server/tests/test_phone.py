"""The phone app's summary: what needs attention, with what each person may do about it."""
from __future__ import annotations

from conftest import dev, login_as, make_user, pair_player, upload_png


def test_summary_lists_offline_players_broadcasts_switches_and_approvals(client, admin):
    pid, tok = pair_player(admin, "Lobby")
    pair_player(admin, "Window")
    assert client.post("/api/v1/device/heartbeat", headers=dev(tok), json={"status": {}}).status_code == 200
    sw = admin.post("/api/v1/conditions", json={"name": "Happy hour", "kind": "switch", "config": {}}).json()
    admin.post("/api/v1/broadcasts", json={"title": "Fire drill", "message": "Practice only", "level": "warning"})
    admin.put("/api/v1/settings", json={"values": {"require_approval": True}})

    s = admin.get("/api/v1/phone/summary").json()
    assert s["players"]["total"] == 2 and s["players"]["online"] == 1
    assert [p["name"] for p in s["players"]["attention"]] == ["Window"]
    assert s["broadcasts"][0]["title"] == "Fire drill"
    assert s["switches"] == [{"id": sw["id"], "name": "Happy hour", "state": False, "on_until": None}]
    assert all(s["can"].values()) and s["presets"]
    assert {x["name"] for x in s["screens"]} == {"Lobby", "Window"} and s["showing"] == []

    make_user(client, "editor2", "editor")
    login_as(client, "editor2", "Passw0rdLong")
    upload_png(client, "new-promo.png")
    login_as(client, "editor2", "Passw0rdLong")
    e = client.get("/api/v1/phone/summary").json()
    assert e["can"] == {"broadcast": True, "commands": True, "reboot": False, "switches": True, "approve": False,
                        "upload": True, "schedule": True}
    assert e["pending"] == []

    make_user(admin_login(client), "viewer2", "viewer")
    login_as(client, "viewer2", "Passw0rdLong")
    v = client.get("/api/v1/phone/summary").json()
    assert not v["can"]["broadcast"] and v["presets"] == [] and not v["can"]["switches"]
    assert not v["can"]["upload"] and not v["can"]["schedule"]
    assert client.post("/api/v1/broadcasts", json={"title": "x"}).status_code == 403

    admin_login(client)
    a = client.get("/api/v1/phone/summary").json()
    assert [(x["kind"], x["name"]) for x in a["pending"]] == [("media", "new-promo")]
    assert a["pending"][0]["thumbnail"]


def admin_login(client):
    from conftest import ADMIN
    login_as(client, ADMIN["username"], ADMIN["password"])
    return client
