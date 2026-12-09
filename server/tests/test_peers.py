"""Site-local sharing: players at a site learn which other players share their cache."""
from __future__ import annotations

from conftest import dev, pair_player


def _site(admin, name, sharing):
    r = admin.post("/api/v1/sites", json={"name": name, "options": {"local_sharing": sharing}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _move(admin, pid, site_id):
    r = admin.patch(f"/api/v1/players/{pid}", json={"site_id": site_id})
    assert r.status_code == 200, r.text


def test_players_at_a_sharing_site_find_each_other(admin):
    shop = _site(admin, "Shop", True)
    a, ta = pair_player(admin, "Back office PC")
    b, tb = pair_player(admin, "Window")
    c, tc = pair_player(admin, "Other site")
    _move(admin, a, shop)
    _move(admin, b, shop)

    r = admin.post("/api/v1/device/heartbeat", headers=dev(ta), json={
        "peer": {"port": 8788, "addresses": ["192.168.1.20", "203.0.113.5", "127.0.0.1", "fe80::1", "nonsense"], "files": 12}})
    sh_a = r.json()["sharing"]
    assert sh_a["enabled"] and sh_a["peers"] == []  # nobody else is sharing yet

    sh_b = admin.post("/api/v1/device/heartbeat", headers=dev(tb), json={}).json()["sharing"]
    assert sh_b["enabled"] and sh_b["key"] == sh_a["key"] and len(sh_b["key"]) == 40
    assert sh_b["peers"] == [{"id": a, "name": "Back office PC", "urls": ["http://192.168.1.20:8788"], "files": 12}]

    # A player at a site without sharing gets nothing, and no key.
    assert admin.post("/api/v1/device/heartbeat", headers=dev(tc), json={}).json()["sharing"] == {"enabled": False}

    site = next(s for s in admin.get("/api/v1/sites").json() if s["id"] == shop)
    assert site["sharing"] == {"enabled": True, "sharing_players": 1, "peer_bytes": 0}

    # Bad reports are dropped: public addresses only, or a privileged port.
    admin.post("/api/v1/device/heartbeat", headers=dev(ta), json={"peer": {"port": 80, "addresses": ["192.168.1.20"]}})
    assert admin.post("/api/v1/device/heartbeat", headers=dev(tb), json={}).json()["sharing"]["peers"] == []
    admin.post("/api/v1/device/heartbeat", headers=dev(ta), json={"peer": {"port": 8788, "addresses": ["8.8.8.8"]}})
    assert admin.post("/api/v1/device/heartbeat", headers=dev(tb), json={}).json()["sharing"]["peers"] == []


def test_keys_differ_by_site_and_sharing_can_be_turned_off(admin):
    s1, s2 = _site(admin, "North", True), _site(admin, "South", True)
    a, ta = pair_player(admin, "N1")
    b, tb = pair_player(admin, "S1")
    _move(admin, a, s1)
    _move(admin, b, s2)
    ka = admin.post("/api/v1/device/heartbeat", headers=dev(ta), json={}).json()["sharing"]["key"]
    kb = admin.post("/api/v1/device/heartbeat", headers=dev(tb), json={}).json()["sharing"]["key"]
    assert ka != kb
    assert admin.put(f"/api/v1/sites/{s1}", json={"name": "North", "options": {"local_sharing": False}}).status_code == 200
    assert admin.post("/api/v1/device/heartbeat", headers=dev(ta), json={}).json()["sharing"] == {"enabled": False}
