"""User and API key management (administrators)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..features import FLAGS, all_flags
from ..models import ApiKey, PasswordReset, Site, User, UserSession, UserSiteAccess
from ..notify import load_smtp
from ..security import (ADMIN_ROLES, ROLE_PERMISSIONS, ROLES, USER_SWITCHES, hash_password, new_token, token_hash,
                        validate_password_strength)
from .common import get_or_404, ser_user

router = APIRouter(tags=["users"])


USERNAME = r"^[A-Za-z0-9_.@+-]+$"
INVITE_DAYS = 7


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=USERNAME)
    password: str = Field(min_length=10, max_length=256)
    display_name: str = ""
    email: str | None = None
    role: str = "viewer"
    all_sites: bool = True
    site_ids: list[int] = []
    must_change_password: bool = True
    turned_off: list[str] = []


class UserPatch(BaseModel):
    display_name: str | None = None
    email: str | None = None
    role: str | None = None
    is_active: bool | None = None
    all_sites: bool | None = None
    site_ids: list[int] | None = None
    password: str | None = Field(default=None, min_length=10, max_length=256)
    unlock: bool | None = None
    turned_off: list[str] | None = None


class InviteIn(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    display_name: str = Field(default="", max_length=200)
    role: str = "editor"
    all_sites: bool = False
    site_ids: list[int] = []
    turned_off: list[str] = []
    send_email: bool = True


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise HTTPException(422, f"role must be one of {ROLES}")


def _active_super_admins(db: Session) -> int:
    return db.scalar(select(func.count(User.id)).where(User.role == "super_admin", User.is_active.is_(True))) or 0


def _is_super(actor: Actor) -> bool:
    return actor.role == "super_admin"


def _manages(actor: Actor, u: User) -> bool:
    """Super admins manage everyone, admins included. Admins and site admins manage the people
    below admin whose sites all lie within their own."""
    if _is_super(actor):
        return True
    if u.role in ADMIN_ROLES:
        return False
    if actor.all_sites:
        return True
    if u.all_sites:
        return False
    ids = {a.site_id for a in u.site_access}
    return bool(ids) and ids <= actor.site_ids


def _managed_or_404(db: Session, actor: Actor, user_id: int) -> User:
    u = get_or_404(db, User, user_id, "User")
    if not _manages(actor, u) and not (actor.user and actor.user.id == u.id):
        raise HTTPException(404, "User not found")
    return u


def _check_access(db: Session, actor: Actor, role: str, all_sites: bool, site_ids: list[int],
                  turned_off: list[str]) -> list[str]:
    """What the actor may give someone. Returns the switches to store. Raises 403/422."""
    _check_role(role)
    for key in turned_off:
        if key not in USER_SWITCHES and key not in FLAGS:
            raise HTTPException(422, f"Unknown feature: {key}")
    for sid in site_ids:
        get_or_404(db, Site, sid, "Site")
    if role == "super_admin":
        all_sites = True  # super admins always have every site
    if not all_sites and not site_ids:
        raise HTTPException(422, "Choose at least one site, or give access to all sites")
    if _is_super(actor):
        return sorted(set(turned_off))
    if role in ADMIN_ROLES:
        raise HTTPException(403, "Only a super admin can add or change administrators")
    if all_sites and not actor.all_sites:
        raise HTTPException(403, "You can only give access to your own sites")
    if not actor.all_sites and not set(site_ids) <= actor.site_ids:
        raise HTTPException(403, "You can only give access to your own sites")
    # Nobody can give someone more than they have themselves.
    return sorted(set(turned_off) | set(actor.user.turned_off or [] if actor.user else []))


@router.get("/users")
def list_users(actor: Actor = Depends(require("users.manage")), db: Session = Depends(get_db)):
    return [ser_user(u) for u in db.scalars(select(User).order_by(User.username)) if _manages(actor, u)]


@router.get("/users/options")
def user_options(actor: Actor = Depends(require("users.manage")), db: Session = Depends(get_db)):
    """What this person can choose from when adding someone: roles, sites and switchable features."""
    sites = [{"id": x.id, "name": x.name} for x in db.scalars(select(Site).order_by(Site.name)) if actor.all_sites or x.id in actor.site_ids or _is_super(actor)]
    roles = [r for r in ROLES if _is_super(actor) or r not in ADMIN_ROLES]
    on = all_flags(db)
    return {
        "roles": roles,
        "sites": sites,
        "can_all_sites": _is_super(actor) or actor.all_sites,
        "switches": [{"key": k, "label": label, "permissions": sorted(perms)} for k, (label, perms) in USER_SWITCHES.items()],
        "features": [{"key": n, "label": t} for n, (t, _d, _g) in FLAGS.items() if on[n]],
        "role_permissions": {r: sorted(ROLE_PERMISSIONS[r]) for r in roles},
        "email_ready": bool(load_smtp(db).get("host") and load_smtp(db).get("from_addr")),
        "invite_days": INVITE_DAYS,
    }


@router.post("/users", status_code=201)
def create_user(body: UserIn, actor: Actor = Depends(require("users.manage")), db: Session = Depends(get_db)):
    off = _check_access(db, actor, body.role, body.all_sites, body.site_ids, body.turned_off)
    if err := validate_password_strength(body.password):
        raise HTTPException(422, err)
    if db.scalar(select(User).where(func.lower(User.username) == body.username.lower())):
        raise HTTPException(409, "Username already exists")
    u = User(username=body.username, display_name=body.display_name or body.username, email=body.email,
             role=body.role, all_sites=body.all_sites or body.role == "super_admin", password_hash=hash_password(body.password),
             must_change_password=body.must_change_password, turned_off=off)
    u.site_access = [UserSiteAccess(site_id=s) for s in body.site_ids]
    db.add(u)
    db.flush()
    audit(db, actor, "user.create", "user", u.id, {"username": u.username, "role": u.role})
    db.commit()
    return ser_user(u)


def temporary_password() -> str:
    """Twelve easy-to-type characters with upper and lower case letters and digits, nothing
    that looks alike (no 0/O, 1/l/I)."""
    import secrets
    upper, lower, digits = "ABCDEFGHJKMNPQRSTUVWXYZ", "abcdefghijkmnpqrstuvwxyz", "23456789"
    pool = upper + lower + digits
    while True:
        pw = "".join(secrets.choice(pool) for _ in range(12))
        if any(c in upper for c in pw) and any(c in lower for c in pw) and any(c in digits for c in pw):
            return pw


def _base_url(db: Session, request: Request) -> str:
    from ..sso import load_all
    from ..store import get_setting
    return ((get_setting(db, "public_url") or "").strip() or (load_all(db).get("public_url") or "").strip()
            or str(request.base_url)).rstrip("/")


def _send_invite(db: Session, actor: Actor, u: User, password: str, base: str) -> str | None:
    """Email the sign-in details. Returns None when sent, or why it wasn't."""
    from ..notify import Message, NotifyError, send_email
    sites = "all sites" if u.all_sites else ", ".join(
        x.name for x in db.scalars(select(Site).where(Site.id.in_([a.site_id for a in u.site_access]))))
    who = (actor.user.display_name or actor.user.username) if actor.user else "An administrator"
    role = {"super_admin": "super administrator", "admin": "administrator", "site_admin": "site administrator"}.get(u.role, u.role)
    lines = [f"{who} has added you to SIGNMASTER as {role} for {sites}.",
             f"Username: {u.username}",
             f"Temporary password: {password}",
             f"You'll choose your own password when you first sign in. This one stops working after {INVITE_DAYS} days."]
    lines.insert(1, f"Sign in at {base}/")
    try:
        send_email(db, {"to": [u.email]}, Message(title="You've been added to SIGNMASTER", lines=lines,
                                                  link=f"{base}/"))
    except NotifyError as exc:
        return str(exc)
    except Exception as exc:  # SMTP refused, timed out, ...
        return f"The email server said: {exc}"[:300]
    return None


