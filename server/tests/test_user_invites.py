"""Adding people by email, site administrators, and turning parts of SIGNMASTER off per person."""
import re
from datetime import datetime, timedelta, timezone

import pytest

from conftest import ADMIN, login_as, make_user, pair_player
from test_notify import FakeSMTP, rec  # noqa: F401  (fixture)

PW = "Passw0rdLong"


def smtp(admin):
    r = admin.put("/api/v1/notifications/smtp", json={"host": "smtp.example.com", "port": 587, "security": "starttls",
                                                       "from_addr": "signs@example.com"})
    assert r.status_code == 200, r.text


def site(admin, name):
    return admin.post("/api/v1/sites", json={"name": name, "timezone": "Australia/Brisbane"}).json()["id"]


def body_of(msg) -> str:
    return msg.get_body(preferencelist=("plain",)).get_content()


def temp_password(msg) -> str:
    return re.search(r"Temporary password: (\S+)", body_of(msg)).group(1)


def as_admin(client):
    login_as(client, ADMIN["username"], ADMIN["password"])
    return client


def test_invite_emails_a_temporary_password_that_must_be_changed(client, admin, rec):  # noqa: F811
    smtp(admin)
    admin.put("/api/v1/settings", json={"values": {"public_url": "https://signs.example.com"}})
    s = site(admin, "Riverside")
    r = admin.post("/api/v1/users/invite", json={"email": "Sam.Lee@Example.com", "display_name": "Sam Lee",
                                                 "role": "editor", "site_ids": [s]})
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["emailed"] is True and "password" not in out  # the password only travels by email
    u = out["user"]
    assert u["username"] == "sam.lee@example.com" and u["email"] == "sam.lee@example.com"
    assert u["role"] == "editor" and u["site_ids"] == [s] and not u["all_sites"]
    assert u["must_change_password"] and u["invite_pending"]

    [msg] = FakeSMTP.sent
    assert msg["To"] == "sam.lee@example.com" and msg["Subject"] == "You've been added to SIGNMASTER"
    text = body_of(msg)
    assert "https://signs.example.com/" in text and "Username: sam.lee@example.com" in text and "Riverside" in text
    pw = temp_password(msg)
    assert len(pw) == 12

    # First sign-in: everything but choosing a password is refused until they choose one.
    login_as(client, "sam.lee@example.com", pw)
    assert client.get("/api/v1/auth/me").json()["user"]["must_change_password"] is True
    r = client.get("/api/v1/media")
    assert r.status_code == 403 and "new password" in r.json()["detail"]
    assert client.post("/api/v1/auth/password", json={"current_password": pw, "new_password": "MyOwnPassw0rd"}).status_code == 200
    assert client.get("/api/v1/media").status_code == 200
    login_as(client, "sam.lee@example.com", "MyOwnPassw0rd")
    me = client.get("/api/v1/auth/me").json()
    assert me["user"]["must_change_password"] is False and not me["user"]["invite_pending"]


def test_temporary_password_expires(client, admin, rec):  # noqa: F811
    smtp(admin)
    out = admin.post("/api/v1/users/invite", json={"email": "late@example.com", "role": "viewer", "all_sites": True}).json()
    pw = temp_password(FakeSMTP.sent[-1])
    from signmaster.db import session_scope
    from signmaster.models import User
    with session_scope() as db:
        db.get(User, out["user"]["id"]).temp_password_expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    client.cookies.clear()
    r = client.post("/api/v1/auth/login", json={"username": "late@example.com", "password": pw})
    assert r.status_code == 401 and "expired" in r.json()["detail"]
    # A fresh invite works again, and the old password doesn't.
    as_admin(client)
    assert client.post(f"/api/v1/users/{out['user']['id']}/invite").json()["emailed"]
    pw2 = temp_password(FakeSMTP.sent[-1])
    assert pw2 != pw
    client.cookies.clear()
    assert client.post("/api/v1/auth/login", json={"username": "late@example.com", "password": pw}).status_code == 401
    login_as(client, "late@example.com", pw2)


def test_without_an_email_server_the_password_is_shown_once(admin):
    r = admin.post("/api/v1/users/invite", json={"email": "nomail@example.com", "role": "viewer", "all_sites": True})
    out = r.json()
    assert r.status_code == 201 and out["emailed"] is False
    assert "email server" in out["email_error"] and len(out["password"]) == 12
    assert admin.get("/api/v1/users/options").json()["email_ready"] is False


def test_invite_rejects_duplicates_bad_emails_and_no_sites(admin):
    make_user(admin, "taken@example.com", "viewer")
    assert admin.post("/api/v1/users/invite", json={"email": "TAKEN@example.com", "all_sites": True}).status_code == 409
    assert admin.post("/api/v1/users/invite", json={"email": "not-an-email", "all_sites": True}).status_code == 422
    r = admin.post("/api/v1/users/invite", json={"email": "x@example.com", "site_ids": []})
    assert r.status_code == 422 and "site" in r.json()["detail"]


