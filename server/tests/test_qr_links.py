"""QR codes that count scans: short links redirect, count once per phone per few seconds, by day."""
from __future__ import annotations

from conftest import login_as, make_user


def test_qr_link_counts_and_redirects(client, admin):
    assert admin.post("/api/v1/qr-links", json={"name": "Bad", "target_url": "javascript:alert(1)"}).status_code == 422
    r = admin.post("/api/v1/qr-links", json={"name": "Lunch menu", "target_url": "https://example.com/menu?x=1"})
    assert r.status_code == 201, r.text
    link = r.json()
    assert len(link["code"]) == 7 and link["short_url"].endswith(f"/q/{link['code']}")
    assert link["scans"] == {"today": 0, "week": 0, "month": 0, "all": 0}

    s = client.get(f"/q/{link['code']}", follow_redirects=False)
    assert s.status_code == 302 and s.headers["location"] == "https://example.com/menu?x=1"
    client.get(f"/q/{link['code'].upper()}", follow_redirects=False)  # the same phone again straight away
    rows = admin.get("/api/v1/qr-links").json()
    assert rows[0]["scans"]["today"] == 1 and rows[0]["scans"]["all"] == 1

    from signmaster.ratelimit import limiter
    limiter._hits.clear()
    client.get(f"/q/{link['code']}", follow_redirects=False)
    days = admin.get(f"/api/v1/qr-links/{link['id']}/scans", params={"days": 7}).json()["days"]
    assert len(days) == 7 and days[-1]["count"] == 2 and sum(d["count"] for d in days) == 2

    # change where it goes without reprinting the code, then turn it off
    admin.put(f"/api/v1/qr-links/{link['id']}", json={"name": "Lunch menu", "target_url": "https://example.com/winter"})
    limiter._hits.clear()
    assert client.get(f"/q/{link['code']}", follow_redirects=False).headers["location"] == "https://example.com/winter"
    admin.put(f"/api/v1/qr-links/{link['id']}", json={"name": "Lunch menu", "target_url": "https://example.com/winter", "active": False})
    off = client.get(f"/q/{link['code']}", follow_redirects=False)
    assert off.status_code == 404 and "isn't in use" in off.text
    assert client.get("/q/nothere", follow_redirects=False).status_code == 404

    make_user(admin, "viewer2", "viewer")
    login_as(client, "viewer2", "Passw0rdLong")
    assert client.get("/api/v1/qr-links").status_code == 200
    assert client.post("/api/v1/qr-links", json={"name": "X", "target_url": "https://example.com"}).status_code == 403
    assert client.delete(f"/api/v1/qr-links/{link['id']}").status_code == 403
