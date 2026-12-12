"""WebP as a first-class format, PDF and PowerPoint uploads, and importing several files at once."""
import io
import shutil
from pathlib import Path

import pytest
from PIL import Image

from conftest import dev, pair_player, png_bytes
from signmaster.jobs import run_pending_jobs
from test_content_and_device import _schedule

HAS_POPPLER = shutil.which("pdftoppm") is not None
HAS_LIBREOFFICE = (shutil.which("soffice") or shutil.which("libreoffice")) is not None
PPTX = Path(__file__).parent / "fixtures" / "two-slides.pptx"


def webp_bytes(size=(640, 360), color=(20, 120, 200, 255), mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color[: len(mode)]).save(buf, "WEBP", quality=80)
    return buf.getvalue()


def animated_webp_bytes() -> bytes:
    buf = io.BytesIO()
    frames = [Image.new("RGB", (120, 80), c) for c in ("red", "green", "blue")]
    frames[0].save(buf, "WEBP", save_all=True, append_images=frames[1:], duration=200, loop=0)
    return buf.getvalue()


def pdf_bytes(n=3) -> bytes:
    buf = io.BytesIO()
    pages = [Image.new("RGB", (800, 450), c) for c in ("red", "green", "blue", "white")[:n]]
    pages[0].save(buf, format="PDF", save_all=True, append_images=pages[1:])
    return buf.getvalue()


def upload(client, *files, **data):
    r = client.post("/api/v1/media", files=[("files", f) for f in files], data=data)
    assert r.status_code == 201, r.text
    run_pending_jobs()
    return r.json()


def test_webp_is_kept_as_webp_with_a_fallback_copy(admin):
    m = upload(admin, ("photo.webp", webp_bytes(), "image/webp"))[0]
    got = admin.get(f"/api/v1/media/{m['id']}").json()
    assert got["status"] == "ready" and got["kind"] == "image" and got["mime"] == "image/webp"
    assert (got["width"], got["height"]) == (640, 360)
    assert admin.get(got["thumbnail_url"]).status_code == 200
    profiles = {v["profile"]: v for v in got["variants"]}
    assert "playback" not in profiles  # nothing to shrink, so players get the original WebP
    assert profiles["compat"]["mime"] == "image/jpeg"


def test_transparent_webp_fallback_is_png(admin):
    m = upload(admin, ("logo.webp", webp_bytes(color=(255, 0, 0, 0), mode="RGBA"), "image/webp"))[0]
    got = admin.get(f"/api/v1/media/{m['id']}").json()
    assert [v["mime"] for v in got["variants"] if v["profile"] == "compat"] == ["image/png"]


def test_animated_webp_stays_animated(admin):
    m = upload(admin, ("spinner.webp", animated_webp_bytes(), "image/webp"))[0]
    got = admin.get(f"/api/v1/media/{m['id']}").json()
    assert got["status"] == "ready"
    compat = [v for v in got["variants"] if v["profile"] == "compat"]
    assert compat and compat[0]["mime"] == "image/gif"
    assert not [v for v in got["variants"] if v["profile"] == "playback"]
    gif = admin.get(f"/api/v1/media/{m['id']}/file", params={"variant": compat[0]["id"]})
    with Image.open(io.BytesIO(gif.content)) as im:
        assert im.n_frames == 3


def test_oversized_webp_is_shrunk_to_a_smaller_webp(admin):
    m = upload(admin, ("huge.webp", webp_bytes(size=(5000, 1000)), "image/webp"))[0]
    got = admin.get(f"/api/v1/media/{m['id']}").json()
    pb = [v for v in got["variants"] if v["profile"] == "playback"]
    assert pb and pb[0]["mime"] == "image/webp" and pb[0]["width"] == 3840


