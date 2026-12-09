"""Several single sign-on providers, and Sign in with Apple (form post, signed client secret)."""
from __future__ import annotations

import base64
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from conftest import ADMIN, login_as
from signmaster import sso
from test_mfa_sso import ISSUER, FakeIdP

APPLE = sso.APPLE_ISSUER


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class FakeApple(FakeIdP):
    """Apple's endpoints: checks the ES256 client secret made from the team's key."""

    def __init__(self, team_key: ec.EllipticCurvePrivateKey):
        super().__init__()
        self.team_key = team_key
        self.secret_claims = None

    def id_token(self, **over) -> str:
        return super().id_token(**{"iss": APPLE, "aud": "com.example.signage", "email_verified": "true", "name": None, **over})

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": APPLE, "authorization_endpoint": APPLE + "/auth/authorize",
                                             "token_endpoint": APPLE + "/auth/token", "jwks_uri": APPLE + "/auth/keys"})
        if request.url.path == "/auth/keys":
            return httpx.Response(200, json=self.jwks())
        if request.url.path == "/auth/token":
            form = parse_qs(request.content.decode())
            assert "code_verifier" not in form
            h, c, sig = form["client_secret"][0].split(".")
            raw = _unb64(sig)
            der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
            self.team_key.public_key().verify(der, f"{h}.{c}".encode(), ec.ECDSA(hashes.SHA256()))
            assert json.loads(_unb64(h)) == {"alg": "ES256", "kid": "KEY123"}
            self.secret_claims = json.loads(_unb64(c))
            return httpx.Response(200, json={"id_token": self.id_token(), "access_token": "x"})
        return httpx.Response(404)


@pytest.fixture
def idps(admin, monkeypatch):
    team_key = ec.generate_private_key(ec.SECP256R1())
    work, apple = FakeIdP(), FakeApple(team_key)
    monkeypatch.setattr(sso, "transport", httpx.MockTransport(
        lambda req: (apple if req.url.host == "appleid.apple.com" else work).handler(req)))
    sso.reset_cache()
    pem = team_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    yield work, apple, pem
    sso.reset_cache()


def test_providers_list_add_edit_delete_and_secrets_hidden(idps, admin):
    work, apple, pem = idps
    r = admin.post("/api/v1/auth/sso/providers", json={"kind": "oidc", "enabled": True, "button_label": "Sign in with Google",
                                                      "issuer": ISSUER, "client_id": "signmaster", "client_secret": "s3cret", "auto_create": True})
    assert r.status_code == 200, r.text
    g = r.json()["provider"]
    assert g["id"] == "sign-in-with-google" and g["client_secret"] == "********"
    assert r.json()["redirect_uri"].endswith("/api/v1/auth/sso/callback")
    # an Apple provider needs all four values, and a real P-256 key
    bad = admin.post("/api/v1/auth/sso/providers", json={"kind": "apple", "enabled": True, "client_id": "com.example.signage"})
    assert bad.status_code == 422
    bad = admin.post("/api/v1/auth/sso/providers", json={"kind": "apple", "client_id": "x", "private_key": "not a key"})
    assert bad.status_code == 422
    a = admin.post("/api/v1/auth/sso/providers", json={"kind": "apple", "enabled": True, "client_id": "com.example.signage",
                                                       "team_id": "TEAM123", "key_id": "KEY123", "private_key": pem, "auto_create": True}).json()["provider"]
    assert a["issuer"] == APPLE and a["private_key"] == "********" and a["button_label"] == "Sign in with Apple"
    pub = admin.get("/api/v1/auth/sso").json()
    assert [p["id"] for p in pub["providers"]] == [g["id"], a["id"]] and pub["enabled"]
    assert "client_secret" not in json.dumps(pub) and "PRIVATE" not in json.dumps(admin.get("/api/v1/auth/sso/providers").json())
    # editing with the masked secret keeps it
    admin.put(f"/api/v1/auth/sso/providers/{g['id']}", json={"client_secret": "********", "button_label": "Google"})
    from signmaster.db import SessionLocal
    with SessionLocal() as db:
        kept = next(p for p in sso.load_all(db)["providers"] if p["id"] == g["id"])
    assert kept["client_secret"] == "s3cret" and kept["button_label"] == "Google"
    assert admin.delete(f"/api/v1/auth/sso/providers/{g['id']}").status_code == 200
    assert [p["id"] for p in admin.get("/api/v1/auth/sso").json()["providers"]] == [a["id"]]
    assert admin.delete("/api/v1/auth/sso/providers/nope").status_code == 404


