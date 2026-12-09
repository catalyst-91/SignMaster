"""Secure eight-character player pairing and bulk provisioning.

Flow
----
1. Unpaired player -> ``POST /pairing/request``. Server returns a random 8-character code
   (shown on the display), a ``pairing_id`` and a ``poll_secret`` known only to the player.
   Only hashes of the code and poll secret are stored.
2. Administrator reads the code off the screen and submits it with ``POST /pairing/claim``
   (code verification + approval in one step). Claims are rate limited.
3. Player polls ``GET /pairing/{id}`` with ``X-Pairing-Secret``; once approved it receives
   its device id and long-lived device credential exactly once (then wiped server-side).
Codes expire (default 15 min) and are single-use.
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import Actor, client_ip, require
from ..events import hub
from ..manifest import content_changed, publish_player
from ..models import PairingRequest, Player, PlayerGroupMember, ProvisioningProfile
from ..ratelimit import limiter
from ..security import (
    constant_eq, new_pairing_code, new_token, pairing_code_hash, token_hash,
)
from .common import get_or_404, ser_player

router = APIRouter(tags=["pairing"])

PLATFORMS = {"browser", "windows", "linux", "macos", "brightsign", "tizen", "webos", "android", "philips", "simulator"}
CONFIG_FIELDS = {"orientation", "timezone", "default_playlist_id", "resolution_override", "volume", "maintenance",
                 "is_test_player", "tags"}


class PairingRequestIn(BaseModel):
    platform: str = "browser"
    device_uid: str | None = Field(default=None, max_length=200)
    serial: str | None = Field(default=None, max_length=200)
    model: str | None = Field(default=None, max_length=200)
    os_version: str | None = Field(default=None, max_length=200)
    app_version: str | None = Field(default=None, max_length=50)
    resolution: str | None = Field(default=None, max_length=20)
    capabilities: dict[str, Any] = {}
    enrollment_key: str | None = Field(default=None, max_length=200)


class ClaimIn(BaseModel):
    code: str = Field(min_length=8, max_length=16)
    name: str = Field(min_length=1, max_length=200)
    site_id: int | None = None
    group_ids: list[int] = []
    replace_player_id: str | None = None  # re-enrol: keep an existing player's configuration
    config: dict[str, Any] = {}


def _issue_credential(db: Session, req: PairingRequest, *, name: str, site_id: int | None, group_ids: list[int],
                      config: dict[str, Any], replace_player_id: str | None = None) -> Player:
    info = req.info or {}
    if replace_player_id:
        player = get_or_404(db, Player, replace_player_id, "Player")
        player.revoked_at = None
    else:
        player = Player(name=name, site_id=site_id)
        db.add(player)
    player.platform = req.platform
    player.device_uid = req.device_uid
    player.serial = info.get("serial")
    player.model = info.get("model")
    player.os_version = info.get("os_version")
    player.app_version = info.get("app_version")
    player.capabilities = info.get("capabilities") or {}
    if not replace_player_id:
        for k, v in config.items():
            if k in CONFIG_FIELDS:
                setattr(player, k, v)
    cred = new_token("smd_", 32)
    player.credential_hash = token_hash(cred)
    player.credential_issued_at = datetime.now(timezone.utc)
    db.flush()
    if not replace_player_id:
        for gid in group_ids:
            db.add(PlayerGroupMember(player_id=player.id, group_id=gid))
    req.status = "approved"
    req.player_id = player.id
    req.issued_credential = cred
    db.flush()
    publish_player(db, player, note="initial deployment")
    return player


def _match_profile(db: Session, key: str) -> ProvisioningProfile | None:
    prof = db.scalar(select(ProvisioningProfile).where(ProvisioningProfile.key_hash == token_hash(key)))
    if not prof or not prof.enabled:
        return None
    if prof.expires_at and prof.expires_at < datetime.now(timezone.utc):
        return None
    if prof.max_uses and prof.uses >= prof.max_uses:
        return None
    return prof


@router.post("/pairing/request", status_code=201)
def request_pairing(body: PairingRequestIn, request: Request, db: Session = Depends(get_db)):
    ip = client_ip(request)
    # Anonymous code requests are limited per IP. Bulk enrolment (many devices behind one NAT) is
    # limited per enrolment key instead; keys are 192-bit random so guessing is not feasible.
    bucket, limit = (f"pairreq:key:{token_hash(body.enrollment_key)[:16]}", 600) if body.enrollment_key else (f"pairreq:{ip}", 20)
    if not limiter.hit(bucket, limit, 60):
        raise HTTPException(429, "Too many pairing requests")
    if body.platform not in PLATFORMS:
        raise HTTPException(422, f"platform must be one of {sorted(PLATFORMS)}")
    s = get_settings()
    # Invalidate earlier pending requests from the same device so only the latest code works.
    if body.device_uid:
        for old in db.scalars(select(PairingRequest).where(PairingRequest.device_uid == body.device_uid,
                                                           PairingRequest.status == "pending")):
            old.status = "expired"
    code = new_pairing_code()
    while db.scalar(select(PairingRequest.id).where(PairingRequest.code_hash == pairing_code_hash(code),
                                                    PairingRequest.status == "pending")):
        code = new_pairing_code()  # pragma: no cover - astronomically unlikely
    secret = new_token("", 32)
    req = PairingRequest(code_hash=pairing_code_hash(code), poll_secret_hash=token_hash(secret),
                         platform=body.platform, device_uid=body.device_uid, ip=ip,
                         info=body.model_dump(exclude={"enrollment_key", "platform", "device_uid"}),
                         expires_at=datetime.now(timezone.utc) + timedelta(minutes=s.pairing_code_ttl_minutes))
    db.add(req)
    db.flush()
    auto = False
    if body.enrollment_key:
        prof = _match_profile(db, body.enrollment_key)
        if prof is None:
            raise HTTPException(403, "Enrollment key invalid, expired or exhausted")
        slot = next((d for d in prof.devices or [] if d.get("serial") and d["serial"] in (body.serial, body.device_uid)), None)
        name = (slot or {}).get("name") or f"{prof.name} {prof.uses + 1}"
        player = _issue_credential(db, req, name=name, site_id=(slot or {}).get("site_id") or prof.site_id,
                                   group_ids=prof.group_ids or [], config={**(prof.config or {}), **((slot or {}).get("config") or {})})
        prof.uses += 1
        audit(db, None, "player.provisioned", "player", player.id, {"profile": prof.name, "ip": ip})
        hub.emit("player.paired", {"player_id": player.id, "name": player.name, "via": "provisioning"})
        auto = True
    else:
        hub.notify_dashboards({"type": "pairing_pending", "id": req.id})
    db.commit()
    return {"pairing_id": req.id, "poll_secret": secret, "code": code, "expires_at": req.expires_at.isoformat(),
            "poll_interval": 3, "auto_approved": auto}


@router.get("/pairing/{pairing_id}")
def poll_pairing(pairing_id: str, request: Request, x_pairing_secret: str = Header(...), db: Session = Depends(get_db)):
    if not limiter.hit(f"pairpoll:{client_ip(request)}", 120, 60):
        raise HTTPException(429, "Polling too fast")
    req = db.get(PairingRequest, pairing_id)
    if req is None or not constant_eq(req.poll_secret_hash, token_hash(x_pairing_secret)):
        raise HTTPException(404, "Unknown pairing request")
    now = datetime.now(timezone.utc)
    if req.status == "pending" and req.expires_at < now:
        req.status = "expired"
        db.commit()
    if req.status == "approved" and req.issued_credential:
        cred, req.issued_credential, req.status = req.issued_credential, None, "consumed"
        player = db.get(Player, req.player_id)
        db.commit()
        return {"status": "approved", "player_id": req.player_id, "device_token": cred,
                "name": player.name if player else None}
    return {"status": req.status, "expires_at": req.expires_at.isoformat()}


@router.get("/pairing")
def list_pending(actor: Actor = Depends(require("players.pair")), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    rows = db.scalars(select(PairingRequest).where(PairingRequest.status == "pending", PairingRequest.expires_at > now)
                      .order_by(PairingRequest.created_at.desc()))
    # Codes are deliberately NOT returned: the administrator must read them from the physical screen.
    return [{"id": r.id, "platform": r.platform, "device_uid": r.device_uid, "ip": r.ip, "info": r.info,
             "created_at": r.created_at.isoformat(), "expires_at": r.expires_at.isoformat()} for r in rows]


@router.post("/pairing/claim")
def claim(body: ClaimIn, request: Request, actor: Actor = Depends(require("players.pair")), db: Session = Depends(get_db)):
    s = get_settings()
    if not limiter.hit(f"claim:{actor.id}:{client_ip(request)}", s.pairing_max_claim_attempts, 300):
        raise HTTPException(429, "Too many pairing attempts; wait a few minutes")
    req = db.scalar(select(PairingRequest).where(PairingRequest.code_hash == pairing_code_hash(body.code),
                                                 PairingRequest.status == "pending"))
    if req is None or req.expires_at < datetime.now(timezone.utc):
        audit(db, actor, "pairing.failed", None, None, {"reason": "invalid or expired code"})
        db.commit()
        raise HTTPException(404, "Pairing code not found or expired")
    player = _issue_credential(db, req, name=body.name, site_id=body.site_id, group_ids=body.group_ids,
                               config=body.config, replace_player_id=body.replace_player_id)
    audit(db, actor, "player.paired", "player", player.id, {"name": player.name, "platform": player.platform,
                                                             "reenrol": bool(body.replace_player_id)})
    hub.emit("player.paired", {"player_id": player.id, "name": player.name})
    db.commit()
    return ser_player(player, body.group_ids)


@router.post("/pairing/{pairing_id}/reject")
def reject(pairing_id: str, actor: Actor = Depends(require("players.pair")), db: Session = Depends(get_db)):
    req = get_or_404(db, PairingRequest, pairing_id, "Pairing request")
    req.status = "rejected"
    audit(db, actor, "pairing.rejected", "pairing", req.id)
    db.commit()
    return {"ok": True}


# ----------------------------------------------------- provisioning profiles
class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    site_id: int | None = None
    group_ids: list[int] = []
    config: dict[str, Any] = {}
    max_uses: int = 0
    expires_in_days: int | None = 30
    devices_csv: str | None = None  # columns: serial,name[,orientation][,timezone]


def _parse_devices_csv(text: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text.strip()))
    out = []
    for row in reader:
        row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        if not row.get("serial"):
            raise HTTPException(422, "Each CSV row requires a 'serial' column")
        cfg = {k: row[k] for k in ("orientation", "timezone") if row.get(k)}
        out.append({"serial": row["serial"], "name": row.get("name") or row["serial"], "config": cfg})
    return out


def _profile_out(p: ProvisioningProfile) -> dict[str, Any]:
    return {"id": p.id, "name": p.name, "key_prefix": p.key_prefix, "site_id": p.site_id, "group_ids": p.group_ids,
            "config": p.config, "devices": p.devices, "max_uses": p.max_uses, "uses": p.uses, "enabled": p.enabled,
            "expires_at": p.expires_at.isoformat() if p.expires_at else None}


@router.get("/provisioning")
def list_profiles(actor: Actor = Depends(require("players.pair")), db: Session = Depends(get_db)):
    return [_profile_out(p) for p in db.scalars(select(ProvisioningProfile).order_by(ProvisioningProfile.id))]


@router.post("/provisioning", status_code=201)
def create_profile(body: ProfileIn, actor: Actor = Depends(require("players.pair")), db: Session = Depends(get_db)):
    key = new_token("sme_", 24)
    p = ProvisioningProfile(name=body.name, key_prefix=key[:10], key_hash=token_hash(key), site_id=body.site_id,
                            group_ids=body.group_ids, config={k: v for k, v in body.config.items() if k in CONFIG_FIELDS},
                            max_uses=body.max_uses,
                            devices=_parse_devices_csv(body.devices_csv) if body.devices_csv else [],
                            expires_at=(datetime.now(timezone.utc) + timedelta(days=body.expires_in_days))
                            if body.expires_in_days else None)
    db.add(p)
    db.flush()
    audit(db, actor, "provisioning.create", "provisioning", p.id, {"name": p.name, "devices": len(p.devices)})
    db.commit()
    return {**_profile_out(p), "enrollment_key": key,
            "note": "Store this enrollment key now; it cannot be shown again."}


@router.patch("/provisioning/{pid}")
def toggle_profile(pid: int, enabled: bool, actor: Actor = Depends(require("players.pair")), db: Session = Depends(get_db)):
    p = get_or_404(db, ProvisioningProfile, pid, "Provisioning profile")
    p.enabled = enabled
    audit(db, actor, "provisioning.update", "provisioning", p.id, {"enabled": enabled})
    db.commit()
    return _profile_out(p)


@router.delete("/provisioning/{pid}")
def delete_profile(pid: int, actor: Actor = Depends(require("players.pair")), db: Session = Depends(get_db)):
    p = get_or_404(db, ProvisioningProfile, pid, "Provisioning profile")
    db.delete(p)
    audit(db, actor, "provisioning.delete", "provisioning", pid)
    db.commit()
    content_changed(db)
    return {"ok": True}
