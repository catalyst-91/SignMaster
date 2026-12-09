"""Screen walls: one layout across several players (fast-food menu boards)."""
from __future__ import annotations

from conftest import dev, pair_player


def _three(admin):
    return [pair_player(admin, name=f"Menu {i}") for i in range(1, 4)]


def test_wall_sets_up_players_and_layout(admin):
    players = _three(admin)
    body = {"name": "Counter menu", "rows": 1, "cols": 3, "orientation": "portrait", "screen_w": 1080, "screen_h": 1920,
            "bezel_h_px": 20, "tiles": [{"row": 0, "col": i, "player_id": p[0]} for i, p in enumerate(players)]}
    r = admin.post("/api/v1/walls", json=body)
    assert r.status_code == 201, r.text
    w = r.json()
    assert (w["canvas_w"], w["canvas_h"]) == (3 * 1080 + 2 * 20, 1920)
    assert [t["player_name"] for t in w["tiles"]] == ["Menu 1", "Menu 2", "Menu 3"]

    m = admin.get("/api/v1/device/manifest", headers=dev(players[1][1])).json()
    wall = m["player"]["wall"]
    assert wall["enabled"] and wall["mode"] == "multi_player"
    assert (wall["rows"], wall["cols"], wall["row"], wall["col"], wall["bezel_h_px"]) == (1, 3, 0, 1, 20)
    assert m["player"]["orientation"] == "portrait"
    assert m["player"]["sync"]["group_id"] == w["sync_group_id"]

    # The wall gets a player group so content can be scheduled to every screen at once.
    groups = admin.get("/api/v1/groups").json()
    g = next(g for g in groups if g["id"] == w["group_id"])
    assert g["name"] == "Counter menu"

    r = admin.post(f"/api/v1/walls/{w['id']}/layout", json={})
    assert r.status_code == 201, r.text
    lay = r.json()
    assert (lay["width"], lay["height"]) == (3280, 1920)
    assert lay["document"]["wall_guides"]["cols"] == 3

    r = admin.post(f"/api/v1/walls/{w['id']}/identify")
    assert r.json()["sent"] == 3
    log = admin.get(f"/api/v1/players/{players[0][0]}/commands").json()
    assert any(c["command"] == "identify" and "screen 1 of 3" in c["payload"]["text"] for c in log)


def test_removing_a_screen_and_deleting_the_wall_clears_it(admin):
    players = _three(admin)
    tiles = [{"row": 0, "col": i, "player_id": p[0]} for i, p in enumerate(players)]
    w = admin.post("/api/v1/walls", json={"name": "Drive-thru", "cols": 3, "tiles": tiles}).json()
    tiles[2]["player_id"] = None
    r = admin.put(f"/api/v1/walls/{w['id']}", json={"name": "Drive-thru", "cols": 3, "tiles": tiles})
    assert r.status_code == 200, r.text
    m3 = admin.get("/api/v1/device/manifest", headers=dev(players[2][1])).json()
    assert not (m3["player"].get("wall") or {}).get("enabled")

    assert admin.delete(f"/api/v1/walls/{w['id']}").status_code == 200
    m1 = admin.get("/api/v1/device/manifest", headers=dev(players[0][1])).json()
    assert not (m1["player"].get("wall") or {}).get("enabled")
    assert admin.get("/api/v1/walls").json() == []
    assert all(g["id"] != w["group_id"] for g in admin.get("/api/v1/groups").json())


def test_wall_validation(admin):
    (p1, _), (p2, _) = pair_player(admin, name="A1"), pair_player(admin, name="B1")
    bad = admin.post("/api/v1/walls", json={"name": "x", "cols": 2, "tiles": [{"row": 0, "col": 2, "player_id": p1}]})
    assert bad.status_code == 422
    dup = admin.post("/api/v1/walls", json={"name": "x", "cols": 2, "tiles": [{"row": 0, "col": 0, "player_id": p1},
                                                                              {"row": 0, "col": 1, "player_id": p1}]})
    assert dup.status_code == 422
    ok = admin.post("/api/v1/walls", json={"name": "one", "cols": 2, "tiles": [{"row": 0, "col": 0, "player_id": p1}]})
    assert ok.status_code == 201
    taken = admin.post("/api/v1/walls", json={"name": "two", "cols": 2, "tiles": [{"row": 0, "col": 0, "player_id": p1}]})
    assert taken.status_code == 409
