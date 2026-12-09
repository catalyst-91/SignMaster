"""Passkeys, checked with a small software authenticator (ES256, "none" attestation)."""
from __future__ import annotations

import base64
import hashlib
import json
import os

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from conftest import ADMIN, login_as, make_user

ORIGIN = "http://testserver"
RP_ID = "testserver"


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class SoftKey:
    def __init__(self, uv: bool = True):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred_id = os.urandom(32)
        self.count = 0
        self.uv = uv
        self.user_handle = b""

    def _flags(self, at: bool) -> int:
        return 0x01 | (0x04 if self.uv else 0) | (0x40 if at else 0)

    def register(self, options: dict, origin: str = ORIGIN) -> dict:
        self.user_handle = unb64(options["user"]["id"])
        n = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        auth = (hashlib.sha256(options["rp"]["id"].encode()).digest() + bytes([self._flags(True)]) + self.count.to_bytes(4, "big")
                + bytes(16) + len(self.cred_id).to_bytes(2, "big") + self.cred_id + cose)
        client = json.dumps({"type": "webauthn.create", "challenge": options["challenge"], "origin": origin, "crossOrigin": False}).encode()
        att = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
        return {"id": b64(self.cred_id), "rawId": b64(self.cred_id), "type": "public-key",
                "response": {"clientDataJSON": b64(client), "attestationObject": b64(att), "transports": ["internal"]}}

    def sign(self, options: dict, origin: str = ORIGIN) -> dict:
        self.count += 1
        auth = hashlib.sha256(options["rpId"].encode()).digest() + bytes([self._flags(False)]) + self.count.to_bytes(4, "big")
        client = json.dumps({"type": "webauthn.get", "challenge": options["challenge"], "origin": origin, "crossOrigin": False}).encode()
        sig = self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64(self.cred_id), "rawId": b64(self.cred_id), "type": "public-key",
                "response": {"clientDataJSON": b64(client), "authenticatorData": b64(auth), "signature": b64(sig),
                             "userHandle": b64(self.user_handle)}}


def add_passkey(client, key: SoftKey, name="Laptop") -> dict:
    start = client.post("/api/v1/auth/passkeys/register/start").json()
    assert start["options"]["rp"]["id"] == RP_ID
    assert start["options"]["authenticatorSelection"]["residentKey"] == "required"
    r = client.post("/api/v1/auth/passkeys/register/finish", json={"ticket": start["ticket"], "credential": key.register(start["options"]), "name": name})
    assert r.status_code == 200, r.text
    return r.json()


def passkey_login(client, key: SoftKey, origin: str = ORIGIN):
    client.cookies.clear()
    start = client.post("/api/v1/auth/passkeys/login/start").json()
    assert "allowCredentials" not in start["options"] or not start["options"]["allowCredentials"]
    return client.post("/api/v1/auth/passkeys/login/finish", json={"ticket": start["ticket"], "credential": key.sign(start["options"], origin)})


def test_passkey_add_sign_in_rename_remove(admin):
    key = SoftKey()
    pk = add_passkey(admin, key)
    assert pk["name"] == "Laptop" and pk["transports"] == ["internal"]
    # the same passkey can't be added twice (it's excluded, and refused if sent anyway)
    start = admin.post("/api/v1/auth/passkeys/register/start").json()
    assert start["options"]["excludeCredentials"][0]["id"] == b64(key.cred_id)
    r = admin.post("/api/v1/auth/passkeys/register/finish", json={"ticket": start["ticket"], "credential": key.register(start["options"])})
    assert r.status_code == 409

    r = passkey_login(admin, key)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["username"] == "admin"
    assert admin.get("/api/v1/auth/me").status_code == 200
    rows = admin.get("/api/v1/auth/passkeys").json()
    assert rows[0]["last_used_at"]

    # a replayed answer (same challenge ticket) is refused, as is a sign-in from another site
    start = admin.post("/api/v1/auth/passkeys/login/start").json()
    cred = key.sign(start["options"])
    assert admin.post("/api/v1/auth/passkeys/login/finish", json={"ticket": start["ticket"], "credential": cred}).status_code == 200
    assert admin.post("/api/v1/auth/passkeys/login/finish", json={"ticket": start["ticket"], "credential": cred}).status_code == 400
    assert passkey_login(admin, key, origin="https://evil.example").status_code == 401
    login_as(admin, ADMIN["username"], ADMIN["password"])

    assert admin.patch(f"/api/v1/auth/passkeys/{pk['id']}", json={"name": "Work Mac"}).json()["name"] == "Work Mac"
    assert admin.delete(f"/api/v1/auth/passkeys/{pk['id']}").json()["ok"]
    assert passkey_login(admin, key).status_code == 401


def test_passkey_needs_user_verification_and_belongs_to_its_owner(admin, client):
    weak = SoftKey(uv=False)
    start = admin.post("/api/v1/auth/passkeys/register/start").json()
    r = admin.post("/api/v1/auth/passkeys/register/finish", json={"ticket": start["ticket"], "credential": weak.register(start["options"])})
    assert r.status_code == 400

    key = SoftKey()
    pk = add_passkey(admin, key)
    make_user(admin, "eddie", "editor")
    login_as(client, "eddie", "Passw0rdLong")
    assert client.get("/api/v1/auth/passkeys").json() == []
    assert client.delete(f"/api/v1/auth/passkeys/{pk['id']}").status_code == 404
    # a deactivated account can't sign in with its passkey
    login_as(admin, ADMIN["username"], ADMIN["password"])
    users = admin.get("/api/v1/users").json()
    ed = next(u for u in users if u["username"] == "eddie")
    ed_key = SoftKey()
    login_as(client, "eddie", "Passw0rdLong")
    add_passkey(client, ed_key)
    login_as(admin, ADMIN["username"], ADMIN["password"])  # admin and client are the same test client
    assert admin.patch(f"/api/v1/users/{ed['id']}", json={"is_active": False}).status_code == 200
    assert passkey_login(client, ed_key).status_code == 403


def test_passkey_skips_the_code_step_and_counts_for_the_policy(admin):
    key = SoftKey()
    add_passkey(admin, key)
    admin.put("/api/v1/settings", json={"values": {"security": {"require_mfa": "all"}}})
    r = passkey_login(admin, key)
    assert r.status_code == 200 and r.json()["mfa_enrol_required"] is False
    assert "mfa_required" not in r.json()
