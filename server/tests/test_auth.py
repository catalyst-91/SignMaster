from conftest import ADMIN, login_as, make_user


def test_first_run_setup_only_once(client):
    assert client.get("/api/v1/auth/setup").json()["needs_setup"] is True
    r = client.post("/api/v1/auth/setup", json={**ADMIN})
    assert r.status_code == 200
    assert client.get("/api/v1/auth/setup").json()["needs_setup"] is False
    assert client.post("/api/v1/auth/setup", json={**ADMIN}).status_code == 409


def test_setup_rejects_weak_password(client):
    r = client.post("/api/v1/auth/setup", json={"username": "admin", "password": "weakpassword"})
    assert r.status_code == 422


def test_login_logout_and_me(admin):
    login_as(admin, "admin", ADMIN["password"])
    me = admin.get("/api/v1/auth/me").json()
    assert me["user"]["role"] == "super_admin" and "users.manage" in me["permissions"]
    admin.post("/api/v1/auth/logout")
    admin.cookies.clear()
    assert admin.get("/api/v1/auth/me").status_code == 401


def test_bearer_token_auth(admin):
    tok = login_as(admin, "admin", ADMIN["password"])["token"]
    admin.cookies.clear()
    assert admin.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 200


def test_bad_password_and_lockout(admin):
    admin.cookies.clear()
    for _ in range(5):
        assert admin.post("/api/v1/auth/login", json={"username": "admin", "password": "nope"}).status_code == 401
    r = admin.post("/api/v1/auth/login", json={"username": "admin", "password": ADMIN["password"]})
    assert r.status_code == 423  # locked


def test_unknown_user_same_error(admin):
    r = admin.post("/api/v1/auth/login", json={"username": "ghost", "password": "whatever"})
    assert r.status_code == 401 and r.json()["detail"] == "Invalid username or password"


def test_rate_limit(admin):
    codes = [admin.post("/api/v1/auth/login", json={"username": f"u{i}", "password": "x"}).status_code for i in range(25)]
    assert 429 in codes


def test_role_permissions(admin):
    make_user(admin, "viewer1", "viewer")
    make_user(admin, "editor1", "editor")
    login_as(admin, "viewer1", "Passw0rdLong")
    assert admin.get("/api/v1/players").status_code == 200
    assert admin.post("/api/v1/playlists", json={"name": "x"}).status_code == 403
    assert admin.get("/api/v1/users").status_code == 403
    login_as(admin, "editor1", "Passw0rdLong")
    assert admin.post("/api/v1/playlists", json={"name": "x"}).status_code == 201
    assert admin.get("/api/v1/users").status_code == 403
    assert admin.post("/api/v1/pairing/claim", json={"code": "ABCDEFGH", "name": "x"}).status_code == 403


def test_deactivate_and_last_admin_protection(admin):
    users = admin.get("/api/v1/users").json()
    me = users[0]
    assert admin.patch(f"/api/v1/users/{me['id']}", json={"role": "viewer"}).status_code == 409
    u = make_user(admin, "eddie", "editor")
    assert admin.patch(f"/api/v1/users/{u['id']}", json={"is_active": False}).status_code == 200
    admin.cookies.clear()
    assert admin.post("/api/v1/auth/login", json={"username": "eddie", "password": "Passw0rdLong"}).status_code == 403


def test_password_change_and_reset_token(admin):
    u = make_user(admin, "bob", "viewer")
    tok = admin.post(f"/api/v1/users/{u['id']}/reset-token").json()["token"]
    admin.cookies.clear()
    assert admin.post("/api/v1/auth/reset", json={"token": tok, "new_password": "NewPassw0rd1"}).status_code == 200
    assert admin.post("/api/v1/auth/reset", json={"token": tok, "new_password": "NewPassw0rd2"}).status_code == 400
    login_as(admin, "bob", "NewPassw0rd1")
    r = admin.post("/api/v1/auth/password", json={"current_password": "NewPassw0rd1", "new_password": "Another1Pass"})
    assert r.status_code == 200
    login_as(admin, "bob", "Another1Pass")


def test_api_keys(admin):
    k = admin.post("/api/v1/api-keys", json={"name": "zapier", "role": "editor"}).json()
    admin.cookies.clear()
    h = {"Authorization": f"Bearer {k['key']}"}
    assert admin.get("/api/v1/playlists", headers=h).status_code == 200
    assert admin.get("/api/v1/users", headers=h).status_code == 403
    login_as(admin, "admin", ADMIN["password"])
    admin.delete(f"/api/v1/api-keys/{k['id']}")
    admin.cookies.clear()
    assert admin.get("/api/v1/playlists", headers=h).status_code == 401


def test_audit_log_records_actions(admin):
    make_user(admin, "carol", "viewer")
    actions = [a["action"] for a in admin.get("/api/v1/audit").json()]
    assert "user.create" in actions and "setup.complete" in actions