def _issue_invite(db: Session, actor: Actor, u: User, send: bool, base: str) -> dict:
    password = temporary_password()
    u.password_hash = hash_password(password)
    u.must_change_password = True
    u.temp_password_expires_at = datetime.now(timezone.utc) + timedelta(days=INVITE_DAYS)
    u.locked_until, u.failed_logins = None, 0
    db.execute(delete(UserSession).where(UserSession.user_id == u.id))
    db.flush()
    error = _send_invite(db, actor, u, password, base) if send else "Not emailed, as asked"
    out = {"user": ser_user(u), "emailed": error is None}
    if error is not None:
        # Only when the email didn't go: shown once so the person adding them can pass it on.
        out.update({"password": password, "email_error": error})
    return out


@router.post("/users/invite", status_code=201)
def invite_user(body: InviteIn, request: Request, actor: Actor = Depends(require("users.manage")),
                db: Session = Depends(get_db)):
    """Add someone by email. Their username is their email address; they get a random temporary
    password by email and must choose their own when they first sign in."""
    email = body.email.strip().lower()
    off = _check_access(db, actor, body.role, body.all_sites, body.site_ids, body.turned_off)
    if db.scalar(select(User).where(or_(func.lower(User.username) == email, func.lower(User.email) == email))):
        raise HTTPException(409, "Someone with that email address already has an account")
    u = User(username=email, display_name=body.display_name.strip() or email.split("@")[0], email=email,
             role=body.role, all_sites=body.all_sites or body.role == "super_admin", password_hash="!", turned_off=off)
    u.site_access = [UserSiteAccess(site_id=s) for s in body.site_ids]
    db.add(u)
    db.flush()
    out = _issue_invite(db, actor, u, body.send_email, _base_url(db, request))
    audit(db, actor, "user.invite", "user", u.id, {"email": email, "role": u.role, "emailed": out["emailed"]})
    db.commit()
    return out


