"""Super admins manage admins and everyone else at every site; admins are kept to their own sites."""
from conftest import ADMIN, login_as, pair_player

PW = "Passw0rdLong"


def site(admin, name):
    return admin.post("/api/v1/sites", json={"name": name, "timezone": "Australia/Brisbane"}).json()["id"]


def add(client, username, role, **access):
    body = {"username": username, "password": PW, "role": role, "must_change_password": False,
            "all_sites": False, **access}
    return client.post("/api/v1/users", json=body)


def test_whoever_sets_up_the_server_is_a_super_admin(admin):
    me = admin.get("/api/v1/auth/me").json()
    assert me["user"]["role"] == "super_admin"
    opts = admin.get("/api/v1/users/options").json()
    assert opts["roles"][:2] == ["super_admin", "admin"] and opts["can_all_sites"]


def test_super_admin_adds_admins_for_chosen_sites_and_admins_stay_there(client, admin):
    a, b = site(admin, "Riverside"), site(admin, "Hilltop")
    pa, _ = pair_player(admin, "River lobby", site_id=a)
    pb, _ = pair_player(admin, "Hill lobby", site_id=b)
    r = add(admin, "river-admin", "admin", site_ids=[a])
    assert r.status_code == 201, r.text
    hill_admin = add(admin, "hill-admin", "admin", site_ids=[b]).json()
    river_ed = add(admin, "river-ed", "editor", site_ids=[a]).json()
    hill_ed = add(admin, "hill-ed", "editor", site_ids=[b]).json()

    login_as(client, "river-admin", PW)
    # Only their own site's screens.
    names = {p["name"] for p in client.get("/api/v1/players").json()}
    assert "River lobby" in names and "Hill lobby" not in names
    assert client.get(f"/api/v1/players/{pb}").status_code in (403, 404)
    assert client.get(f"/api/v1/players/{pa}").status_code == 200

    # Only their own site's people, and never other admins or super admins.
    people = {u["username"] for u in client.get("/api/v1/users").json()}
    assert "river-ed" in people
    assert not people & {"hill-ed", "hill-admin", ADMIN["username"]}
    assert client.patch(f"/api/v1/users/{hill_ed['id']}", json={"display_name": "x"}).status_code == 404
    assert client.delete(f"/api/v1/users/{hill_admin['id']}").status_code == 404
    assert client.patch(f"/api/v1/users/{river_ed['id']}", json={"display_name": "River Ed"}).status_code == 200

    # They can add people below admin at their own sites only.
    opts = client.get("/api/v1/users/options").json()
    assert opts["roles"] == ["site_admin", "editor", "viewer"] and [s["id"] for s in opts["sites"]] == [a]
    assert add(client, "river-viewer", "viewer", site_ids=[a]).status_code == 201
    assert add(client, "hill-viewer", "viewer", site_ids=[b]).status_code == 403
    assert add(client, "admin2", "admin", site_ids=[a]).status_code == 403
    assert add(client, "boss2", "super_admin", all_sites=True).status_code == 403
    # ...and can't change their own access.
    me = client.get("/api/v1/auth/me").json()["user"]
    assert client.patch(f"/api/v1/users/{me['id']}", json={"site_ids": [a, b]}).status_code == 403


def test_super_admin_manages_admins_across_sites(admin):
    a, b = site(admin, "Riverside"), site(admin, "Hilltop")
    adm = add(admin, "area-admin", "admin", site_ids=[a]).json()
    r = admin.patch(f"/api/v1/users/{adm['id']}", json={"site_ids": [a, b]})
    assert r.status_code == 200 and sorted(r.json()["site_ids"]) == sorted([a, b])
    assert admin.patch(f"/api/v1/users/{adm['id']}", json={"role": "super_admin", "all_sites": True}).status_code == 200
    assert admin.delete(f"/api/v1/users/{adm['id']}").status_code == 200


def test_the_last_super_admin_cannot_be_removed(client, admin):
    me = admin.get("/api/v1/auth/me").json()["user"]
    assert admin.patch(f"/api/v1/users/{me['id']}", json={"role": "admin"}).status_code == 409
    second = add(admin, "second-boss", "super_admin", all_sites=True).json()
    assert admin.patch(f"/api/v1/users/{second['id']}", json={"is_active": False}).status_code == 200
    assert admin.delete(f"/api/v1/users/{second['id']}").status_code == 200
    # Another super admin can step down while one remains.
    third = add(admin, "third-boss", "super_admin", all_sites=True).json()
    login_as(client, "third-boss", PW)
    assert client.patch(f"/api/v1/users/{third['id']}", json={"role": "admin", "all_sites": True}).status_code == 200


def test_api_keys_cannot_be_super_admins(admin):
    assert admin.post("/api/v1/api-keys", json={"name": "k", "role": "super_admin"}).status_code == 422
    assert admin.post("/api/v1/api-keys", json={"name": "k", "role": "admin"}).status_code == 201


def test_existing_admins_become_super_admins_on_upgrade(tmp_path, monkeypatch):
    """0022 makes every existing administrator a super admin, so nobody loses access."""
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    import sqlalchemy as sa
    from signmaster.config import reset_settings, get_settings
    from signmaster.db import downgrade, get_engine, migrate, reset_engine
    reset_settings()
    reset_engine()
    get_settings().ensure_dirs()
    migrate("0021")
    with get_engine().begin() as conn:
        conn.execute(sa.text("INSERT INTO organizations (id, name, created_at) VALUES (1, 'x', '2026-01-01 00:00:00')"))
        for name, role in (("owner", "admin"), ("ed", "editor")):
            conn.execute(sa.text("INSERT INTO users (org_id, username, display_name, password_hash, role, is_active, "
                                 "must_change_password, failed_logins, all_sites, created_at) VALUES "
                                 f"(1, '{name}', '{name}', 'x', '{role}', 1, 0, 0, 1, '2026-01-01 00:00:00')"))
    migrate()

    def roles():
        with get_engine().connect() as conn:
            return dict(conn.execute(sa.text("SELECT username, role FROM users")).all())
    assert roles() == {"owner": "super_admin", "ed": "editor"}
    downgrade("0021")
    assert roles() == {"owner": "admin", "ed": "editor"}
    reset_engine()
    reset_settings()


def test_super_admins_always_have_every_site(admin):
    a = site(admin, "Riverside")
    r = add(admin, "boss2", "super_admin", site_ids=[a])
    assert r.status_code == 201 and r.json()["all_sites"] is True
    adm = add(admin, "promoted", "admin", site_ids=[a]).json()
    assert admin.patch(f"/api/v1/users/{adm['id']}", json={"role": "super_admin"}).json()["all_sites"] is True
    assert admin.patch(f"/api/v1/users/{r.json()['id']}", json={"all_sites": False}).json()["all_sites"] is True
