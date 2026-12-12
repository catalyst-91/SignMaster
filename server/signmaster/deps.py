"""FastAPI dependencies: authentication of users, API keys and devices."""
from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import ApiKey, Player, User, UserSession
from .security import ROLE_PERMISSIONS, denied_permissions, token_hash

SESSION_COOKIE = "sm_session"


@dataclass
class Actor:
    kind: str  # user|apikey
    id: Any
    name: str
    role: str
    ip: str | None = None
    all_sites: bool = True
    site_ids: set[int] = field(default_factory=set)
    user: User | None = None
    denied: set[str] = field(default_factory=set)  # permissions turned off for this person
    hidden_features: set[str] = field(default_factory=set)  # optional features turned off for this person

    def can(self, permission: str) -> bool:
        return permission in ROLE_PERMISSIONS.get(self.role, set()) and permission not in self.denied

    @property
    def permissions(self) -> set[str]:
        return ROLE_PERMISSIONS.get(self.role, set()) - self.denied

    def can_site(self, site_id: int | None) -> bool:
        if self.role == "super_admin" or self.all_sites or site_id is None:
            return True
        return site_id in self.site_ids


def _networks(spec: str) -> list[ipaddress._BaseNetwork]:
    nets = []
    for part in spec.split(","):
        part = part.strip()
        if part:
            try:
                nets.append(ipaddress.ip_network(part, strict=False))
            except ValueError:
                pass
    return nets


def _trusted(ip: str, nets: list[ipaddress._BaseNetwork]) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in n for n in nets)


def client_ip(request: Request) -> str:
    """The client's address. X-Forwarded-For is only believed when the connection comes from a
    trusted proxy; the rightmost address in it that isn't itself a trusted proxy is the client."""
    peer = request.client.host if request.client else "unknown"
    nets = _networks(get_settings().trusted_proxies)
    if not nets or not _trusted(peer, nets):
        return peer
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    for hop in reversed(hops):
        try:
            ipaddress.ip_address(hop)
        except ValueError:
            return peer
        if not _trusted(hop, nets):
            return hop
    return hops[0] if hops else peer


def _bearer(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


def optional_actor(request: Request, db: Session = Depends(get_db)) -> Actor | None:
    token = _bearer(request) or request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    ip = client_ip(request)
    if token.startswith("smk_"):
        key = db.scalar(select(ApiKey).where(ApiKey.key_hash == token_hash(token), ApiKey.revoked.is_(False)))
        if not key:
            return None
        key.last_used_at = datetime.now(timezone.utc)
        db.commit()
        return Actor("apikey", key.id, f"apikey:{key.name}", key.role, ip)
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
    now = datetime.now(timezone.utc)
    if not sess or sess.expires_at < now:
        return None
    user = sess.user
    if not user or not user.is_active:
        return None
    if (now - sess.last_seen_at) > timedelta(minutes=1):
        sess.last_seen_at = now
        db.commit()
    off = list(user.turned_off or [])
    return Actor("user", user.id, user.username, user.role, ip, user.all_sites,
                 {a.site_id for a in user.site_access}, user, denied_permissions(off), set(off))


def mfa_enrolment_required(db: Session, user: User | None) -> bool:
    """True when the security policy says this user must use two-factor sign-in but they haven't
    set it up yet. Single sign-on users are exempt (their identity provider does the second factor),
    and so are people with a passkey (the device checks a fingerprint, face or PIN)."""
    if user is None or user.mfa_secret or user.sso_subject:
        return False
    from sqlalchemy import select as _select
    from .models import Passkey
    if db.scalar(_select(Passkey.id).where(Passkey.user_id == user.id).limit(1)):
        return False
    from .store import get_setting
    policy = (get_setting(db, "security") or {}).get("require_mfa", "none")
    return policy == "all" or (policy == "admins" and user.role in ("super_admin", "admin"))


def current_actor(request: Request, actor: Actor | None = Depends(optional_actor),
                  db: Session = Depends(get_db)) -> Actor:
    if actor is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required")
    if actor.kind == "user" and "/auth/" not in request.url.path and mfa_enrolment_required(db, actor.user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Set up two-factor sign-in to continue")
    if actor.kind == "user" and actor.user and actor.user.must_change_password and "/auth/" not in request.url.path:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Choose a new password to continue")
    return actor


def require(permission: str):
    def dep(actor: Actor = Depends(current_actor)) -> Actor:
        if not actor.can(permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Missing permission: {permission}")
        return actor

    return dep


def current_device(request: Request, db: Session = Depends(get_db)) -> Player:
    """Authenticate a paired player using its device credential (``Authorization: Device <token>``
    or ``Bearer smd_...``)."""
    auth = request.headers.get("authorization", "")
    token = None
    if auth.lower().startswith("device "):
        token = auth[7:].strip()
    elif auth.lower().startswith("bearer smd_"):
        token = auth[7:].strip()
    if not token:
        token = request.query_params.get("device_token")  # used only for WebSocket handshakes
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Device credential required")
    player = db.scalar(select(Player).where(Player.credential_hash == token_hash(token)))
    if not player or player.revoked_at is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Device credential invalid or revoked")
    return player
