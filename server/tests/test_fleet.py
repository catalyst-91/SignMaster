"""Server profiles (failover addresses), on-screen display settings and launch on startup."""
from conftest import dev, login_as, make_user, pair_player

from signmaster import fleet


def manifest(c, tok):
    return c.get("/api/v1/device/manifest", headers=dev(tok)).json()


def test_no_profiles_means_no_server_list(admin):
    _, tok = pair_player(admin, "Lobby")
    assert manifest(admin, tok)["player"]["servers"] is None


def test_profile_assignment_order_player_then_site_then_default(admin):
    site = admin.post("/api/v1/sites", json={"name": "Convention centre", "timezone": "Australia/Sydney"}).json()
    d = admin.post("/api/v1/system/server-profiles", json={"name": "Head office", "primary_url": "http://10.0.0.5:8080",
                                                          "secondary_url": "http://10.0.0.6:8080/", "is_default": True})
    assert d.status_code == 201, d.text
    assert d.json()["secondary_url"] == "http://10.0.0.6:8080"  # trailing slash trimmed
    s = admin.post("/api/v1/system/server-profiles", json={"name": "Venue rack", "primary_url": "http://venue.local",
                                                          "site_id": site["id"]}).json()
    cloud = admin.post("/api/v1/system/server-profiles", json={"name": "Cloud", "primary_url": "https://signs.example.com",
                                                              "environment": "cloud"}).json()
    pid, tok = pair_player(admin, "Foyer")
    m = manifest(admin, tok)["player"]["servers"]
    assert m["profile_id"] == d.json()["id"] and m["urls"] == ["http://10.0.0.5:8080", "http://10.0.0.6:8080"]
    assert {p["name"] for p in m["profiles"]} == {"Head office", "Venue rack", "Cloud"}  # for the on-screen dropdown
    admin.patch(f"/api/v1/players/{pid}", json={"site_id": site["id"]})
    assert manifest(admin, tok)["player"]["servers"]["profile_id"] == s["id"]
    admin.patch(f"/api/v1/players/{pid}", json={"options": {"server_profile_id": cloud["id"]}})
    assert manifest(admin, tok)["player"]["servers"]["urls"] == ["https://signs.example.com"]
    # only one default at a time
    admin.put(f"/api/v1/system/server-profiles/{cloud['id']}", json={**{k: cloud[k] for k in ("name", "primary_url", "environment")},
                                                                     "is_default": True})
    defaults = [p for p in admin.get("/api/v1/system/server-profiles").json() if p["is_default"]]
    assert [p["name"] for p in defaults] == ["Cloud"]
    # deleting a profile a player uses falls back to the site's
    assert admin.delete(f"/api/v1/system/server-profiles/{cloud['id']}").status_code == 204
    assert manifest(admin, tok)["player"]["servers"]["profile_id"] == s["id"]


def test_profile_validation_and_permissions(admin):
    bad = admin.post("/api/v1/system/server-profiles", json={"name": "x", "primary_url": "ftp://nope"})
    assert bad.status_code == 422
    same = admin.post("/api/v1/system/server-profiles", json={"name": "x", "primary_url": "http://a", "secondary_url": "http://a"})
    assert same.status_code == 422
    make_user(admin, "editor1", "editor")
    login_as(admin, "editor1", "Passw0rdLong")
    assert admin.get("/api/v1/system/server-profiles").status_code == 200
    assert admin.post("/api/v1/system/server-profiles", json={"name": "x", "primary_url": "http://a"}).status_code == 403


