"""Authentication: first-run setup, login/logout, sessions, password management."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import mfa, secretbox, sso
from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import SESSION_COOKIE, Actor, client_ip, current_actor, mfa_enrolment_required, require
from ..models import Organization, PasswordReset, Site, User, UserIdentity, UserSession
from ..ratelimit import limiter
from ..security import (
    ROLE_PERMISSIONS, effective_permissions, hash_password, needs_rehash, new_token, token_hash, validate_password_strength,
    verify_password,
)
from ..store import get_setting, set_setting
from .common import ser_user

router = APIRouter(prefix="/auth", tags=["auth"])

# A precomputed hash so failed lookups take the same time as real verifications.
_DUMMY_HASH = hash_password("timing-equaliser-Password1")


class SetupIn(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.@-]+$")
    password: str = Field(min_length=10, max_length=256)
    display_name: str = ""
    server_name: str = "SIGNMASTER"
    site_name: str = "Main Site"
    timezone: str = "Australia/Brisbane"


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=256)


class ResetIn(BaseModel):
    token: str
    new_password: str = Field(min_length=10, max_length=256)


def users_exist(db: Session) -> bool:
    return (db.scalar(select(func.count(User.id))) or 0) > 0


@router.get("/setup")
def setup_status(db: Session = Depends(get_db)):
    return {"needs_setup": not users_exist(db), "server_name": get_setting(db, "server_name")}


@router.post("/setup")
def first_run_setup(body: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if users_exist(db):
        raise HTTPException(409, "Setup has already been completed")
    if err := validate_password_strength(body.password):
        raise HTTPException(422, err)
    if not limiter.hit(f"setup:{client_ip(request)}", 10, 60):
        raise HTTPException(429, "Too many attempts")
    from zoneinfo import ZoneInfo
    try:
        ZoneInfo(body.timezone)
    except Exception:
        raise HTTPException(422, "Unknown timezone")
    if db.get(Organization, 1) is None:
        db.add(Organization(id=1, name=body.server_name))
    if not db.scalar(select(Site).limit(1)):
        db.add(Site(name=body.site_name, timezone=body.timezone))
    user = User(username=body.username, display_name=body.display_name or body.username,
                password_hash=hash_password(body.password), role="super_admin")
    db.add(user)
    set_setting(db, "server_name", body.server_name)
    set_setting(db, "default_timezone", body.timezone)
    set_setting(db, "setup_complete", True)
    db.flush()
    audit(db, None, "setup.complete", "user", user.id, {"username": user.username}, client_ip(request))
    token = _start_session(db, user, request, response)
    db.commit()
    return {"user": ser_user(user), "token": token}


def _start_session(db: Session, user: User, request: Request, response: Response) -> str:
    s = get_settings()
    token = new_token("sms_")
    db.add(UserSession(user_id=user.id, token_hash=token_hash(token),
                       expires_at=datetime.now(timezone.utc) + timedelta(hours=s.session_hours),
                       ip=client_ip(request), user_agent=(request.headers.get("user-agent") or "")[:300]))
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="strict", secure=s.secure_cookies,
                        max_age=s.session_hours * 3600, path="/")
    return token


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    ip = client_ip(request)
    uname = body.username.strip()
    if not limiter.hit(f"login:ip:{ip}", s.login_max_attempts * 4, s.login_window_seconds) or \
            not limiter.hit(f"login:user:{uname.lower()}", s.login_max_attempts * 2, s.login_window_seconds):
        raise HTTPException(429, "Too many login attempts. Try again later.")
    user = db.scalar(select(User).where(func.lower(User.username) == uname.lower()))
    now = datetime.now(timezone.utc)
    if user is None:
        verify_password(_DUMMY_HASH, body.password)
        raise HTTPException(401, "Invalid username or password")
    if user.locked_until and user.locked_until > now:
        raise HTTPException(423, "Account temporarily locked after repeated failed logins")
    if not verify_password(user.password_hash, body.password):
        user.failed_logins += 1
        if user.failed_logins >= s.login_max_attempts:
            user.locked_until = now + timedelta(minutes=s.lockout_minutes)
            user.failed_logins = 0
            audit(db, None, "auth.lockout", "user", user.id, {"username": user.username}, ip)
        audit(db, None, "auth.login_failed", "user", user.id, {"username": user.username}, ip)
        db.commit()
        raise HTTPException(401, "Invalid username or password")
    if not user.is_active:
        raise HTTPException(403, "Account is deactivated")
    if user.must_change_password and user.temp_password_expires_at and user.temp_password_expires_at < now:
        raise HTTPException(401, "This temporary password has expired. Ask whoever added you to send a new invite.")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.failed_logins = 0
    user.locked_until = None
    if user.mfa_secret:
        db.commit()
        return {"mfa_required": True, "mfa_token": mfa.challenges.create(user.id)}
    return _complete_login(db, user, request, response, "password")


def _complete_login(db: Session, user: User, request: Request, response: Response, method: str) -> dict:
    ip = client_ip(request)
    user.last_login_at = datetime.now(timezone.utc)
    token = _start_session(db, user, request, response)
    audit(db, Actor("user", user.id, user.username, user.role, ip), "auth.login", "user", user.id, {"method": method})
    db.commit()
    return {"user": ser_user(user), "token": token, "permissions": sorted(effective_permissions(user.role, user.turned_off)),
            "mfa_enrol_required": mfa_enrolment_required(db, user)}


# ---------------------------------------------------------------- two-factor sign-in
class MfaVerifyIn(BaseModel):
    mfa_token: str = Field(max_length=100)
    code: str = Field(max_length=32)


class MfaCodeIn(BaseModel):
    code: str = Field(max_length=32)


class MfaDisableIn(BaseModel):
    password: str = Field(max_length=256)
    code: str = Field(max_length=32)


def _check_second_factor(db: Session, user: User, code: str) -> str | None:
    """Accept a current authenticator code or an unused recovery code. Returns the kind used."""
    secret = secretbox.decrypt(user.mfa_secret) if user.mfa_secret else None
    if secret:
        step = mfa.verify_totp(secret, code, user.mfa_last_step)
        if step is not None:
            user.mfa_last_step = step
            return "totp"
    remaining = mfa.use_recovery_code(user.mfa_recovery, code)
    if remaining is not None:
        user.mfa_recovery = remaining
        return "recovery"
    return None


@router.post("/mfa/verify")
def mfa_verify(body: MfaVerifyIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Second step of sign-in: the code from the authenticator app (or a recovery code)."""
    ip = client_ip(request)
    if not limiter.hit(f"mfa:ip:{ip}", 30, 300):
        raise HTTPException(429, "Too many attempts. Try again later.")
    uid = mfa.challenges.attempt(body.mfa_token)
    user = db.get(User, uid) if uid else None
    if user is None or not user.is_active or not user.mfa_secret:
        raise HTTPException(401, "This sign-in has expired. Enter your password again.")
    kind = _check_second_factor(db, user, body.code)
    if kind is None:
        audit(db, None, "auth.mfa_failed", "user", user.id, {"username": user.username}, ip)
        db.commit()
        raise HTTPException(401, "That code didn't work. Check the time on your phone and try again.")
    mfa.challenges.finish(body.mfa_token)
    out = _complete_login(db, user, request, response, f"password+{kind}")
    out["recovery_codes_left"] = len(user.mfa_recovery or [])
    return out


