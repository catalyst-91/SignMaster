"""Passkeys (WebAuthn): sign in with Face ID, Touch ID, Windows Hello, a phone or a security key.

A passkey is checked by the device itself (fingerprint, face or PIN), so signing in with one counts
as two-factor: the authenticator-app step is skipped. Only the public key is stored here."""
from __future__ import annotations

import json
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any

import webauthn
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor, ResidentKeyRequirement, UserVerificationRequirement,
)

from ..audit import audit
from ..db import get_db
from ..deps import Actor, client_ip, current_actor
from ..models import Passkey, User
from ..ratelimit import limiter
from ..store import get_setting

router = APIRouter(prefix="/auth/passkeys", tags=["auth"])
TTL = 300
MAX_PER_USER = 20


class _Challenges:
    """Challenges waiting for an answer from the browser, kept in memory for five minutes."""

    def __init__(self) -> None:
        self.items: dict[str, tuple[float, dict[str, Any]]] = {}
        self.lock = threading.Lock()

    def put(self, data: dict[str, Any]) -> str:
        key = secrets.token_urlsafe(24)
        now = time.monotonic()
        with self.lock:
            for k in [k for k, (t, _) in self.items.items() if t < now]:
                self.items.pop(k, None)
            self.items[key] = (now + TTL, data)
        return key

    def take(self, key: str) -> dict[str, Any] | None:
        with self.lock:
            hit = self.items.pop(key or "", None)
        return hit[1] if hit and hit[0] >= time.monotonic() else None


challenges = _Challenges()


def _rp(request: Request) -> tuple[str, list[str]]:
    """The relying party ID is the host name the browser is on; the origin may be http or https
    (behind a proxy that ends TLS the server sees http)."""
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    host = host.split(",")[0].strip()
    rp_id = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
    return rp_id, [f"https://{host}", f"http://{host}"]


def _user(actor: Actor, db: Session) -> User:
    if actor.user is None:
        raise HTTPException(400, "Only user accounts can have passkeys")
    return db.get(User, actor.user.id)


def _ser(p: Passkey) -> dict[str, Any]:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {"id": p.id, "name": p.name, "created_at": iso(p.created_at), "last_used_at": iso(p.last_used_at),
            "transports": p.transports or []}


@router.get("")
def list_passkeys(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    user = _user(actor, db)
    rows = db.scalars(select(Passkey).where(Passkey.user_id == user.id).order_by(Passkey.id)).all()
    return [_ser(p) for p in rows]


@router.post("/register/start")
def register_start(request: Request, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    user = _user(actor, db)
    existing = db.scalars(select(Passkey).where(Passkey.user_id == user.id)).all()
    if len(existing) >= MAX_PER_USER:
        raise HTTPException(409, f"You already have {MAX_PER_USER} passkeys. Remove one first.")
    rp_id, origins = _rp(request)
    opts = webauthn.generate_registration_options(
        rp_id=rp_id, rp_name=get_setting(db, "server_name") or "SIGNMASTER", user_name=user.username,
        user_id=f"sm-user-{user.id}".encode(), user_display_name=user.display_name or user.username,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=webauthn.base64url_to_bytes(p.credential_id)) for p in existing])
    ticket = challenges.put({"kind": "register", "user_id": user.id, "challenge": opts.challenge, "rp_id": rp_id, "origins": origins})
    return {"ticket": ticket, "options": json.loads(webauthn.options_to_json(opts))}


class RegisterFinishIn(BaseModel):
    ticket: str = Field(max_length=100)
    credential: dict[str, Any]
    name: str = Field("", max_length=80)