@router.post("/users/{user_id}/invite")
def resend_invite(user_id: int, request: Request, actor: Actor = Depends(require("users.manage")),
                  db: Session = Depends(get_db)):
    """Send a fresh temporary password. The old one stops working at once."""
    u = _managed_or_404(db, actor, user_id)
    if not u.email:
        raise HTTPException(422, "Add an email address for this person first")
    if u.sso_subject:
        raise HTTPException(409, "This person signs in with single sign-on, so they don't have a password here")
    out = _issue_invite(db, actor, u, True, _base_url(db, request))
    audit(db, actor, "user.invite_resent", "user", u.id, {"emailed": out["emailed"]})
    db.commit()
    return out


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, actor: Actor = Depends(require("users.manage")),
                db: Session = Depends(get_db)):
    u = _managed_or_404(db, actor, user_id)
    if actor.user and actor.user.id == u.id and not _is_super(actor) and \
            (body.role or body.all_sites is not None or body.site_ids is not None or body.turned_off is not None):
        raise HTTPException(403, "Ask a super admin to change your own access")
    demoting = (body.role and body.role != "super_admin") or body.is_active is False
    if u.role == "super_admin" and u.is_active and demoting and _active_super_admins(db) <= 1:
        raise HTTPException(409, "Cannot remove the last active super admin")
    changes = body.model_dump(exclude_unset=True, exclude={"password"})
    if any(v is not None for v in (body.role, body.all_sites, body.site_ids, body.turned_off)):
        off = _check_access(db, actor, body.role or u.role,
                            u.all_sites if body.all_sites is None else body.all_sites,
                            [a.site_id for a in u.site_access] if body.site_ids is None else body.site_ids,
                            list(u.turned_off or []) if body.turned_off is None else body.turned_off)
        u.turned_off = off
    if body.role:
        u.role = body.role
    for f in ("display_name", "email", "is_active", "all_sites"):
        v = getattr(body, f)
        if v is not None:
            setattr(u, f, v)
    if body.site_ids is not None:
        u.site_access = [UserSiteAccess(site_id=s) for s in body.site_ids]
    if u.role == "super_admin":
        u.all_sites = True  # super admins always have every site
    if body.password:
        if err := validate_password_strength(body.password):
            raise HTTPException(422, err)
        u.password_hash = hash_password(body.password)
        u.must_change_password = True
        u.temp_password_expires_at = None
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
    u = _managed_or_404(db, actor, user_id)
    if actor.user and actor.user.id == u.id:
        raise HTTPException(409, "You cannot delete your own account")
    if u.role == "super_admin" and u.is_active and _active_super_admins(db) <= 1:
        raise HTTPException(409, "Cannot delete the last super admin")
    audit(db, actor, "user.delete", "user", u.id, {"username": u.username})
    db.delete(u)
    db.commit()
    return {"ok": True}


@router.post("/users/{user_id}/reset-token")
def create_reset_token(user_id: int, actor: Actor = Depends(require("users.manage")), db: Session = Depends(get_db)):
    """Generate a one-time password-reset token (valid 24h). Works offline - deliver it to the user directly."""
    u = _managed_or_404(db, actor, user_id)
    tok = new_token("rst_", 24)
    db.add(PasswordReset(user_id=u.id, token_hash=token_hash(tok),
                         expires_at=datetime.now(timezone.utc) + timedelta(hours=24)))
    audit(db, actor, "user.reset_token", "user", u.id)
    db.commit()
    return {"token": tok, "expires_in_hours": 24}


@router.post("/users/{user_id}/mfa/reset")
def reset_mfa(user_id: int, actor: Actor = Depends(require("users.manage")), db: Session = Depends(get_db)):
    """Turn off two-factor sign-in for someone who lost their phone and their recovery codes."""
    u = _managed_or_404(db, actor, user_id)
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
    if body.role in ("site_admin", "super_admin"):
        raise HTTPException(422, "API keys can be admin, editor or viewer")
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
