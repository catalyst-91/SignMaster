"""Uploading from a phone, then showing it now or putting it on the schedule."""
import shutil
from datetime import date

import pytest

from conftest import ADMIN, dev, login_as, make_user, pair_player, png_bytes
from signmaster.jobs import run_pending_jobs
from test_uploads_documents import pdf_bytes, webp_bytes


def up(client, *files):
    r = client.post("/api/v1/media", files=[("files", f) for f in files])
    assert r.status_code == 201, r.text
    run_pending_jobs()
    return [x["id"] for x in r.json()]


def test_summary_says_what_the_phone_may_do(admin):
    pair_player(admin, "Foyer")
    s = admin.get("/api/v1/phone/summary").json()
    assert s["can"]["upload"] and s["can"]["schedule"] and [x["name"] for x in s["screens"]] == ["Foyer"]


def test_one_photo_shows_now_on_a_chosen_screen(admin):
    a, ta = pair_player(admin, "Foyer")
    b, _ = pair_player(admin, "Cafe")
    [mid] = up(admin, ("IMG_0042.jpg", png_bytes(), "image/jpeg"))
    r = admin.post("/api/v1/phone/publish", json={"media_ids": [mid], "action": "show_now", "player_ids": [a], "minutes": 15})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["content_type"] == "media" and body["content_id"] == mid and body["updated"] == 1
    assert admin.get(f"/api/v1/players/{a}").json()["takeover"]["id"] == mid
    assert not admin.get(f"/api/v1/players/{b}").json().get("takeover")
    assert str(mid) in admin.get("/api/v1/device/manifest", headers=dev(ta)).json()["media"]


def test_several_files_become_a_playlist_on_the_schedule(admin):
    a, ta = pair_player(admin, "Foyer")
    ids = up(admin, ("one.webp", webp_bytes(), "image/webp"), ("two.png", png_bytes((1, 2, 3)), "image/png"))
    r = admin.post("/api/v1/phone/publish", json={"media_ids": ids, "action": "schedule", "name": "Open day",
                                                  "seconds": 7, "player_ids": [a], "start_time": "09:00", "end_time": "17:00",
                                                  "days_of_week": "56"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["content_type"] == "playlist" and body["name"] == "Open day"
    pl = admin.get(f"/api/v1/playlists/{body['content_id']}").json()
    assert [i["media_id"] for i in pl["items"]] == ids and {i["duration_ms"] for i in pl["items"]} == {7000}
    sc = admin.get(f"/api/v1/schedules/{body['schedule_id']}").json()
    assert sc["start_date"] == date.today().isoformat() and sc["start_time"] == "09:00" and sc["days_of_week"] == "56"
    assert sc["player_ids"] == [a] and sc["playlist_id"] == body["content_id"]
    assert str(body["content_id"]) in admin.get("/api/v1/device/manifest", headers=dev(ta)).json()["playlists"]


def test_all_screens(admin):
    a, _ = pair_player(admin, "Foyer")
    b, _ = pair_player(admin, "Cafe")
    [mid] = up(admin, ("x.png", png_bytes(), "image/png"))
    r = admin.post("/api/v1/phone/publish", json={"media_ids": [mid], "action": "show_now", "all_players": True})
    assert r.json()["updated"] == 2
    r = admin.post("/api/v1/phone/publish", json={"media_ids": [mid], "action": "schedule", "all_players": True})
    assert sorted(admin.get(f"/api/v1/schedules/{r.json()['schedule_id']}").json()["player_ids"]) == sorted([a, b])


@pytest.mark.skipif(not shutil.which("pdftoppm"), reason="poppler not installed")
def test_a_pdf_from_the_phone_plays_its_pages(admin):
    a, _ = pair_player(admin, "Foyer")
    [mid] = up(admin, ("menu.pdf", pdf_bytes(3), "application/pdf"))
    body = admin.post("/api/v1/phone/publish", json={"media_ids": [mid], "action": "show_now", "player_ids": [a]}).json()
    assert body["content_type"] == "playlist"
    pages = admin.get(f"/api/v1/media/{mid}").json()["meta"]["page_ids"]
    assert [i["media_id"] for i in admin.get(f"/api/v1/playlists/{body['content_id']}").json()["items"]] == pages


def test_needs_a_screen_and_ready_files(admin):
    [mid] = up(admin, ("x.png", png_bytes(), "image/png"))
    r = admin.post("/api/v1/phone/publish", json={"media_ids": [mid], "action": "show_now"})
    assert r.status_code == 422 and "screen" in r.json()["detail"]
    pid, _ = pair_player(admin, "Foyer")
    r = admin.post("/api/v1/media", files=[("files", ("late.png", png_bytes((5, 5, 5)), "image/png"))])
    waiting = r.json()[0]["id"]  # not processed yet
    r = admin.post("/api/v1/phone/publish", json={"media_ids": [waiting], "action": "show_now", "player_ids": [pid]})
    assert r.status_code == 409 and "still being processed" in r.json()["detail"]


def test_permissions_and_approval(client, admin):
    pid, _ = pair_player(client, "Foyer")
    admin.put("/api/v1/settings", json={"values": {"require_approval": True}})
    make_user(client, "editor1", "editor")
    login_as(client, "editor1", "Passw0rdLong")
    [mid] = up(client, ("x.png", png_bytes(), "image/png"))
    # Editors can show and schedule, but their upload waits for approval first.
    r = client.post("/api/v1/phone/publish", json={"media_ids": [mid], "action": "show_now", "player_ids": [pid]})
    assert r.status_code == 409 and "approval" in r.json()["detail"]
    r = client.post("/api/v1/phone/publish", json={"media_ids": [mid], "action": "schedule", "player_ids": [pid]})
    assert r.status_code == 200, r.text  # it plays once approved
    login_as(client, ADMIN["username"], ADMIN["password"])
    make_user(client, "viewer1", "viewer")
    login_as(client, "viewer1", "Passw0rdLong")
    r = client.post("/api/v1/phone/publish", json={"media_ids": [mid], "action": "schedule", "player_ids": [pid]})
    assert r.status_code == 403
