"""User and API key management (administrators)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..models import ApiKey, PasswordReset, User, UserSession, UserSiteAccess
from ..security import ROLES, hash_password, new_token, token_hash, validate_password_strength
from .common import get_or_404, ser_user

router = APIRouter(tags=["users"])


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.@-]+$")
    password: str = Field(min_length=10, max_length=256)
    display_name: str = ""
    email: str | None = None
    role: str = "viewer"
    all_sites: bool = True
    site_ids: list[int] = []
    must_change_password: bool = True


class UserPatch(BaseModel):
    display_name: str | None = None
    email: str | None = None
    role: str | None = None
    is_active: bool | None = None
    all_sites: bool | None = None
    site_ids: list[int] | None = None
    password: str | None = Field(default=None, min_length=10, max_length=256)
    unlock: bool | None = None


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise HTTPException(422, f"role must be one of {ROLES}")


def _active_admins(db: Session) -> int:
    return db.scalar(select(func.count(User.id)).where(User.role == "admin", User.is_active.is_(True))) or 0


@router.get("/users")
def list_users(actor: Actor = Depends(require("users.manage")), db: Session = Depends(get_db)):
    return [ser_user(u) for u in db.scalars(select(User).order_by(User.username))]


@router.post("/users", status_code=201)
def create_user(body: UserIn, actor: Actor = Depends(require("users.manage")), db: Session = Depends(get_db)):
    _check_role(body.role)
    if err := validate_password_strength(body.password):
        raise HTTPException(422, err)
    if db.scalar(select(User).where(func.lower(User.username) == body.username.lower())):
        raise HTTPException(409, "Username already exists")
    u = User(username=body.username, display_name=body.display_name or body.username, email=body.email,
             role=body.role, all_sites=body.all_sites, password_hash=hash_password(body.password),
             must_change_password=body.must_change_password)
    u.site_access = [UserSiteAccess(site_id=s) for s in body.site_ids]
    db.add(u)
    db.flush()
    audit(db, actor, "user.create", "user", u.id, {"username": u.username, "role": u.role})
    db.commit()
    return ser_user(u)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, actor: Actor = Depends(require("users.manage")),
                db: Session = Depends(get_db)):
    u = get_or_404(db, User, user_id, "User")
    demoting = (body.role and body.role != "admin") or body.is_active is False
    if u.role == "admin" and demoting and _active_admins(db) <= 1:
        raise HTTPException(409, "Cannot remove the last active administrator")
    changes = body.model_dump(exclude_unset=True, exclude={"password"})
    if body.role:
        _check_role(body.role)
        u.role = body.role
    for f in ("display_name", "email", "is_active", "all_sites"):
        v = getattr(body, f)
        if v is not None:
            setattr(u, f, v)
    if body.site_ids is not None:
        u.site_access = [UserSiteAccess(site_id=s) for s in body.site_ids]
    if body.password:
        if err := validate_password_strength(body.password):
            raise HTTPException(422, err)
        u.password_hash = hash_password(body.password)
        u.must_change_password = True
        db.execute(delete(UserSession).where(UserSession.user_id == u.id))
    if body.unlock:
        u.locked_until, u.failed_logins = None, 0
    if body.is_active is False:
        db.execute(delete(UserSession).where(UserSession.user_id == u.id))
    audit(db, actor, "user.update", "user", u.id, {k: v for k, v in changes.items()})
    db.commit()
    return ser_user(u)


@router.delete("/users/{user_id}")
def delete_user(user_id: int, actor: Actor = Depends(require("users.manage")), db: Session = Depends(get_db)):
    u = get_or_404(db, User, user_id, "User")
    if actor.user and actor.user.id == u.id:
        raise HTTPException(409, "You cannot delete your own account")
    if u.role == "admin" and _active_admins(db) <= 1:
        raise HTTPException(409, "Cannot delete the last administrator")
    audit(db, actor, "user.delete", "user", u.id, {"username": u.username})
    db.delete(u)
    db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/reset-token")
def create_reset_token(user_id: int, actor: Actor = Depends(require("users.manage")), db: Session = Depends(get_db)):
    """Generate a one-time password-reset token (valid 24h). Works offline - deliver it to the user directly."""
    u = get_or_404(db, User, user_id, "User")
    tok = new_token("rst_", 24)
    db.add(PasswordReset(user_id=u.id, token_hash=token_hash(tok),
                         expires_at=datetime.now(timezone.utc) + timedelta(hours=24)))
    audit(db, actor, "user.reset_token", "user", u.id)
    db.commit()
    return {"token": tok, "expires_in_hours": 24}


@router.post("/users/{user_id}/mfa/reset")
def reset_mfa(user_id: int, actor: Actor = Depends(require("users.manage")), db: Session = Depends(get_db)):
    """Turn off two-factor sign-in for someone who lost their phone and their recovery codes."""
    u = get_or_404(db, User, user_id, "User")
    u.mfa_secret = u.mfa_pending = None
    u.mfa_recovery = None
    u.mfa_last_step = None
    db.execute(delete(UserSession).where(UserSession.user_id == u.id))
    audit(db, actor, "user.mfa_reset", "user", u.id, {"username": u.username})
    db.commit()
    return ser_user(u)


# ---------------------------------------------------------------- API keys
class ApiKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    role: str = "editor"


@router.get("/api-keys")
def list_keys(actor: Actor = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    return [{"id": k.id, "name": k.name, "prefix": k.prefix, "role": k.role, "revoked": k.revoked,
             "created_at": k.created_at.isoformat(), "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None}
            for k in db.scalars(select(ApiKey).order_by(ApiKey.id))]


@router.post("/api-keys", status_code=201)
def create_key(body: ApiKeyIn, actor: Actor = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    _check_role(body.role)
    key = new_token("smk_", 32)
    rec = ApiKey(name=body.name, prefix=key[:10], key_hash=token_hash(key), role=body.role,
                 created_by=actor.user.id if actor.user else None)
    db.add(rec)
    db.flush()
    audit(db, actor, "apikey.create", "apikey", rec.id, {"name": body.name, "role": body.role})
    db.commit()
    return {"id": rec.id, "key": key, "prefix": rec.prefix, "note": "Store this key now; it cannot be shown again."}


@router.delete("/api-keys/{key_id}")
def revoke_key(key_id: int, actor: Actor = Depends(require("integrations.manage")), db: Session = Depends(get_db)):
    k = get_or_404(db, ApiKey, key_id, "API key")
    k.revoked = True
    audit(db, actor, "apikey.revoke", "apikey", k.id)
    db.commit()
    return {"ok": True}
