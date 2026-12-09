"""Single sign-on with one or more OpenID Connect providers (Microsoft Entra ID / Microsoft 365,
Google, Okta, Authentik, Keycloak...) and Sign in with Apple. Authorisation code flow with PKCE
(Apple: without PKCE, with a signed client secret and a form-post reply); the ID token's signature
is checked against the provider's published keys."""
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

SETTING_KEY = "_sso"   # leading underscore: never returned by the public settings endpoint (old single provider)
PROVIDERS_KEY = "_sso_providers"
APPLE_ISSUER = "https://appleid.apple.com"
KINDS = ("oidc", "apple")
SECRET_FIELDS = ("client_secret", "private_key")
LEGACY_ID = "work"
STATE_COOKIE = "sm_sso"
STATE_TTL = 600
ROLES_ALLOWED = ("viewer", "editor")

DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": False, "button_label": "Sign in with your work account", "issuer": "", "client_id": "",
    "client_secret": "", "allowed_domains": [], "auto_create": False, "default_role": "viewer",
    "public_url": "",
}

PROVIDER_DEFAULTS: dict[str, Any] = {
    "id": "", "kind": "oidc", "enabled": False, "button_label": "", "issuer": "", "client_id": "",
    "client_secret": "", "team_id": "", "key_id": "", "private_key": "", "allowed_domains": [],
    "auto_create": False, "default_role": "viewer",
}

# Tests replace this with an httpx.MockTransport.
transport: httpx.BaseTransport | None = None


class SSOError(Exception):
    pass


def _client() -> httpx.Client:
    return httpx.Client(timeout=10, transport=transport, follow_redirects=False)


def _dec(v: str) -> str:
    try:
        return secretbox.decrypt(v or "")
    except secretbox.SecretKeyError:
        return ""


def load_all(db) -> dict[str, Any]:
    """{"public_url": str, "providers": [provider with secrets decrypted]}. Converts the old single
    provider setting the first time."""
    from .store import get_setting
    raw = get_setting(db, PROVIDERS_KEY)
    if raw is None:
        old = get_setting(db, SETTING_KEY) or {}
        provs = []
        if old.get("issuer") or old.get("client_id"):
            provs.append({**PROVIDER_DEFAULTS, **{k: v for k, v in old.items() if k in PROVIDER_DEFAULTS}, "id": LEGACY_ID, "kind": "oidc"})
        raw = {"public_url": old.get("public_url", ""), "providers": provs}
    out = []
    for p in raw.get("providers") or []:
        q = {**PROVIDER_DEFAULTS, **p}
        for f in SECRET_FIELDS:
            q[f] = _dec(q.get(f) or "")
        out.append(q)
    return {"public_url": raw.get("public_url") or "", "providers": out}


def save_all(db, data: dict[str, Any]) -> None:
    from .store import set_setting
    stored = []
    for p in data["providers"]:
        q = dict(p)
        for f in SECRET_FIELDS:
            q[f] = secretbox.encrypt(q[f]) if q.get(f) else ""
        stored.append(q)
    set_setting(db, PROVIDERS_KEY, {"public_url": data.get("public_url") or "", "providers": stored})


def _slug(label: str, taken: set[str]) -> str:
    import re
    base = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:24] or "sso"
    name, n = base, 2
    while name in taken:
        name, n = f"{base}-{n}", n + 1
    return name


def _load_apple_key(pem: str):
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    try:
        key = load_pem_private_key(pem.strip().encode(), password=None)
    except Exception as exc:
        raise SSOError("The Apple private key must be the .p8 file's contents (BEGIN PRIVATE KEY)") from exc
    if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp256r1":
        raise SSOError("The Apple private key must be an EC P-256 key from Apple's Keys page")
    return key


def validate(p: dict[str, Any]) -> dict[str, Any]:
    if p["kind"] not in KINDS:
        raise SSOError("Unknown provider type")
    if p["default_role"] not in ROLES_ALLOWED:
        raise SSOError(f"Default role must be one of {', '.join(ROLES_ALLOWED)}")
    p["allowed_domains"] = [d.strip().lower().lstrip("@") for d in p.get("allowed_domains") or [] if str(d).strip()]
    p["button_label"] = str(p.get("button_label") or "").strip()[:80]
    if p["kind"] == "apple":
        p["issuer"] = APPLE_ISSUER
        p["button_label"] = p["button_label"] or "Sign in with Apple"
        if p["private_key"]:
            _load_apple_key(p["private_key"])
        if p["enabled"] and not (p["client_id"] and p["team_id"] and p["key_id"] and p["private_key"]):
            raise SSOError("Sign in with Apple needs a Services ID, Team ID, Key ID and the private key")
    else:
        p["issuer"] = str(p["issuer"]).strip().rstrip("/")
        p["button_label"] = p["button_label"] or "Sign in with your work account"
        if p["enabled"] and not (p["issuer"].startswith("https://") and p["client_id"] and p["client_secret"]):
            raise SSOError("Single sign-on needs an https issuer URL, a client ID and a client secret")
    return p