def test_site_admin_manages_only_their_own_sites(client, admin, rec):  # noqa: F811
    smtp(admin)
    a, b = site(admin, "Riverside"), site(admin, "Hilltop")
    assert admin.post("/api/v1/users", json={"username": "boss", "password": PW, "role": "site_admin", "all_sites": False,
                                             "site_ids": [a], "must_change_password": False}).status_code == 201
    other = admin.post("/api/v1/users", json={"username": "hilltop-ed", "password": PW, "role": "editor", "all_sites": False,
                                              "site_ids": [b], "must_change_password": False}).json()
    login_as(client, "boss", PW)
    opts = client.get("/api/v1/users/options").json()
    assert "admin" not in opts["roles"] and [x["id"] for x in opts["sites"]] == [a] and not opts["can_all_sites"]

    ok = client.post("/api/v1/users/invite", json={"email": "new@example.com", "role": "editor", "site_ids": [a]})
    assert ok.status_code == 201, ok.text
    assert client.post("/api/v1/users/invite", json={"email": "n2@example.com", "role": "editor", "site_ids": [b]}).status_code == 403
    assert client.post("/api/v1/users/invite", json={"email": "n3@example.com", "role": "editor", "all_sites": True}).status_code == 403
    assert client.post("/api/v1/users/invite", json={"email": "n4@example.com", "role": "admin", "site_ids": [a]}).status_code == 403

    names = {u["username"] for u in client.get("/api/v1/users").json()}
    assert "new@example.com" in names and "hilltop-ed" not in names and ADMIN["username"] not in names
    assert client.patch(f"/api/v1/users/{other['id']}", json={"display_name": "x"}).status_code == 404
    assert client.delete(f"/api/v1/users/{other['id']}").status_code == 404
    assert client.patch(f"/api/v1/users/{ok.json()['user']['id']}", json={"site_ids": [a, b]}).status_code == 403
    # Server settings stay with administrators.
    assert client.put("/api/v1/notifications/smtp", json={"host": "evil"}).status_code == 403
    # Site admins can't widen their own access.
    me = client.get("/api/v1/auth/me").json()["user"]
    assert client.patch(f"/api/v1/users/{me['id']}", json={"all_sites": True}).status_code == 403


def test_turning_features_off_for_one_person(client, admin):
    s = site(admin, "Riverside")
    pid, _ = pair_player(admin, "Foyer")
    u = admin.post("/api/v1/users", json={"username": "limited", "password": PW, "role": "editor", "all_sites": True,
                                          "must_change_password": False, "turned_off": ["uploads", "show_now", "queues"]}).json()
    assert u["turned_off"] == ["queues", "show_now", "uploads"]
    admin.put("/api/v1/system/features/queues", json={"enabled": True})
    login_as(client, "limited", PW)
    perms = client.get("/api/v1/auth/me").json()["permissions"]
    assert "media.write" not in perms and "display.control" not in perms and "content.write" in perms
    r = client.post("/api/v1/media", files=[("files", ("x.png", b"\x89PNG", "image/png"))])
    assert r.status_code == 403
    assert client.post("/api/v1/players/show-now", json={"player_ids": [pid], "content_type": "media", "content_id": 1,
                                                         "minutes": 5}).status_code == 403
    feats = {f["name"]: f for f in client.get("/api/v1/system/features").json()}
    assert feats["queues"]["enabled"] is False and feats["queues"]["on_for_everyone"] and feats["queues"]["hidden_for_you"]
    assert client.get("/api/v1/phone/summary").json()["can"]["upload"] is False
    # An optional feature turned off for them is gone for them, even where their role would allow it.
    as_admin(client)
    client.patch(f"/api/v1/users/{u['id']}", json={"turned_off": ["queues"]})
    login_as(client, "limited", PW)
    assert client.get("/api/v1/queues").status_code == 404
    # Turning them back on restores them at once.
    as_admin(client)
    client.patch(f"/api/v1/users/{u['id']}", json={"turned_off": []})
    login_as(client, "limited", PW)
    assert "media.write" in client.get("/api/v1/auth/me").json()["permissions"]
    assert client.get("/api/v1/queues").status_code == 200
    del s


def test_site_admin_cannot_hand_out_what_they_have_lost(client, admin):
    a = site(admin, "Riverside")
    admin.post("/api/v1/users", json={"username": "boss2", "password": PW, "role": "site_admin", "all_sites": False,
                                      "site_ids": [a], "must_change_password": False, "turned_off": ["approve"]})
    login_as(client, "boss2", PW)
    out = client.post("/api/v1/users/invite", json={"email": "helper@example.com", "role": "site_admin", "site_ids": [a],
                                                    "send_email": False}).json()
    assert "approve" in out["user"]["turned_off"] and out["password"]


def test_unknown_switch_and_site_admin_api_key_refused(admin):
    r = admin.post("/api/v1/users/invite", json={"email": "z@example.com", "all_sites": True, "turned_off": ["teleport"]})
    assert r.status_code == 422
    assert admin.post("/api/v1/api-keys", json={"name": "k", "role": "site_admin"}).status_code == 422


@pytest.mark.parametrize("role", ["site_admin", "editor", "viewer"])
def test_roles_listed_for_admins(admin, role):
    assert role in admin.get("/api/v1/users/options").json()["roles"]