def test_players_get_webp_only_if_they_decode_it(admin):
    m = upload(admin, ("photo.webp", webp_bytes(), "image/webp"))[0]
    pl = admin.post("/api/v1/playlists", json={"name": "Main", "items": [{"item_type": "media", "media_id": m["id"]}]}).json()
    pid, tok = pair_player(admin, "Lobby")
    _schedule(admin, "All day", pl["id"], [pid])
    # Players older than this release don't report image formats, so they get the JPEG copy.
    old = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["media"][str(m["id"])]
    assert old["mime"] == "image/jpeg" and "?variant=" in old["url"]
    r = admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={
        "capabilities": {"video_codecs": ["h264"], "image_formats": ["jpeg", "png", "gif", "webp"]}})
    assert r.status_code == 200, r.text
    new = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["media"][str(m["id"])]
    assert new["mime"] == "image/webp" and new["sha256"] == m["sha256"] and "?variant=" not in new["url"]
    assert admin.get(new["url"], headers=dev(tok)).headers["content-type"] == "image/webp"


def test_several_images_in_one_upload(admin):
    got = upload(admin, ("a.webp", webp_bytes(color=(1, 2, 3, 255)), "image/webp"),
                 ("b.png", png_bytes((9, 9, 9)), "image/png"),
                 ("c.jpg", png_bytes((7, 7, 7)), "image/jpeg"))
    assert [g["name"] for g in got] == ["a", "b", "c"] and all(g.get("error") is None and g["id"] for g in got)


@pytest.mark.skipif(not HAS_POPPLER, reason="poppler not installed")
def test_pdf_upload_becomes_page_images_and_a_playlist(admin):
    f = admin.post("/api/v1/media-folders", json={"name": "Menus"}).json()
    m = upload(admin, ("Lunch menu.pdf", pdf_bytes(3), "application/pdf"), folder_id=str(f["id"]), page_seconds="12")[0]
    got = admin.get(f"/api/v1/media/{m['id']}").json()
    assert got["status"] == "ready" and got["kind"] == "pdf", got.get("error")
    meta = got["meta"]
    assert meta["pages"] == 3 and len(meta["page_ids"]) == 3 and got["thumbnail_url"]
    pages = [admin.get(f"/api/v1/media/{i}").json() for i in meta["page_ids"]]
    assert [p["name"] for p in pages] == ["Lunch menu page 1", "Lunch menu page 2", "Lunch menu page 3"]
    assert all(p["kind"] == "image" and p["status"] == "ready" and p["folder_id"] == f["id"] for p in pages)
    pl = admin.get(f"/api/v1/playlists/{meta['playlist_id']}").json()
    assert pl["name"] == "Lunch menu"
    assert [i["media_id"] for i in pl["items"]] == meta["page_ids"]
    assert {i["duration_ms"] for i in pl["items"]} == {12000}


@pytest.mark.skipif(not HAS_POPPLER, reason="poppler not installed")
def test_replacing_a_pdf_refreshes_the_same_playlist(admin):
    m = upload(admin, ("deck.pdf", pdf_bytes(2), "application/pdf"))[0]
    first = admin.get(f"/api/v1/media/{m['id']}").json()["meta"]
    r = admin.post(f"/api/v1/media/{m['id']}/replace", files={"file": ("deck.pdf", pdf_bytes(4), "application/pdf")})
    assert r.status_code == 200, r.text
    run_pending_jobs()
    after = admin.get(f"/api/v1/media/{m['id']}").json()["meta"]
    assert after["pages"] == 4 and after["playlist_id"] == first["playlist_id"]
    assert len(admin.get(f"/api/v1/playlists/{first['playlist_id']}").json()["items"]) == 4


@pytest.mark.skipif(not HAS_POPPLER, reason="poppler not installed")
def test_pdf_upload_without_a_playlist(admin):
    m = upload(admin, ("flyer.pdf", pdf_bytes(2), "application/pdf"), make_playlist="false")[0]
    meta = admin.get(f"/api/v1/media/{m['id']}").json()["meta"]
    assert meta["pages"] == 2 and meta["playlist_id"] is None


