"""Quick search finds things by name, respects permissions and hides deleted items."""
from __future__ import annotations

from conftest import ADMIN, login_as, make_user, pair_player, upload_png


def test_quick_search(client, admin):
    pid, _ = pair_player(admin, "Cafe counter")
    lay = admin.post("/api/v1/layouts", json={"name": "Cafe breakfast", "width": 1920, "height": 1080,
                                               "document": {"version": 1, "background": {}, "elements": []}}).json()
    pl = admin.post("/api/v1/playlists", json={"name": "Cafe loop", "items": []}).json()
    upload_png(admin, "cafe-latte.png")
    admin.post("/api/v1/schedules", json={"name": "Cafe mornings", "content_type": "playlist", "playlist_id": pl["id"],
                                          "start_date": "2026-01-01", "player_ids": [pid]})

    r = admin.get("/api/v1/search", params={"q": "cafe"}).json()["results"]
    kinds = {x["kind"] for x in r}
    assert kinds == {"player", "layout", "playlist", "media", "schedule"}
    assert next(x for x in r if x["kind"] == "layout")["to"] == f"/studio/{lay['id']}"
    assert next(x for x in r if x["kind"] == "player")["to"] == f"/players?open={pid}"
    assert admin.get("/api/v1/search", params={"q": "  "}).json() == {"results": []}

    admin.delete(f"/api/v1/playlists/{pl['id']}", params={"force": True})
    assert "playlist" not in {x["kind"] for x in admin.get("/api/v1/search", params={"q": "cafe"}).json()["results"]}

    make_user(admin, "viewer2", "viewer")
    login_as(client, "viewer2", "Passw0rdLong")
    kinds = {x["kind"] for x in client.get("/api/v1/search", params={"q": "cafe"}).json()["results"]}
    assert kinds <= {"player", "layout", "playlist", "media", "schedule"}
    client.cookies.clear()
    assert client.get("/api/v1/search", params={"q": "cafe"}).status_code == 401
    login_as(client, ADMIN["username"], ADMIN["password"])
