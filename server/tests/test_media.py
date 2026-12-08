import subprocess
import shutil

import pytest

from conftest import upload_png
from signmaster.jobs import run_pending_jobs

HAS_FFMPEG = shutil.which("ffmpeg") is not None


def test_image_upload_metadata_thumbnail_and_dedupe(admin):
    m = upload_png(admin, size=(320, 200))
    got = admin.get(f"/api/v1/media/{m['id']}").json()
    assert got["status"] == "ready" and got["width"] == 320 and got["height"] == 200 and got["kind"] == "image"
    assert admin.get(got["thumbnail_url"]).status_code == 200
    dup = admin.post("/api/v1/media", files=[("files", ("copy.png", __import__("conftest").png_bytes(size=(320, 200)), "image/png"))]).json()[0]
    assert dup["duplicate"] is True and dup["id"] == m["id"]


def test_rejects_unsupported_type(admin):
    r = admin.post("/api/v1/media", files=[("files", ("evil.exe", b"MZ...", "application/octet-stream"))]).json()
    assert r[0]["error"]


def test_large_image_gets_resized_playback_variant(admin):
    m = upload_png(admin, size=(5000, 1000))
    got = admin.get(f"/api/v1/media/{m['id']}").json()
    v = [x for x in got["variants"] if x["profile"] == "playback"]
    assert v and v[0]["width"] == 3840


def test_search_tags_and_folders(admin):
    f = admin.post("/api/v1/media-folders", json={"name": "Menus"}).json()
    m = upload_png(admin, name="burger-menu.png")
    admin.patch(f"/api/v1/media/{m['id']}", json={"tags": ["food", "lunch"], "folder_id": f["id"]})
    assert len(admin.get("/api/v1/media?q=burger").json()) == 1
    assert len(admin.get("/api/v1/media?tag=food").json()) == 1
    assert len(admin.get(f"/api/v1/media?folder_id={f['id']}").json()) == 1
    assert admin.get("/api/v1/media?q=nothing").json() == []


def test_delete_warns_when_in_use(admin):
    m = upload_png(admin)
    pl = admin.post("/api/v1/playlists", json={"name": "P", "items": [{"item_type": "media", "media_id": m["id"]}]}).json()
    r = admin.delete(f"/api/v1/media/{m['id']}")
    assert r.status_code == 409 and r.json()["detail"]["usage"]["playlists"][0]["id"] == pl["id"]
    assert admin.delete(f"/api/v1/media/{m['id']}?force=true").status_code == 200


def test_versioning_replace(admin):
    m = upload_png(admin)
    from conftest import png_bytes
    r = admin.post(f"/api/v1/media/{m['id']}/replace", files={"file": ("v2.png", png_bytes((0, 255, 0)), "image/png")})
    assert r.json()["version"] == 2
    run_pending_jobs()
    got = admin.get(f"/api/v1/media/{m['id']}").json()
    assert [v["version"] for v in got["versions"]] == [2, 1] and got["status"] == "ready"


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")
def test_video_probe_thumbnail_and_transcode(admin, tmp_path):
    src = tmp_path / "clip.avi"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=2",
                    "-c:v", "mpeg4", str(src)], check=True)
    r = admin.post("/api/v1/media", files=[("files", ("clip.avi", src.read_bytes(), "video/x-msvideo"))])
    mid = r.json()[0]["id"]
    run_pending_jobs()
    got = admin.get(f"/api/v1/media/{mid}").json()
    assert got["status"] == "ready", got
    assert got["codecs"]["video_codec"] == "mpeg4" and 1900 <= got["duration_ms"] <= 2100
    assert got["thumbnail_url"]
    pb = [v for v in got["variants"] if v["profile"] == "playback"]
    assert pb and pb[0]["mime"] == "video/mp4"  # transcoded to H.264 for device compatibility


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")
def test_h264_mp4_not_transcoded(admin, tmp_path):
    src = tmp_path / "ok.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=1",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src)], check=True)
    mid = admin.post("/api/v1/media", files=[("files", ("ok.mp4", src.read_bytes(), "video/mp4"))]).json()[0]["id"]
    run_pending_jobs()
    got = admin.get(f"/api/v1/media/{mid}").json()
    assert got["codecs"]["video_codec"] == "h264" and got["variants"] == []


def test_design_import_png_and_pdf(client, admin):
    from conftest import png_bytes
    r = client.post("/api/v1/import/design", files={"file": ("poster.png", png_bytes(), "image/png")}, data={"name": "Poster"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["pages"] == 1 and body["playlist_id"] is None
    lay = client.get(f"/api/v1/layouts/{body['layout_ids'][0]}").json()
    el = lay["document"]["elements"][0]
    assert el["type"] == "image" and el["props"]["media_id"]
    assert max(lay["width"], lay["height"]) == 1920

    import shutil
    if not shutil.which("pdftoppm"):
        import pytest
        pytest.skip("poppler not installed")
    # two-page PDF made with Pillow
    import io
    from PIL import Image
    buf = io.BytesIO()
    pages = [Image.new("RGB", (800, 450), c) for c in ("red", "blue")]
    pages[0].save(buf, format="PDF", save_all=True, append_images=pages[1:])
    r = client.post("/api/v1/import/design", files={"file": ("deck.pdf", buf.getvalue(), "application/pdf")}, data={"page_seconds": "8"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["pages"] == 2 and body["playlist_id"]
    pl = client.get(f"/api/v1/playlists/{body['playlist_id']}").json()
    assert [i["layout_id"] for i in pl["items"]] == body["layout_ids"]
    assert pl["items"][0]["duration_ms"] == 8000


def test_qr_preview(client, admin):
    r = client.get("/api/v1/tools/qr.svg", params={"data": "https://example.com"})
    assert r.status_code == 200 and r.text.lstrip().startswith("<svg")