@pytest.mark.skipif(not HAS_POPPLER, reason="poppler not installed")
def test_approving_a_pdf_approves_its_pages_and_playlist(client, admin):
    admin.put("/api/v1/settings", json={"values": {"require_approval": True}})
    from conftest import ADMIN, login_as, make_user
    make_user(client, "editor1", "editor")
    login_as(client, "editor1", "Passw0rdLong")
    m = upload(client, ("deck.pdf", pdf_bytes(2), "application/pdf"))[0]
    login_as(client, ADMIN["username"], ADMIN["password"])
    meta = client.get(f"/api/v1/media/{m['id']}").json()["meta"]
    assert client.get(f"/api/v1/media/{meta['page_ids'][0]}").json()["approval_status"] == "pending"
    assert client.post(f"/api/v1/media/{m['id']}/approve").status_code == 200
    assert {client.get(f"/api/v1/media/{i}").json()["approval_status"] for i in meta["page_ids"]} == {"approved"}
    assert client.get(f"/api/v1/playlists/{meta['playlist_id']}").json()["approval_status"] == "approved"


@pytest.mark.skipif(not (HAS_POPPLER and HAS_LIBREOFFICE), reason="LibreOffice or poppler not installed")
def test_powerpoint_upload_becomes_slide_images_and_a_playlist(admin):
    m = upload(admin, ("Foyer welcome.pptx", PPTX.read_bytes(),
                       "application/vnd.openxmlformats-officedocument.presentationml.presentation"))[0]
    got = admin.get(f"/api/v1/media/{m['id']}").json()
    assert got["kind"] == "presentation" and got["status"] == "ready", got.get("error")
    assert got["meta"]["pages"] == 2
    page = admin.get(f"/api/v1/media/{got['meta']['page_ids'][0]}").json()
    assert page["name"] == "Foyer welcome slide 1" and page["width"] == 1920 and page["height"] == 1080
    assert len(admin.get(f"/api/v1/playlists/{got['meta']['playlist_id']}").json()["items"]) == 2


def test_powerpoint_without_libreoffice_says_what_to_do(admin, monkeypatch):
    from signmaster import documents
    monkeypatch.setattr(documents, "_soffice", lambda: None)
    monkeypatch.setattr(documents, "_pdftoppm", lambda: "/usr/bin/pdftoppm")
    m = upload(admin, ("deck.pptx", PPTX.read_bytes(), "application/octet-stream"))[0]
    got = admin.get(f"/api/v1/media/{m['id']}").json()
    assert got["status"] == "error" and "LibreOffice" in got["error"] and "PDF" in got["error"]
    assert admin.get("/api/v1/import/formats").json() == {"pdf": True, "slides": False}


@pytest.mark.skipif(not HAS_POPPLER, reason="poppler not installed")
def test_design_import_takes_several_files_into_one_playlist(admin):
    files = [("files", ("cover.webp", webp_bytes(), "image/webp")),
             ("files", ("menu.pdf", pdf_bytes(2), "application/pdf")),
             ("files", ("close.png", png_bytes(), "image/png"))]
    if HAS_LIBREOFFICE:
        files.append(("files", ("deck.pptx", PPTX.read_bytes(), "application/octet-stream")))
    r = admin.post("/api/v1/import/design", files=files, data={"name": "Foyer loop", "page_seconds": "6"})
    assert r.status_code == 201, r.text
    body = r.json()
    expected = 4 + (2 if HAS_LIBREOFFICE else 0)
    assert body["pages"] == expected and body["playlist_id"]
    pl = admin.get(f"/api/v1/playlists/{body['playlist_id']}").json()
    assert pl["name"] == "Foyer loop" and [i["layout_id"] for i in pl["items"]] == body["layout_ids"]
    names = [admin.get(f"/api/v1/layouts/{i}").json()["name"] for i in body["layout_ids"]]
    assert names[0] == "Foyer loop 1" and names[-1] == f"Foyer loop {expected}"


def test_design_import_rejects_unknown_files_by_name(admin):
    r = admin.post("/api/v1/import/design", files=[("files", ("ok.png", png_bytes(), "image/png")),
                                                   ("files", ("notes.docx", b"PK", "application/octet-stream"))])
    assert r.status_code == 422 and "notes.docx" in r.json()["detail"]
