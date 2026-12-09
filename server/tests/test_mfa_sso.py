"""Two-factor sign-in (TOTP + recovery codes) and OpenID Connect single sign-on."""
from __future__ import annotations

import base64
import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from conftest import ADMIN, login_as, make_user
from signmaster import mfa, sso

RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()


def test_rfc6238_vectors():
    # RFC 6238 appendix B, SHA-1
    for t, code in [(59, "94287082"), (1111111109, "07081804"), (1234567890, "89005924"), (20000000000, "65353130")]:
        assert mfa.hotp(RFC_SECRET, t // 30, digits=8) == code
    assert mfa.totp(RFC_SECRET, at=59) == "287082"


def test_verify_window_and_replay():
    s = mfa.new_secret()
    now = 1_700_000_000
    code = mfa.totp(s, at=now - 30)
    step = mfa.verify_totp(s, code, at=now)
    assert step == (now - 30) // 30
    assert mfa.verify_totp(s, code, last_step=step, at=now) is None  # replay refused
    assert mfa.verify_totp(s, mfa.totp(s, at=now - 90), at=now) is None  # too old
    assert mfa.verify_totp(s, "12345", at=now) is None


def test_recovery_codes_single_use():
    codes, hashes = mfa.new_recovery_codes()
    assert len(codes) == 10 and len(set(codes)) == 10
    left = mfa.use_recovery_code(hashes, codes[3].upper().replace("-", " "))
    assert left is not None and len(left) == 9
    assert mfa.use_recovery_code(left, codes[3]) is None


def _enrol(client):
    r = client.post("/api/v1/auth/mfa/setup")
    assert r.status_code == 200, r.text
    setup = r.json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/") and "<svg" in setup["qr_svg"]
    assert client.post("/api/v1/auth/mfa/enable", json={"code": "000000"}).status_code == 400
    r = client.post("/api/v1/auth/mfa/enable", json={"code": mfa.totp(setup["secret"])})
    assert r.status_code == 200, r.text
    return setup["secret"], r.json()["recovery_codes"]


def test_mfa_login_flow(admin):
    secret, codes = _enrol(admin)
    me = admin.get("/api/v1/auth/mfa").json()
    assert me["enabled"] and me["recovery_codes_left"] == 10
    admin.cookies.clear()
    r = admin.post("/api/v1/auth/login", json=ADMIN)
    assert r.status_code == 200 and r.json()["mfa_required"] and "token" not in r.json()
    tok = r.json()["mfa_token"]
    assert admin.get("/api/v1/auth/me").status_code == 401  # password alone gives no session
    assert admin.post("/api/v1/auth/mfa/verify", json={"mfa_token": tok, "code": "000000"}).status_code == 401
    # the step already used during enrolment is refused; a recovery code works
    r = admin.post("/api/v1/auth/mfa/verify", json={"mfa_token": tok, "code": codes[0]})
    assert r.status_code == 200, r.text
    assert r.json()["recovery_codes_left"] == 9
    assert admin.get("/api/v1/auth/me").status_code == 200
    # the challenge can't be reused
    assert admin.post("/api/v1/auth/mfa/verify", json={"mfa_token": tok, "code": codes[1]}).status_code == 401


def test_mfa_challenge_attempt_limit(admin):
    _enrol(admin)
    admin.cookies.clear()
    tok = admin.post("/api/v1/auth/login", json=ADMIN).json()["mfa_token"]
    for _ in range(mfa.CHALLENGE_ATTEMPTS):
        assert admin.post("/api/v1/auth/mfa/verify", json={"mfa_token": tok, "code": "111111"}).status_code == 401
    assert admin.post("/api/v1/auth/mfa/verify", json={"mfa_token": tok, "code": "111111"}).status_code == 401
    assert mfa.challenges.attempt(tok) is None


def test_mfa_secret_encrypted_at_rest(admin):
    _enrol(admin)
    from signmaster.db import SessionLocal
    from signmaster.models import User
    with SessionLocal() as db:
        u = db.query(User).filter_by(username="admin").one()
        assert u.mfa_secret.startswith("enc:v1:")
        assert all(len(h) == 64 for h in u.mfa_recovery)


def test_mfa_disable_and_admin_reset(admin):
    secret, codes = _enrol(admin)
    assert admin.post("/api/v1/auth/mfa/disable", json={"password": "wrong", "code": codes[0]}).status_code == 400
    assert admin.post("/api/v1/auth/mfa/disable", json={"password": ADMIN["password"], "code": codes[0]}).json() == {"enabled": False}
    u = make_user(admin, "eddie", "editor")
    login_as(admin, "eddie", "Passw0rdLong")
    _enrol(admin)
    login_as(admin, "admin", ADMIN["password"])
    users = {x["username"]: x for x in admin.get("/api/v1/users").json()}
    assert users["eddie"]["mfa_enabled"] is True
    r = admin.post(f"/api/v1/users/{u['id']}/mfa/reset")
    assert r.status_code == 200 and r.json()["mfa_enabled"] is False


def test_require_mfa_policy(admin):
    make_user(admin, "eddie", "editor")
    r = admin.put("/api/v1/settings", json={"values": {"security": {"require_mfa": "all"}}})
    assert r.status_code == 200
    login = login_as(admin, "eddie", "Passw0rdLong")
    assert login["mfa_enrol_required"] is True
    assert admin.get("/api/v1/players").status_code == 403
    assert admin.get("/api/v1/auth/me").json()["mfa_enrol_required"] is True
    _enrol(admin)
    assert admin.get("/api/v1/players").status_code == 200


# ---------------------------------------------------------------- single sign-on
ISSUER = "https://idp.example.com"


class FakeIdP:
    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.claims: dict = {}
        self.nonce = None

    def _b64(self, b: bytes) -> str:
        return base64.urlsafe_b64encode(b).decode().rstrip("=")

    def id_token(self, **over) -> str:
        header = {"alg": "RS256", "kid": "k1", "typ": "JWT"}
        claims = {"iss": ISSUER, "aud": "signmaster", "sub": "abc123", "exp": time.time() + 300,
                  "iat": time.time(), "nonce": self.nonce, "email": "pat@example.com", "name": "Pat",
                  **self.claims, **over}
        h = self._b64(json.dumps(header).encode())
        p = self._b64(json.dumps(claims).encode())
        sig = self.key.sign(f"{h}.{p}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{h}.{p}.{self._b64(sig)}"

    def jwks(self):
        n = self.key.public_key().public_numbers()
        return {"keys": [{"kty": "RSA", "kid": "k1", "alg": "RS256", "use": "sig",
                          "n": self._b64(n.n.to_bytes(256, "big")), "e": self._b64(n.e.to_bytes(3, "big"))}]}

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/.well-known/openid-configuration":
            return httpx.Response(200, json={"issuer": ISSUER, "authorization_endpoint": ISSUER + "/authorize",
                                             "token_endpoint": ISSUER + "/token", "jwks_uri": ISSUER + "/jwks"})
        if request.url.path == "/jwks":
            return httpx.Response(200, json=self.jwks())
        if request.url.path == "/token":
            form = parse_qs(request.content.decode())
            assert form["client_secret"] == ["s3cret"] and form["code_verifier"][0]
            return httpx.Response(200, json={"id_token": self.id_token(), "access_token": "x"})
        return httpx.Response(404)


@pytest.fixture
def idp(admin, monkeypatch):
    fake = FakeIdP()
    monkeypatch.setattr(sso, "transport", httpx.MockTransport(fake.handler))
    sso.reset_cache()
    r = admin.put("/api/v1/auth/sso/config", json={"enabled": True, "issuer": ISSUER, "client_id": "signmaster",
                                                   "client_secret": "s3cret", "allowed_domains": ["example.com"]})
    assert r.status_code == 200, r.text
    assert r.json()["client_secret"] == "********"
    assert r.json()["redirect_uri"].endswith("/api/v1/auth/sso/callback")
    yield fake
    sso.reset_cache()


def _sso_round_trip(client, fake):
    client.cookies.clear()
    r = client.get("/api/v1/auth/sso/start", follow_redirects=False)
    assert r.status_code == 303
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"]
    fake.nonce = q["nonce"][0]
    client.cookies.set(sso.STATE_COOKIE, r.cookies.get(sso.STATE_COOKIE), path="/api/v1/auth/sso")
    return client.get(f"/api/v1/auth/sso/callback?state={q['state'][0]}&code=c0de", follow_redirects=False)


def test_sso_secret_hidden_from_settings(idp, admin):
    assert "_sso" not in admin.get("/api/v1/settings").json()
    assert admin.get("/api/v1/auth/sso").json()["enabled"] is True


def test_sso_unknown_user_refused_without_auto_create(idp, admin):
    r = _sso_round_trip(admin, idp)
    assert r.status_code == 303 and "sso_error" in r.headers["location"]


def test_sso_links_existing_user_by_email(idp, admin):
    admin.post("/api/v1/users", json={"username": "pat", "password": "Passw0rdLong", "role": "editor",
                                      "email": "Pat@Example.com", "must_change_password": False})
    r = _sso_round_trip(admin, idp)
    assert r.status_code == 303 and r.headers["location"] == "/", r.headers["location"]
    me = admin.get("/api/v1/auth/me").json()
    assert me["user"]["username"] == "pat" and me["user"]["sso"] is True


def test_sso_auto_create_and_domain_check(idp, admin):
    admin.put("/api/v1/auth/sso/config", json={"auto_create": True, "default_role": "editor"})
    idp.claims = {"email": "sam@other.org"}
    r = _sso_round_trip(admin, idp)
    assert "sso_error" in r.headers["location"]
    login_as(admin, "admin", ADMIN["password"])
    idp.claims = {"email": "sam@example.com", "sub": "sam1"}
    r = _sso_round_trip(admin, idp)
    assert r.headers["location"] == "/"
    me = admin.get("/api/v1/auth/me").json()
    assert me["user"]["username"] == "sam@example.com" and me["user"]["role"] == "editor"


def test_sso_rejects_bad_tokens(idp, admin):
    admin.put("/api/v1/auth/sso/config", json={"auto_create": True})
    for bad in ({"aud": "someone-else"}, {"iss": "https://evil.example"}, {"exp": time.time() - 3600},
                {"nonce": "wrong"}):
        login_as(admin, "admin", ADMIN["password"])
        idp.claims = bad
        r = _sso_round_trip(admin, idp)
        assert "sso_error" in r.headers["location"], bad
    # a token signed by another key
    other = FakeIdP()
    other.nonce = "n"
    jwks = idp.jwks()
    with pytest.raises(sso.SSOError):
        sso.verify_id_token(other.id_token(), jwks, ISSUER, "signmaster", "n")


def test_sso_state_must_match_cookie(idp, admin):
    admin.cookies.clear()
    r = admin.get("/api/v1/auth/sso/start", follow_redirects=False)
    q = parse_qs(urlparse(r.headers["location"]).query)
    admin.cookies.clear()
    r = admin.get(f"/api/v1/auth/sso/callback?state={q['state'][0]}&code=c", follow_redirects=False)
    assert "sso_error" in r.headers["location"]