@router.post("/register/finish")
def register_finish(body: RegisterFinishIn, request: Request, actor: Actor = Depends(current_actor),
                    db: Session = Depends(get_db)):
    user = _user(actor, db)
    ch = challenges.take(body.ticket)
    if not ch or ch["kind"] != "register" or ch["user_id"] != user.id:
        raise HTTPException(400, "This took too long. Try adding the passkey again.")
    try:
        v = webauthn.verify_registration_response(credential=body.credential, expected_challenge=ch["challenge"],
                                                  expected_rp_id=ch["rp_id"], expected_origin=ch["origins"],
                                                  require_user_verification=True)
    except Exception as exc:
        raise HTTPException(400, f"The passkey couldn't be checked: {exc}")
    cid = bytes_to_base64url(v.credential_id)
    if db.scalar(select(Passkey).where(Passkey.credential_id == cid)):
        raise HTTPException(409, "This passkey is already added")
    transports = (body.credential.get("response") or {}).get("transports") or []
    p = Passkey(user_id=user.id, credential_id=cid, public_key=v.credential_public_key, sign_count=v.sign_count,
                transports=[str(t)[:20] for t in transports][:6], name=body.name.strip() or "Passkey", rp_id=ch["rp_id"])
    db.add(p)
    db.flush()
    audit(db, actor, "auth.passkey_add", "user", user.id, {"passkey": p.name})
    db.commit()
    return _ser(p)


class RenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


def _mine(db: Session, user: User, pid: int) -> Passkey:
    p = db.get(Passkey, pid)
    if p is None or p.user_id != user.id:
        raise HTTPException(404, "No such passkey")
    return p


@router.patch("/{pid}")
def rename(pid: int, body: RenameIn, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    p = _mine(db, _user(actor, db), pid)
    p.name = body.name.strip()
    db.commit()
    return _ser(p)


@router.delete("/{pid}")
def remove(pid: int, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    user = _user(actor, db)
    p = _mine(db, user, pid)
    audit(db, actor, "auth.passkey_remove", "user", user.id, {"passkey": p.name})
    db.delete(p)
    db.commit()
    return {"ok": True}


@router.post("/login/start")
def login_start(request: Request):
    if not limiter.hit(f"passkey:{client_ip(request)}", 30, 300):
        raise HTTPException(429, "Too many attempts. Try again later.")
    rp_id, origins = _rp(request)
    # No list of credentials: the browser offers whichever passkeys it has for this site.
    opts = webauthn.generate_authentication_options(rp_id=rp_id, user_verification=UserVerificationRequirement.REQUIRED)
    ticket = challenges.put({"kind": "login", "challenge": opts.challenge, "rp_id": rp_id, "origins": origins})
    return {"ticket": ticket, "options": json.loads(webauthn.options_to_json(opts))}


class LoginFinishIn(BaseModel):
    ticket: str = Field(max_length=100)
    credential: dict[str, Any]


@router.post("/login/finish")
def login_finish(body: LoginFinishIn, request: Request, response: Response, db: Session = Depends(get_db)):
    from .auth import _complete_login
    ip = client_ip(request)
    if not limiter.hit(f"passkey:{ip}", 30, 300):
        raise HTTPException(429, "Too many attempts. Try again later.")
    ch = challenges.take(body.ticket)
    if not ch or ch["kind"] != "login":
        raise HTTPException(400, "This took too long. Try again.")
    cid = str(body.credential.get("rawId") or body.credential.get("id") or "")[:400]
    p = db.scalar(select(Passkey).where(Passkey.credential_id == cid))
    if p is None:
        raise HTTPException(401, "This passkey isn't known here. Sign in with your password, then add it under Your account.")
    try:
        v = webauthn.verify_authentication_response(credential=body.credential, expected_challenge=ch["challenge"],
                                                    expected_rp_id=ch["rp_id"], expected_origin=ch["origins"],
                                                    credential_public_key=p.public_key,
                                                    credential_current_sign_count=p.sign_count, require_user_verification=True)
    except Exception as exc:
        audit(db, None, "auth.passkey_failed", "user", p.user_id, {"reason": str(exc)[:200]}, ip)
        db.commit()
        raise HTTPException(401, "The passkey couldn't be checked. Try again.")
    user = db.get(User, p.user_id)
    now = datetime.now(timezone.utc)
    if user is None or not user.is_active:
        raise HTTPException(403, "Account is deactivated")
    if user.locked_until and user.locked_until > now:
        raise HTTPException(423, "Account temporarily locked after repeated failed logins")
    p.sign_count = v.new_sign_count
    p.last_used_at = now
    return _complete_login(db, user, request, response, "passkey")
