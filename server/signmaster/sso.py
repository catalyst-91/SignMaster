"""Single sign-on with any OpenID Connect provider (Microsoft Entra ID / Microsoft 365, Google
Workspace, Okta, Authentik, Keycloak...). Authorisation code flow with PKCE; the ID token's RS256
signature is checked against the provider's published keys."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from . import secretbox

SETTING_KEY = "_sso"   # leading underscore: never returned by the public settings endpoint
STATE_COOKIE = "sm_sso"
STATE_TTL = 600
ROLES_ALLOWED = ("viewer", "editor")

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": False, "button_label": "Sign in with your work account", "issuer": "", "client_id": "",
    "client_secret": "", "allowed_domains": [], "auto_create": False, "default_role": "viewer",
    "public_url": "",
}

# Tests replace this with an httpx.MockTransport.
transport: httpx.BaseTransport | None = None


class SSOError(Exception):
    pass


def _client() -> httpx.Client:
    return httpx.Client(timeout=10, transport=transport, follow_redirects=False)


def load_config(db) -> dict[str, Any]:
    from .store import get_setting
    cfg = {**DEFAULT_CONFIG, **(get_setting(db, SETTING_KEY) or {})}
    try:
        cfg["client_secret"] = secretbox.decrypt(cfg.get("client_secret") or "")
    except secretbox.SecretKeyError:
        cfg["client_secret"] = ""
    return cfg


def save_config(db, values: dict[str, Any]) -> dict[str, Any]:
    from .store import set_setting
    cur = load_config(db)
    for k in DEFAULT_CONFIG:
        if k in values and not (k == "client_secret" and values[k] in (None, "", "********")):
            cur[k] = values[k]
    cur["issuer"] = str(cur["issuer"]).strip().rstrip("/")
    cur["allowed_domains"] = [d.strip().lower().lstrip("@") for d in cur.get("allowed_domains") or [] if d.strip()]
    if cur["default_role"] not in ROLES_ALLOWED:
        raise SSOError(f"Default role must be one of {', '.join(ROLES_ALLOWED)}")
    if cur["enabled"] and not (cur["issuer"].startswith("https://") and cur["client_id"] and cur["client_secret"]):
        raise SSOError("Single sign-on needs an https issuer URL, a client ID and a client secret")
    stored = {**cur, "client_secret": secretbox.encrypt(cur["client_secret"]) if cur["client_secret"] else ""}
    set_setting(db, SETTING_KEY, stored)
    return public_config(cur)


def public_config(cfg: dict[str, Any]) -> dict[str, Any]:
    return {**cfg, "client_secret": "********" if cfg.get("client_secret") else ""}


_cache: dict[str, tuple[float, Any]] = {}
_cache_lock = threading.Lock()


def _cached_json(url: str, ttl: float = 3600) -> Any:
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(url)
        if hit and hit[0] > now:
            return hit[1]
    with _client() as c:
        r = c.get(url)
    if r.status_code != 200:
        raise SSOError(f"Identity provider returned {r.status_code} for {url}")
    data = r.json()
    with _cache_lock:
        _cache[url] = (now + ttl, data)
    return data


def reset_cache() -> None:
    with _cache_lock:
        _cache.clear()
    _pending.clear()


def discovery(issuer: str) -> dict[str, Any]:
    return _cached_json(issuer.rstrip("/") + "/.well-known/openid-configuration")


@dataclass
class _Pending:
    nonce: str
    verifier: str
    redirect_uri: str
    expires: float


_pending: dict[str, _Pending] = {}


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64url(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def start(cfg: dict[str, Any], redirect_uri: str) -> tuple[str, str]:
    """Return (authorisation URL, state)."""
    meta = discovery(cfg["issuer"])
    state, nonce, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    now = time.monotonic()
    for k in [k for k, v in _pending.items() if v.expires < now]:
        _pending.pop(k, None)
    _pending[state] = _Pending(nonce, verifier, redirect_uri, now + STATE_TTL)
    challenge = _b64url(hashlib.sha256(verifier.encode()).digest())
    q = {"response_type": "code", "client_id": cfg["client_id"], "redirect_uri": redirect_uri,
         "scope": "openid email profile", "state": state, "nonce": nonce,
         "code_challenge": challenge, "code_challenge_method": "S256"}
    return meta["authorization_endpoint"] + ("&" if "?" in meta["authorization_endpoint"] else "?") + urlencode(q), state


def _public_key(jwk: dict[str, Any]):
    if jwk.get("kty") == "RSA":
        n = int.from_bytes(_unb64url(jwk["n"]), "big")
        e = int.from_bytes(_unb64url(jwk["e"]), "big")
        return rsa.RSAPublicNumbers(e, n).public_key()
    if jwk.get("kty") == "EC" and jwk.get("crv") == "P-256":
        x = int.from_bytes(_unb64url(jwk["x"]), "big")
        y = int.from_bytes(_unb64url(jwk["y"]), "big")
        return ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()
    raise SSOError("Unsupported signing key type from identity provider")


def verify_id_token(token: str, jwks: dict[str, Any], issuer: str, client_id: str, nonce: str,
                    now: float | None = None) -> dict[str, Any]:
    try:
        h64, p64, s64 = token.split(".")
        header = json.loads(_unb64url(h64))
        claims = json.loads(_unb64url(p64))
        sig = _unb64url(s64)
    except Exception as exc:
        raise SSOError("ID token is malformed") from exc
    alg = header.get("alg")
    if alg not in ("RS256", "ES256"):
        raise SSOError(f"ID token algorithm {alg!r} is not accepted")
    keys = [k for k in jwks.get("keys", []) if not header.get("kid") or k.get("kid") == header.get("kid")]
    if not keys:
        raise SSOError("ID token was signed with an unknown key")
    signed = f"{h64}.{p64}".encode()
    ok = False
    for jwk in keys:
        try:
            key = _public_key(jwk)
            if alg == "RS256" and isinstance(key, rsa.RSAPublicKey):
                key.verify(sig, signed, padding.PKCS1v15(), hashes.SHA256())
                ok = True
            elif alg == "ES256" and isinstance(key, ec.EllipticCurvePublicKey) and len(sig) == 64:
                der = encode_dss_signature(int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big"))
                key.verify(der, signed, ec.ECDSA(hashes.SHA256()))
                ok = True
        except (InvalidSignature, SSOError, ValueError):
            continue
        if ok:
            break
    if not ok:
        raise SSOError("ID token signature is invalid")
    t = time.time() if now is None else now
    aud = claims.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    if claims.get("iss", "").rstrip("/") != issuer.rstrip("/"):
        raise SSOError("ID token was issued by a different provider")
    if client_id not in auds:
        raise SSOError("ID token is for a different application")
    if float(claims.get("exp", 0)) < t - 60:
        raise SSOError("ID token has expired")
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise SSOError("ID token nonce does not match this sign-in")
    return claims


def finish(cfg: dict[str, Any], state: str, cookie_state: str | None, code: str) -> dict[str, Any]:
    """Exchange the code and return the verified ID token claims."""
    if not state or not cookie_state or not secrets.compare_digest(state, cookie_state):
        raise SSOError("This sign-in link didn't start in this browser. Try again.")
    p = _pending.pop(state, None)
    if p is None or p.expires < time.monotonic():
        raise SSOError("The sign-in took too long. Try again.")
    meta = discovery(cfg["issuer"])
    with _client() as c:
        r = c.post(meta["token_endpoint"], data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": p.redirect_uri,
            "client_id": cfg["client_id"], "client_secret": cfg["client_secret"], "code_verifier": p.verifier})
    if r.status_code != 200:
        raise SSOError(f"The identity provider refused the sign-in ({r.status_code})")
    id_token = r.json().get("id_token")
    if not id_token:
        raise SSOError("The identity provider returned no ID token")
    jwks = _cached_json(meta["jwks_uri"])
    try:
        return verify_id_token(id_token, jwks, meta.get("issuer", cfg["issuer"]), cfg["client_id"], p.nonce)
    except SSOError as exc:
        if "unknown key" not in str(exc):
            raise
        with _cache_lock:  # the provider may have rotated keys
            _cache.pop(meta["jwks_uri"], None)
        return verify_id_token(id_token, _cached_json(meta["jwks_uri"]), meta.get("issuer", cfg["issuer"]),
                               cfg["client_id"], p.nonce)


def claim_email(claims: dict[str, Any]) -> str | None:
    email = claims.get("email") or claims.get("preferred_username") or claims.get("upn")
    if not email or "@" not in str(email) or claims.get("email_verified") is False:
        return None
    return str(email).strip().lower()
