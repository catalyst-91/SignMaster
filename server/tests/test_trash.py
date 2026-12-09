"""Recently deleted: deleted items hide, can be restored, and are removed after 30 days."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from conftest import ADMIN, dev, login_as, make_user, pair_player, upload_png


def test_delete_hides_restore_brings_back(admin):
    pid, tok = pair_player(admin, "Lobby")
    media = upload_png(admin)
    pl = admin.post("/api/v1/playlists", json={"name": "Lunch", "items": [
        {"item_type": "media", "media_id": media["id"], "duration_ms": 5000}]}).json()
    admin.post("/api/v1/schedules", json={"name": "All day", "content_type": "playlist", "playlist_id": pl["id"],
                                          "start_date": "2026-01-01", "player_ids": [pid]})
    assert str(pl["id"]) in admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["playlists"]

    assert admin.delete(f"/api/v1/playlists/{pl['id']}", params={"force": True}).status_code == 200
    assert all(p["id"] != pl["id"] for p in admin.get("/api/v1/playlists").json())
    assert admin.get(f"/api/v1/playlists/{pl['id']}").status_code == 404
    m = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    assert str(pl["id"]) not in m["playlists"]

    t = admin.get("/api/v1/trash").json()
    assert t["keep_days"] == 30 and [(i["kind"], i["name"]) for i in t["items"]] == [("playlist", "Lunch")]
    assert t["items"][0]["deleted_by"] == "admin"

    assert admin.post(f"/api/v1/trash/playlist/{pl['id']}/restore").json()["name"] == "Lunch"
    assert admin.get("/api/v1/trash").json()["items"] == []
    m = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    assert str(pl["id"]) in m["playlists"]  # the schedule never changed
    assert admin.post(f"/api/v1/trash/playlist/{pl['id']}/restore").status_code == 404

    # deleted media drops out of the library and out of the playlist on screen, then comes back
    admin.delete(f"/api/v1/media/{media['id']}", params={"force": True})
    assert all(x["id"] != media["id"] for x in admin.get("/api/v1/media").json())
    m = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    assert str(media["id"]) not in m["media"]
    assert admin.get(f"/api/v1/media/{media['id']}/thumbnail").status_code == 200  # still shown in Recently deleted
    admin.post(f"/api/v1/trash/media/{media['id']}/restore")
    assert str(media["id"]) in admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["media"]


def test_remove_for_good_and_after_30_days(client, admin):
    from signmaster.config import get_settings
    media = upload_png(admin, "keep.png", color=(10, 200, 10))
    other = upload_png(admin, "gone.png", color=(10, 10, 200))
    lay = admin.post("/api/v1/layouts", json={"name": "Old menu", "width": 1920, "height": 1080,
                                               "document": {"version": 1, "background": {}, "elements": []}}).json()
    admin.delete(f"/api/v1/layouts/{lay['id']}")
    admin.delete(f"/api/v1/media/{other['id']}")

    # editors can restore but not remove for good
    make_user(admin, "editor2", "editor")
    login_as(client, "editor2", "Passw0rdLong")
    assert client.get("/api/v1/trash").json()["can_purge"] is False
    assert client.delete(f"/api/v1/trash/layout/{lay['id']}").status_code == 403
    login_as(client, ADMIN["username"], ADMIN["password"])

    from signmaster.db import SessionLocal
    from signmaster.models import MediaAsset
    from signmaster import trash
    with SessionLocal() as db:
        path = get_settings().media_path / db.get(MediaAsset, other["id"]).path
        assert path.exists()
        assert trash.purge_expired(db) == 0  # too recent
        assert trash.purge_expired(db, datetime.now(timezone.utc) + timedelta(days=31)) == 2
        assert db.get(MediaAsset, other["id"]) is None and db.get(MediaAsset, media["id"]) is not None
    assert not path.exists()
    assert client.get("/api/v1/trash").json()["items"] == []

    admin.delete(f"/api/v1/media/{media['id']}")
    assert client.delete(f"/api/v1/trash/media/{media['id']}").status_code == 200
    assert client.get("/api/v1/trash").json()["items"] == []
    assert client.delete("/api/v1/trash").json()["removed"] == 0