def test_sign_in_with_apple_form_post_creates_and_links(idps, admin):
    work, apple, pem = idps
    a = admin.post("/api/v1/auth/sso/providers", json={"kind": "apple", "enabled": True, "client_id": "com.example.signage",
                                                       "team_id": "TEAM123", "key_id": "KEY123", "private_key": pem,
                                                       "auto_create": True}).json()["provider"]
    admin.cookies.clear()
    r = admin.get(f"/api/v1/auth/sso/start?provider={a['id']}", follow_redirects=False)
    assert r.status_code == 303
    loc = urlparse(r.headers["location"])
    q = parse_qs(loc.query)
    assert loc.netloc == "appleid.apple.com" and q["response_mode"] == ["form_post"] and "code_challenge" not in q
    cookie = r.headers["set-cookie"]
    assert "SameSite=none" in cookie or "samesite=none" in cookie.lower()
    assert "Secure" in cookie
    apple.nonce = q["nonce"][0]
    admin.cookies.set(sso.STATE_COOKIE, r.cookies.get(sso.STATE_COOKIE), path="/api/v1/auth/sso")
    user = json.dumps({"name": {"firstName": "Robin", "lastName": "Lee"}, "email": "pat@example.com"})
    r = admin.post("/api/v1/auth/sso/callback", data={"state": q["state"][0], "code": "c0de", "user": user}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/", r.headers["location"]
    assert apple.secret_claims["iss"] == "TEAM123" and apple.secret_claims["sub"] == "com.example.signage"
    assert apple.secret_claims["aud"] == APPLE and apple.secret_claims["exp"] - apple.secret_claims["iat"] <= 300
    me = admin.get("/api/v1/auth/me").json()["user"]
    assert me["display_name"] == "Robin Lee" and me["sso"] is True


def test_one_person_can_use_two_providers(idps, admin):
    work, apple, pem = idps
    admin.post("/api/v1/users", json={"username": "pat", "password": "Passw0rdLong", "role": "editor",
                                      "email": "pat@example.com", "must_change_password": False})
    g = admin.post("/api/v1/auth/sso/providers", json={"enabled": True, "button_label": "Work", "issuer": ISSUER,
                                                       "client_id": "signmaster", "client_secret": "s3cret"}).json()["provider"]
    a = admin.post("/api/v1/auth/sso/providers", json={"kind": "apple", "enabled": True, "client_id": "com.example.signage",
                                                       "team_id": "TEAM123", "key_id": "KEY123", "private_key": pem}).json()["provider"]

    def round_trip(pid, fake, post=False):
        admin.cookies.clear()
        r = admin.get(f"/api/v1/auth/sso/start?provider={pid}", follow_redirects=False)
        q = parse_qs(urlparse(r.headers["location"]).query)
        fake.nonce = q["nonce"][0]
        admin.cookies.set(sso.STATE_COOKIE, r.cookies.get(sso.STATE_COOKIE), path="/api/v1/auth/sso")
        if post:
            return admin.post("/api/v1/auth/sso/callback", data={"state": q["state"][0], "code": "c"}, follow_redirects=False)
        return admin.get(f"/api/v1/auth/sso/callback?state={q['state'][0]}&code=c", follow_redirects=False)

    assert round_trip(g["id"], work).headers["location"] == "/"
    assert admin.get("/api/v1/auth/me").json()["user"]["username"] == "pat"
    assert round_trip(a["id"], apple, post=True).headers["location"] == "/"
    assert admin.get("/api/v1/auth/me").json()["user"]["username"] == "pat"
    # the identity is remembered: after the email changes, both providers still find pat
    login_as(admin, ADMIN["username"], ADMIN["password"])
    pat = next(u for u in admin.get("/api/v1/users").json() if u["username"] == "pat")
    admin.patch(f"/api/v1/users/{pat['id']}", json={"email": "pat.new@example.com"})
    assert round_trip(g["id"], work).headers["location"] == "/"
    assert admin.get("/api/v1/auth/me").json()["user"]["username"] == "pat"
    # a reply can't be swapped onto another provider's sign-in
    admin.cookies.clear()
    r = admin.get(f"/api/v1/auth/sso/start?provider={g['id']}", follow_redirects=False)
    q = parse_qs(urlparse(r.headers["location"]).query)
    sso._pending[q["state"][0]].provider = a["id"]
    admin.cookies.set(sso.STATE_COOKIE, r.cookies.get(sso.STATE_COOKIE), path="/api/v1/auth/sso")
    work.nonce = q["nonce"][0]
    r = admin.get(f"/api/v1/auth/sso/callback?state={q['state'][0]}&code=c", follow_redirects=False)
    assert "sso_error" in r.headers["location"]


def test_old_single_provider_setting_carries_over(admin):
    from signmaster.db import SessionLocal
    from signmaster.store import set_setting
    from signmaster import secretbox
    with SessionLocal() as db:
        set_setting(db, sso.SETTING_KEY, {"enabled": True, "button_label": "Staff sign-in", "issuer": ISSUER, "client_id": "signmaster",
                                          "client_secret": secretbox.encrypt("s3cret"), "allowed_domains": [], "auto_create": False,
                                          "default_role": "viewer", "public_url": "https://signs.example.com"})
        db.commit()
        data = sso.load_all(db)
    assert data["public_url"] == "https://signs.example.com"
    assert data["providers"][0]["id"] == "work" and data["providers"][0]["client_secret"] == "s3cret"
    assert admin.get("/api/v1/auth/sso").json()["providers"] == [{"id": "work", "kind": "oidc", "label": "Staff sign-in"}]
    assert admin.get("/api/v1/auth/sso/config").json()["redirect_uri"] == "https://signs.example.com/api/v1/auth/sso/callback"


def test_email_verified_false_as_text_is_refused():
    assert sso.claim_email({"email": "a@b.co", "email_verified": "false"}) is None
    assert sso.claim_email({"email": "A@b.co", "email_verified": "true"}) == "a@b.co"


def test_apple_client_secret_shape():
    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    tok = sso.apple_client_secret({"private_key": pem, "key_id": "K", "team_id": "T", "client_id": "C"}, now=1000)
    h, c, s = tok.split(".")
    assert json.loads(_unb64(c)) == {"iss": "T", "iat": 1000, "exp": 1300, "aud": APPLE, "sub": "C"}
    assert len(_unb64(s)) == 64
    with pytest.raises(sso.SSOError):
        rsa_pem = "-----BEGIN PRIVATE KEY-----\nnope\n-----END PRIVATE KEY-----"
        sso.apple_client_secret({"private_key": rsa_pem, "key_id": "K", "team_id": "T", "client_id": "C"})