def _me_user(actor: Actor, db: Session) -> User:
    if actor.user is None:
        raise HTTPException(400, "Only user accounts can use two-factor sign-in")
    return db.get(User, actor.user.id)


@router.get("/mfa")
def mfa_status(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    user = _me_user(actor, db)
    return {"enabled": bool(user.mfa_secret), "pending": bool(user.mfa_pending),
            "recovery_codes_left": len(user.mfa_recovery or []), "sso": bool(user.sso_subject),
            "enrol_required": mfa_enrolment_required(db, user)}


@router.post("/mfa/setup")
def mfa_setup(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    """Start enrolment: a new secret to scan into an authenticator app. Not active until confirmed."""
    user = _me_user(actor, db)
    if user.mfa_secret:
        raise HTTPException(409, "Two-factor sign-in is already on. Turn it off first to move to a new phone.")
    secret = mfa.new_secret()
    user.mfa_pending = secretbox.encrypt(secret)
    db.commit()
    uri = mfa.otpauth_uri(secret, user.username, get_setting(db, "server_name") or "SIGNMASTER")
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": mfa.qr_svg(uri)}


@router.post("/mfa/enable")
def mfa_enable(body: MfaCodeIn, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    user = _me_user(actor, db)
    if not user.mfa_pending:
        raise HTTPException(409, "Start the set-up first")
    if not limiter.hit(f"mfa:enable:{user.id}", 10, 300):
        raise HTTPException(429, "Too many attempts. Try again later.")
    secret = secretbox.decrypt(user.mfa_pending)
    step = mfa.verify_totp(secret, body.code)
    if step is None:
        raise HTTPException(400, "That code didn't match. Check the time on your phone and try again.")
    codes, hashes = mfa.new_recovery_codes()
    user.mfa_secret, user.mfa_pending, user.mfa_last_step, user.mfa_recovery = user.mfa_pending, None, step, hashes
    audit(db, actor, "auth.mfa_enabled", "user", user.id)
    db.commit()
    return {"enabled": True, "recovery_codes": codes}


@router.post("/mfa/recovery-codes")
def mfa_new_recovery(body: MfaCodeIn, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    user = _me_user(actor, db)
    if not user.mfa_secret:
        raise HTTPException(409, "Two-factor sign-in is off")
    step = mfa.verify_totp(secretbox.decrypt(user.mfa_secret), body.code, user.mfa_last_step)
    if step is None:
        raise HTTPException(400, "That code didn't match")
    codes, hashes = mfa.new_recovery_codes()
    user.mfa_last_step, user.mfa_recovery = step, hashes
    audit(db, actor, "auth.mfa_recovery_regenerated", "user", user.id)
    db.commit()
    return {"recovery_codes": codes}


@router.post("/mfa/disable")
def mfa_disable(body: MfaDisableIn, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    user = _me_user(actor, db)
    if not user.mfa_secret:
        return {"enabled": False}
    if not verify_password(user.password_hash, body.password) or _check_second_factor(db, user, body.code) is None:
        db.commit()
        raise HTTPException(400, "Password or code is incorrect")
    user.mfa_secret = user.mfa_pending = None
    user.mfa_recovery = None
    user.mfa_last_step = None
    audit(db, actor, "auth.mfa_disabled", "user", user.id)
    db.commit()
    return {"enabled": False}


# ---------------------------------------------------------------- single sign-on (OpenID Connect)
class SsoConfigIn(BaseModel):
    enabled: bool | None = None
    button_label: str | None = Field(default=None, max_length=80)
    issuer: str | None = Field(default=None, max_length=500)
    client_id: str | None = Field(default=None, max_length=300)
    client_secret: str | None = Field(default=None, max_length=1000)
    allowed_domains: list[str] | None = None
    auto_create: bool | None = None
    default_role: str | None = None
    public_url: str | None = Field(default=None, max_length=500)


@router.get("/sso")
def sso_public(db: Session = Depends(get_db)):
    """What the sign-in page needs to show the single sign-on buttons."""
    provs = [{"id": p["id"], "kind": p["kind"], "label": p["button_label"]} for p in sso.load_all(db)["providers"] if p["enabled"]]
    return {"enabled": bool(provs), "button_label": provs[0]["label"] if provs else "", "providers": provs}


@router.get("/sso/config")
def sso_config(request: Request, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    cfg = sso.load_config(db)
    return {**sso.public_config(cfg), "redirect_uri": _redirect_uri(request, cfg)}


@router.put("/sso/config")
def sso_config_put(body: SsoConfigIn, request: Request, actor: Actor = Depends(require("system.manage")),
                   db: Session = Depends(get_db)):
    """The original single-provider setup; it edits the provider with the id "work"."""
    try:
        out = sso.save_config(db, body.model_dump(exclude_none=True))
    except sso.SSOError as exc:
        raise HTTPException(422, str(exc))
    audit(db, actor, "settings.sso", "settings", None,
          {k: v for k, v in body.model_dump(exclude_none=True).items() if k != "client_secret"})
    db.commit()
    return {**out, "redirect_uri": _redirect_uri(request, out)}


class SsoProviderIn(BaseModel):
    kind: str | None = Field(default=None, pattern="^(oidc|apple)$")
    enabled: bool | None = None
    button_label: str | None = Field(default=None, max_length=80)
    issuer: str | None = Field(default=None, max_length=500)
    client_id: str | None = Field(default=None, max_length=300)
    client_secret: str | None = Field(default=None, max_length=2000)
    team_id: str | None = Field(default=None, max_length=20)
    key_id: str | None = Field(default=None, max_length=20)
    private_key: str | None = Field(default=None, max_length=4000)
    allowed_domains: list[str] | None = None
    auto_create: bool | None = None
    default_role: str | None = None
    public_url: str | None = Field(default=None, max_length=500)


def _providers_out(request: Request, db: Session) -> dict[str, Any]:
    data = sso.load_all(db)
    return {"public_url": data["public_url"], "redirect_uri": _redirect_uri(request, data),
            "providers": [sso.public_provider(p) for p in data["providers"]]}


@router.get("/sso/providers")
def sso_providers(request: Request, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    return _providers_out(request, db)


@router.post("/sso/providers")
def sso_provider_add(body: SsoProviderIn, request: Request, actor: Actor = Depends(require("system.manage")),
                     db: Session = Depends(get_db)):
    try:
        p = sso.save_provider(db, None, body.model_dump(exclude_none=True))
    except sso.SSOError as exc:
        raise HTTPException(422, str(exc))
    audit(db, actor, "settings.sso_provider_add", "settings", None, {"id": p["id"], "kind": p["kind"]})
    db.commit()
    return {**_providers_out(request, db), "provider": p}


@router.put("/sso/providers/{pid}")
def sso_provider_put(pid: str, body: SsoProviderIn, request: Request, actor: Actor = Depends(require("system.manage")),
                     db: Session = Depends(get_db)):
    try:
        p = sso.save_provider(db, pid, body.model_dump(exclude_none=True))
    except KeyError:
        raise HTTPException(404, "No such provider")
    except sso.SSOError as exc:
        raise HTTPException(422, str(exc))
    audit(db, actor, "settings.sso_provider", "settings", None,
          {"id": pid, **{k: v for k, v in body.model_dump(exclude_none=True).items() if k not in sso.SECRET_FIELDS}})
    db.commit()
    return {**_providers_out(request, db), "provider": p}


@router.delete("/sso/providers/{pid}")
def sso_provider_delete(pid: str, request: Request, actor: Actor = Depends(require("system.manage")),
                        db: Session = Depends(get_db)):
    if not sso.delete_provider(db, pid):
        raise HTTPException(404, "No such provider")
    audit(db, actor, "settings.sso_provider_delete", "settings", None, {"id": pid})
    db.commit()
    return _providers_out(request, db)


def _redirect_uri(request: Request, cfg: dict) -> str:
    base = (cfg.get("public_url") or "").strip().rstrip("/") or str(request.base_url).rstrip("/")
    return base + "/api/v1/auth/sso/callback"


def _sso_fail(message: str) -> RedirectResponse:
    from urllib.parse import quote
    r = RedirectResponse("/?sso_error=" + quote(message), status_code=303)
    r.delete_cookie(sso.STATE_COOKIE, path="/api/v1/auth/sso")
    return r


@router.get("/sso/start")
def sso_start(request: Request, provider: str | None = None, db: Session = Depends(get_db)):
    cfg = sso.get_provider(db, provider)
    if cfg is None:
        raise HTTPException(404, "Single sign-on is not turned on")
    if not limiter.hit(f"sso:{client_ip(request)}", 30, 300):
        raise HTTPException(429, "Too many attempts")
    data = sso.load_all(db)
    try:
        url, state = sso.start(cfg, _redirect_uri(request, data))
    except (sso.SSOError, httpx.HTTPError) as exc:
        return _sso_fail(f"Couldn't reach the identity provider: {exc}")
    r = RedirectResponse(url, status_code=303)
    if cfg["kind"] == "apple":
        # Apple posts the reply back from its own site, so the cookie must be allowed on a cross-site
        # POST: SameSite=None, which browsers only accept with Secure (Apple requires https anyway).
        r.set_cookie(sso.STATE_COOKIE, state, httponly=True, samesite="none", secure=True,
                     max_age=sso.STATE_TTL, path="/api/v1/auth/sso")
    else:
        # Lax so the cookie comes back on the provider's top-level redirect to the callback.
        r.set_cookie(sso.STATE_COOKIE, state, httponly=True, samesite="lax", secure=get_settings().secure_cookies,
                     max_age=sso.STATE_TTL, path="/api/v1/auth/sso")
    return r


def _sso_username(db: Session, email: str) -> str:
    import re
    base = re.sub(r"[^A-Za-z0-9_.@-]", "", email)[:60] or "user"
    name, n = base, 2
    while db.scalar(select(User).where(func.lower(User.username) == name.lower())):
        name, n = f"{base[:58]}{n}", n + 1
    return name


def _apple_name(user_json: str) -> str | None:
    """Apple sends the person's name once, on their first sign-in, as JSON in the form."""
    import json as _json
    try:
        n = (_json.loads(user_json or "{}") or {}).get("name") or {}
        full = " ".join(x for x in (n.get("firstName"), n.get("lastName")) if x).strip()
        return full[:120] or None
    except (ValueError, AttributeError):
        return None


def _sso_complete(request: Request, db: Session, state: str, code: str, error: str, error_description: str,
                  apple_user: str = "") -> RedirectResponse:
    if error:
        return _sso_fail(error_description or error)
    pid = sso.pending_provider(state)
    cfg = sso.get_provider(db, pid) if pid else sso.get_provider(db, None)
    if cfg is None:
        return _sso_fail("Single sign-on is not turned on")
    ip = client_ip(request)
    try:
        claims = sso.finish(cfg, state, request.cookies.get(sso.STATE_COOKIE), code)
    except (sso.SSOError, httpx.HTTPError) as exc:
        audit(db, None, "auth.sso_failed", "user", None, {"reason": str(exc), "provider": cfg["id"]}, ip)
        db.commit()
        return _sso_fail(str(exc))
    subject = f"{claims['iss'].rstrip('/')}|{claims['sub']}"
    email = sso.claim_email(claims)
    if cfg["allowed_domains"] and (not email or email.rsplit("@", 1)[1] not in cfg["allowed_domains"]):
        return _sso_fail("Your account's email domain isn't allowed to sign in here")
    ident = db.scalar(select(UserIdentity).where(UserIdentity.subject == subject))
    user = db.get(User, ident.user_id) if ident else db.scalar(select(User).where(User.sso_subject == subject))
    if user is None and email:
        user = db.scalar(select(User).where(func.lower(User.email) == email))
        if user is not None:
            audit(db, None, "auth.sso_linked", "user", user.id, {"username": user.username, "provider": cfg["id"]}, ip)
    if user is None:
        if not cfg["auto_create"] or not email:
            return _sso_fail("There's no SIGNMASTER account for you yet. Ask an administrator to add one.")
        name = claims.get("name") or _apple_name(apple_user) or email
        user = User(username=_sso_username(db, email), display_name=name, email=email,
                    password_hash=hash_password(new_token("sso_", 32)), role=cfg["default_role"], sso_subject=subject)
        db.add(user)
        db.flush()
        audit(db, None, "user.create", "user", user.id, {"username": user.username, "via": "sso", "provider": cfg["id"]}, ip)
    if not user.is_active:
        return _sso_fail("Your account is deactivated")
    now = datetime.now(timezone.utc)
    if ident is None:
        ident = UserIdentity(user_id=user.id, subject=subject, provider=cfg["id"], email=email)
        db.add(ident)
    ident.last_used_at = now
    user.sso_subject = subject
    r = RedirectResponse("/", status_code=303)
    r.delete_cookie(sso.STATE_COOKIE, path="/api/v1/auth/sso")
    _complete_login(db, user, request, r, f"sso:{cfg['id']}" if cfg["id"] != sso.LEGACY_ID else "sso")
    return r


@router.get("/sso/callback")
def sso_callback(request: Request, state: str = "", code: str = "", error: str = "",
                 error_description: str = "", db: Session = Depends(get_db)):
    return _sso_complete(request, db, state, code, error, error_description)


@router.post("/sso/callback")
async def sso_callback_post(request: Request, db: Session = Depends(get_db)):
    """Sign in with Apple replies with a form post (response_mode=form_post)."""
    form = await request.form()
    g = lambda k: str(form.get(k) or "")[:4000]  # noqa: E731
    return _sso_complete(request, db, g("state"), g("code"), g("error"), g("error_description"), g("user"))


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(SESSION_COOKIE)
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:]
    if token:
        db.execute(delete(UserSession).where(UserSession.token_hash == token_hash(token)))
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    return {"user": ser_user(actor.user) if actor.user else {"username": actor.name, "role": actor.role},
            "kind": actor.kind, "permissions": sorted(actor.permissions),
            "mfa_enrol_required": mfa_enrolment_required(db, actor.user)}


@router.post("/password")
def change_password(body: PasswordChangeIn, request: Request, actor: Actor = Depends(current_actor),
                    db: Session = Depends(get_db)):
    if actor.user is None:
        raise HTTPException(400, "Only user accounts have passwords")
    user = db.get(User, actor.user.id)
    if not verify_password(user.password_hash, body.current_password):
        raise HTTPException(400, "Current password is incorrect")
    if err := validate_password_strength(body.new_password):
        raise HTTPException(422, err)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.temp_password_expires_at = None
    # revoke other sessions
    current = request.cookies.get(SESSION_COOKIE) or request.headers.get("authorization", "")[7:]
    db.execute(delete(UserSession).where(UserSession.user_id == user.id,
                                         UserSession.token_hash != token_hash(current or "")))
    audit(db, actor, "auth.password_changed", "user", user.id)
    db.commit()
    return {"ok": True}


@router.post("/reset")
def reset_password(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    """Complete a password reset using a one-time token generated by an administrator."""
    if not limiter.hit(f"reset:{client_ip(request)}", 10, 300):
        raise HTTPException(429, "Too many attempts")
    rec = db.scalar(select(PasswordReset).where(PasswordReset.token_hash == token_hash(body.token)))
    if not rec or rec.used or rec.expires_at < datetime.now(timezone.utc):
        raise HTTPException(400, "Reset token is invalid or expired")
    if err := validate_password_strength(body.new_password):
        raise HTTPException(422, err)
    user = db.get(User, rec.user_id)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.temp_password_expires_at = None
    user.locked_until = None
    rec.used = True
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    audit(db, None, "auth.password_reset", "user", user.id, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/sessions")
def my_sessions(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    if actor.user is None:
        return []
    rows = db.scalars(select(UserSession).where(UserSession.user_id == actor.user.id,
                                                UserSession.expires_at > datetime.now(timezone.utc)))
    return [{"id": s.id, "created_at": s.created_at.isoformat(), "last_seen_at": s.last_seen_at.isoformat(),
             "ip": s.ip, "user_agent": s.user_agent} for s in rows]


@router.get("/whats-new")
def whats_new(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    """For the pop-up after signing in: changes since this person last looked, and (for admins) a
    waiting or just-finished server update."""
    from .. import __version__, updates, whatsnew
    out: dict[str, Any] = {"current": __version__, "sections": [], "update": None}
    if actor.user is not None:
        out["sections"] = whatsnew.unseen(actor.user.seen_version, __version__)
    if actor.can("system.manage"):
        st = updates.load_state()
        inst = st.get("install") or {}
        if st.get("available") or inst.get("status") == "failed":
            kind = updates.install_kind()
            p = updates.prefs(db)
            out["update"] = {
                "available": bool(st.get("available")), "latest": st.get("latest"),
                "notes": whatsnew.release_notes(st.get("latest")) or st.get("notes") or "",
                "html_url": st.get("html_url"), "published_at": st.get("published_at"),
                "auto": p.get("server") == "auto" and updates.can_self_install(kind),
                "window": [p.get("window_start", 2), p.get("window_end", 5)],
                "can_self_install": updates.can_self_install(kind), "manual_command": updates.manual_instructions(kind),
                "failed": inst.get("error") if inst.get("status") == "failed" else None,
            }
    return out


@router.post("/whats-new/seen")
def whats_new_seen(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    from .. import __version__
    if actor.user is not None:
        user = db.get(User, actor.user.id)
        user.seen_version = __version__
        db.commit()
    return {"ok": True}
