"""Authentication: first-run setup, login/logout, sessions, password management."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import SESSION_COOKIE, Actor, client_ip, current_actor
from ..models import Organization, PasswordReset, Site, User, UserSession
from ..ratelimit import limiter
from ..security import (
    ROLE_PERMISSIONS, hash_password, needs_rehash, new_token, token_hash, validate_password_strength,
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
                password_hash=hash_password(body.password), role="admin")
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
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="strict",
                        secure=s.secure_cookies or request.url.scheme == "https",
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
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    token = _start_session(db, user, request, response)
    audit(db, Actor("user", user.id, user.username, user.role, ip), "auth.login", "user", user.id)
    db.commit()
    return {"user": ser_user(user), "token": token, "permissions": sorted(ROLE_PERMISSIONS[user.role])}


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
def me(actor: Actor = Depends(current_actor)):
    return {"user": ser_user(actor.user) if actor.user else {"username": actor.name, "role": actor.role},
            "kind": actor.kind, "permissions": sorted(ROLE_PERMISSIONS.get(actor.role, set()))}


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