def save_provider(db, pid: str | None, values: dict[str, Any]) -> dict[str, Any]:
    """Create (pid None) or update a provider. Blank or masked secrets keep the stored ones."""
    data = load_all(db)
    provs = data["providers"]
    if pid is None:
        cur = {**PROVIDER_DEFAULTS, "kind": values.get("kind") or "oidc"}
        cur["id"] = _slug(values.get("button_label") or cur["kind"], {p["id"] for p in provs})
    else:
        cur = next((p for p in provs if p["id"] == pid), None)
        if cur is None:
            raise KeyError(pid)
        cur = dict(cur)
    for k in PROVIDER_DEFAULTS:
        if k in ("id",) or k not in values:
            continue
        if k == "kind" and pid is not None:
            continue
        if k in SECRET_FIELDS and values[k] in (None, "", "********"):
            continue
        cur[k] = values[k]
    cur = validate(cur)
    data["providers"] = [cur if p["id"] == cur["id"] else p for p in provs] if pid else provs + [cur]
    if "public_url" in values and values["public_url"] is not None:
        data["public_url"] = str(values["public_url"]).strip().rstrip("/")
    save_all(db, data)
    return public_provider(cur)


def delete_provider(db, pid: str) -> bool:
    data = load_all(db)
    n = len(data["providers"])
    data["providers"] = [p for p in data["providers"] if p["id"] != pid]
    if len(data["providers"]) == n:
        return False
    save_all(db, data)
    return True


def get_provider(db, pid: str | None) -> dict[str, Any] | None:
    """An enabled provider by id; with no id, the first enabled one."""
    for p in load_all(db)["providers"]:
        if p["enabled"] and (pid is None or p["id"] == pid):
            return p
    return None


def public_provider(p: dict[str, Any]) -> dict[str, Any]:
    return {**p, **{f: "********" if p.get(f) else "" for f in SECRET_FIELDS}}


# The original single-provider API (PUT /auth/sso/config) works on the provider with id "work".
def load_config(db) -> dict[str, Any]:
    data = load_all(db)
    p = next((x for x in data["providers"] if x["id"] == LEGACY_ID), None) or \
        {**PROVIDER_DEFAULTS, "button_label": DEFAULT_CONFIG["button_label"]}
    return {**{k: p.get(k, v) for k, v in DEFAULT_CONFIG.items()}, "public_url": data["public_url"]}


def save_config(db, values: dict[str, Any]) -> dict[str, Any]:
    data = load_all(db)
    exists = any(x["id"] == LEGACY_ID for x in data["providers"])
    vals = {k: v for k, v in values.items() if k in DEFAULT_CONFIG}
    if not exists:
        cur = validate({**PROVIDER_DEFAULTS, "button_label": DEFAULT_CONFIG["button_label"],
                        **{k: v for k, v in vals.items() if k in PROVIDER_DEFAULTS and not (k == "client_secret" and v in ("", "********"))},
                        "id": LEGACY_ID, "kind": "oidc"})
        data["providers"].insert(0, cur)
        if vals.get("public_url") is not None:
            data["public_url"] = str(vals["public_url"]).strip().rstrip("/")
        save_all(db, data)
    else:
        save_provider(db, LEGACY_ID, vals)
    return public_config(load_config(db))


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
    provider: str = LEGACY_ID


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
    _pending[state] = _Pending(nonce, verifier, redirect_uri, now + STATE_TTL, cfg.get("id") or LEGACY_ID)
    if cfg.get("kind") == "apple":
        # Apple sends the name and email only with form_post, and doesn't take PKCE.
        q = {"response_type": "code", "response_mode": "form_post", "client_id": cfg["client_id"],
             "redirect_uri": redirect_uri, "scope": "name email", "state": state, "nonce": nonce}
    else:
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


def pending_provider(state: str) -> str | None:
    """Which provider a sign-in in progress belongs to."""
    p = _pending.get(state or "")
    return p.provider if p else None


def apple_client_secret(cfg: dict[str, Any], now: float | None = None) -> str:
    """Apple's client secret: a short-lived JWT signed with the team's private key (ES256)."""
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    key = _load_apple_key(cfg["private_key"])
    t = int(time.time() if now is None else now)
    h = _b64url(json.dumps({"alg": "ES256", "kid": cfg["key_id"]}, separators=(",", ":")).encode())
    c = _b64url(json.dumps({"iss": cfg["team_id"], "iat": t, "exp": t + 300, "aud": APPLE_ISSUER,
                            "sub": cfg["client_id"]}, separators=(",", ":")).encode())
    r, s_ = decode_dss_signature(key.sign(f"{h}.{c}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"{h}.{c}.{_b64url(r.to_bytes(32, 'big') + s_.to_bytes(32, 'big'))}"


def finish(cfg: dict[str, Any], state: str, cookie_state: str | None, code: str) -> dict[str, Any]:
    """Exchange the code and return the verified ID token claims."""
    if not state or not cookie_state or not secrets.compare_digest(state, cookie_state):
        raise SSOError("This sign-in link didn't start in this browser. Try again.")
    p = _pending.pop(state, None)
    if p is None or p.expires < time.monotonic():
        raise SSOError("The sign-in took too long. Try again.")
    if p.provider != (cfg.get("id") or LEGACY_ID):
        raise SSOError("This sign-in started with a different provider. Try again.")
    meta = discovery(cfg["issuer"])
    form = {"grant_type": "authorization_code", "code": code, "redirect_uri": p.redirect_uri, "client_id": cfg["client_id"]}
    if cfg.get("kind") == "apple":
        form["client_secret"] = apple_client_secret(cfg)
    else:
        form.update(client_secret=cfg["client_secret"], code_verifier=p.verifier)
    with _client() as c:
        r = c.post(meta["token_endpoint"], data=form)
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
    verified = claims.get("email_verified")
    if not email or "@" not in str(email) or verified is False or str(verified).lower() == "false":
        return None
    return str(email).strip().lower()
