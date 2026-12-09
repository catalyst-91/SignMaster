"""Preview links play one layout without signing in, collect feedback, expire and can be stopped."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from conftest import ADMIN, login_as, make_user, upload_png


def _layout(admin, media_id):
    doc = {"version": 1, "background": {}, "elements": [
        {"id": "a", "type": "image", "x": 0, "y": 0, "w": 100, "h": 100, "props": {"media_id": media_id}},
        {"id": "b", "type": "text", "x": 0, "y": 0, "w": 100, "h": 100, "props": {"text": "Autumn menu"}}]}
    return admin.post("/api/v1/layouts", json={"name": "Autumn menu", "width": 1920, "height": 1080, "document": doc}).json()


def test_preview_link_plays_without_signing_in(client, admin):
    img = upload_png(admin, "pumpkin.png")
    other = upload_png(admin, "secret.png", color=(1, 2, 3))
    lay = _layout(admin, img["id"])
    admin.put("/api/v1/settings", json={"values": {"require_approval": True}})

    r = admin.post(f"/api/v1/layouts/{lay['id']}/preview-links", json={"days": 3, "note": "For Sam"})
    assert r.status_code == 201, r.text
    link = r.json()
    token = link["token"]
    assert link["path"] == f"/preview/{token}" and link["state"] == "active" and link["note"] == "For Sam"

    client.cookies.clear()
    p = client.get(f"/api/v1/preview/{token}")
    assert p.status_code == 200, p.text
    p = p.json()
    assert p["layout"]["name"] == "Autumn menu"  # shown even though it isn't approved yet
    assert list(p["media"]) == [str(img["id"])]
    url = p["media"][str(img["id"])]["url"]
    assert client.get(url).status_code == 200
    assert client.get(f"/api/v1/preview/{token}/media/{other['id']}").status_code == 404
    assert client.get("/api/v1/preview/pv_nope").status_code == 404
    assert client.get(f"/api/v1/layouts/{lay['id']}").status_code == 401

    assert client.post(f"/api/v1/preview/{token}/feedback", json={"verdict": "maybe", "name": "Sam"}).status_code == 422
    fb = client.post(f"/api/v1/preview/{token}/feedback", json={"verdict": "changes", "name": "Sam", "comment": "Bigger prices"})
    assert fb.status_code == 200 and fb.json()["feedback"][0]["comment"] == "Bigger prices"

    login_as(client, ADMIN["username"], ADMIN["password"])
    rows = client.get(f"/api/v1/layouts/{lay['id']}/preview-links").json()
    assert rows[0]["views"] == 1 and rows[0]["feedback"][0]["verdict"] == "changes" and "token" not in rows[0]

    assert client.delete(f"/api/v1/preview-links/{link['id']}").json()["state"] == "revoked"
    assert client.get(f"/api/v1/preview/{token}").status_code == 404


def test_preview_link_expiry_and_permissions(client, admin):
    lay = _layout(admin, upload_png(admin)["id"])
    assert admin.post(f"/api/v1/layouts/{lay['id']}/preview-links", json={"days": 31}).status_code == 422
    token = admin.post(f"/api/v1/layouts/{lay['id']}/preview-links", json={"days": 1}).json()["token"]

    from signmaster.db import SessionLocal
    from signmaster.models import PreviewLink
    with SessionLocal() as db:
        link = db.query(PreviewLink).one()
        link.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert admin.get(f"/api/v1/preview/{token}").status_code == 410

    make_user(admin, "viewer2", "viewer")
    login_as(client, "viewer2", "Passw0rdLong")
    assert client.post(f"/api/v1/layouts/{lay['id']}/preview-links", json={"days": 1}).status_code == 403
    assert client.get(f"/api/v1/layouts/{lay['id']}/preview-links").json()[0]["state"] == "expired"
    login_as(client, ADMIN["username"], ADMIN["password"])

    # a deleted layout stops its links
    token2 = client.post(f"/api/v1/layouts/{lay['id']}/preview-links", json={"days": 1}).json()["token"]
    client.delete(f"/api/v1/layouts/{lay['id']}")
    assert client.get(f"/api/v1/preview/{token2}").status_code == 404