def test_local_display_defaults_pin_lock_and_push(admin):
    pid, tok = pair_player(admin, "Door")
    loc = manifest(admin, tok)["player"]["local"]
    assert loc["locked"] is False and loc["push"] is None and loc["backup"] is None
    assert loc["pin_hash"] == fleet.pin_hash(pid[-4:].upper())  # default PIN: last 4 of the player ID
    r = admin.put(f"/api/v1/players/{pid}/local", json={"locked": True, "pin": "2468"})
    assert r.status_code == 200 and r.json()["locked"] and r.json()["custom_pin"]
    loc = manifest(admin, tok)["player"]["local"]
    assert loc["locked"] and loc["pin_hash"] == fleet.pin_hash("2468") and "2468" not in str(loc)
    # pushes carry a revision so the screen applies each one once
    admin.put(f"/api/v1/players/{pid}/local", json={"push": {"orientation": "landscape_flipped", "text_scale": 9, "bogus": 1}})
    p1 = manifest(admin, tok)["player"]["local"]["push"]
    assert p1 == {"rev": 1, "settings": {"orientation": "landscape_flipped", "text_scale": 3.0}}
    admin.put(f"/api/v1/players/{pid}/local", json={"push": {"fit": "fill"}})
    assert manifest(admin, tok)["player"]["local"]["push"]["rev"] == 2
    assert admin.put(f"/api/v1/players/{pid}/local", json={"push": {"nonsense": True}}).status_code == 422
    assert admin.put(f"/api/v1/players/{pid}/local", json={"pin": "12"}).status_code == 422
    # a general options save from the dashboard can't wipe the lock
    admin.patch(f"/api/v1/players/{pid}", json={"options": {"audio": {"output": "hdmi"}}})
    assert manifest(admin, tok)["player"]["local"]["locked"] is True
    admin.put(f"/api/v1/players/{pid}/local", json={"reset_pin": True, "locked": False, "clear_push": True})
    loc = manifest(admin, tok)["player"]["local"]
    assert not loc["locked"] and loc["push"] is None and loc["pin_hash"] == fleet.pin_hash(pid[-4:].upper())
    assert "player.local_display" in [a["action"] for a in admin.get("/api/v1/audit").json()]


def test_reported_settings_become_the_backup_for_a_replacement(admin):
    pid, tok = pair_player(admin, "Ballroom door")
    hb = {"local_display": {"orientation": "landscape_flipped", "fit": "custom",
                            "custom": {"x": 2, "y": -1, "scale": 1.05}, "safe": {"top": 3}, "evil": "<script>"},
          "server_url": "http://10.0.0.6:8080", "autostart": {"requested": True, "applied": True, "method": "login item"}}
    assert admin.post("/api/v1/device/heartbeat", headers=dev(tok), json=hb).status_code == 200
    backup = manifest(admin, tok)["player"]["local"]["backup"]
    assert backup["orientation"] == "landscape_flipped" and backup["custom"]["scale"] == 1.05
    assert backup["safe"] == {"top": 3.0, "right": 0.0, "bottom": 0.0, "left": 0.0} and "evil" not in backup
    info = admin.get(f"/api/v1/players/{pid}/local").json()
    assert info["server_url"] == "http://10.0.0.6:8080" and info["autostart"]["applied"] is True
    # the same heartbeat again doesn't republish
    before = len(admin.get(f"/api/v1/deployments?player_id={pid}").json()) if admin.get(f"/api/v1/deployments?player_id={pid}").status_code == 200 else None
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json=hb)
    if before is not None:
        assert len(admin.get(f"/api/v1/deployments?player_id={pid}").json()) == before


def test_launch_on_startup_option(admin):
    pid, tok = pair_player(admin, "Kiosk")
    assert manifest(admin, tok)["player"]["autostart"] is True
    admin.patch(f"/api/v1/players/{pid}", json={"options": {"autostart": False}})
    assert manifest(admin, tok)["player"]["autostart"] is False


def test_clean_local_limits():
    out = fleet.clean_local({"orientation": "sideways", "fit": "stretch", "custom": {"x": 999, "y": -999, "scale": 0.01},
                             "safe": {"left": 80}, "resolution": "1920x1080", "text_scale": 0.1, "server_profile": 3})
    assert "orientation" not in out and out["fit"] == "stretch"
    assert out["custom"] == {"x": 50.0, "y": -50.0, "scale": 0.25}
    assert out["safe"]["left"] == 25.0 and out["text_scale"] == 0.5 and out["server_profile"] == 3
    assert fleet.clean_local({"resolution": "huge"}) == {}
