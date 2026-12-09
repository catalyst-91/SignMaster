"""Deployment preflight, publishing, staged rollouts and rollback."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..events import hub
from ..manifest import active_players, build_manifest, publish_player
from ..models import Deployment, Player, PlayerGroupMember, Rollout
from .common import get_or_404, iso

router = APIRouter(tags=["deployments"])

# Conservative per-platform decode limits used by preflight (documented in COMPATIBILITY.md).
PLATFORM_LIMITS: dict[str, dict[str, Any]] = {
    "brightsign": {"max_video": (3840, 2160), "codecs": {"h264", "hevc"}},
    "tizen": {"max_video": (3840, 2160), "codecs": {"h264", "hevc", "vp9"}},
    "webos": {"max_video": (3840, 2160), "codecs": {"h264", "hevc", "vp9"}},
    "android": {"max_video": (1920, 1080), "codecs": {"h264"}},
    "browser": {"max_video": (3840, 2160), "codecs": {"h264", "vp9", "av1"}},
    "windows": {"max_video": (3840, 2160), "codecs": {"h264", "vp9", "av1", "hevc"}},
    "linux": {"max_video": (3840, 2160), "codecs": {"h264", "vp9", "av1"}},
    "macos": {"max_video": (3840, 2160), "codecs": {"h264", "vp9", "av1", "hevc"}},
}


def resolve_targets(db: Session, player_ids: list[str], group_ids: list[int], all_players: bool) -> list[Player]:
    ids = set(player_ids)
    if group_ids:
        ids |= set(db.scalars(select(PlayerGroupMember.player_id).where(PlayerGroupMember.group_id.in_(group_ids))))
    if all_players:
        return active_players(db)
    return [p for p in (db.get(Player, i) for i in ids) if p and p.revoked_at is None]


def preflight_player(db: Session, p: Player) -> dict[str, Any]:
    from ..models import MediaAsset

    m = build_manifest(db, p)
    issues: list[dict[str, str]] = [{"level": "warning", "message": w} for w in m["warnings"]]
    caps = p.capabilities or {}
    limits = PLATFORM_LIMITS.get(p.platform, PLATFORM_LIMITS["browser"])
    max_w, max_h = caps.get("max_video") or limits["max_video"]
    codecs = set(caps.get("video_codecs") or limits["codecs"])
    for entry in m["media"].values():
        if entry["kind"] != "video":
            continue
        asset = db.get(MediaAsset, entry["id"])
        vc = (asset.codecs or {}).get("video_codec") if asset else None
        uses_variant = "variant=" in entry["url"]
        if vc and not uses_variant and vc not in codecs:
            issues.append({"level": "error", "message": f"'{entry['name']}' uses codec {vc} unsupported on {p.platform}"})
        if (entry.get("width") or 0) > max_w or (entry.get("height") or 0) > max_h:
            issues.append({"level": "error", "message": f"'{entry['name']}' resolution {entry.get('width')}x{entry.get('height')} exceeds player limit {max_w}x{max_h}"})
    st = p.status or {}
    free = st.get("storage_free")
    if free is not None and m["total_bytes"] > free + (st.get("cache_bytes") or 0):
        issues.append({"level": "error", "message": f"Insufficient storage: needs {m['total_bytes']} bytes, {free} free"})
    screen = st.get("resolution") or p.resolution_override
    if screen and "x" in str(screen):
        sw, sh = (int(x) for x in str(screen).split("x")[:2])
        portrait_screen = p.orientation.startswith("portrait")
        for lay in m["layouts"].values():
            lay_portrait = lay["height"] > lay["width"]
            if lay_portrait != portrait_screen:
                issues.append({"level": "warning", "message": f"Layout '{lay['name']}' orientation differs from player orientation (will be letterboxed)"})
    if not m["schedules"] and not p.default_playlist_id:
        issues.append({"level": "info", "message": "No schedules or fallback playlist - player will show idle screen"})
    from datetime import date as _date, timedelta as _td
    from ..schedule_engine import Rule, find_conflicts
    rules = [Rule.from_dict(r) for r in m["schedules"]]
    hol = {_date.fromisoformat(h) for h in m["holidays"]}
    for c in find_conflicts(rules, _date.today(), _date.today() + _td(days=14), hol):
        issues.append({"level": "warning", "message": f"Schedules {c['a']} and {c['b']} overlap with equal priority from {c['from']}"})
    return {"player_id": p.id, "player_name": p.name, "version": m["version"], "total_bytes": m["total_bytes"],
            "ok": not any(i["level"] == "error" for i in issues), "issues": issues,
            "changed": p.active_manifest_version != m["version"]}


class TargetIn(BaseModel):
    player_ids: list[str] = []
    group_ids: list[int] = []
    all_players: bool = False


class PublishIn(TargetIn):
    note: str | None = None
    ignore_errors: bool = False
    test_player_ids: list[str] = []  # staged rollout: deploy here first


@router.post("/deployments/preflight")
def preflight(body: TargetIn, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    players = resolve_targets(db, body.player_ids, body.group_ids, body.all_players)
    results = [preflight_player(db, p) for p in players]
    return {"ok": all(r["ok"] for r in results), "players": results}


@router.post("/deployments/publish")
def publish(body: PublishIn, actor: Actor = Depends(require("deploy.publish")), db: Session = Depends(get_db)):
    players = resolve_targets(db, body.player_ids, body.group_ids, body.all_players)
    if not players:
        raise HTTPException(422, "No target players")
    checks = {r["player_id"]: r for r in (preflight_player(db, p) for p in players)}
    if not body.ignore_errors and not all(r["ok"] for r in checks.values()):
        raise HTTPException(422, detail={"message": "Preflight failed", "players": list(checks.values())})
    uid = actor.user.id if actor.user else None
    if body.test_player_ids:
        test = [p for p in players if p.id in set(body.test_player_ids)]
        rest = [p.id for p in players if p.id not in set(body.test_player_ids)]
        if not test:
            raise HTTPException(422, "Test players must be among the targets")
        ro = Rollout(test_player_ids=[p.id for p in test], remaining_player_ids=rest, created_by=uid)
        db.add(ro)
        db.flush()
        for p in test:
            publish_player(db, p, created_by=uid, note=body.note or "staged: test", rollout_id=ro.id, force=True)
        audit(db, actor, "deploy.staged", "rollout", ro.id, {"test": ro.test_player_ids, "remaining": rest})
        db.commit()
        return {"rollout_id": ro.id, "status": "testing", "test_players": ro.test_player_ids, "remaining": rest}
    created = []
    for p in players:
        d = publish_player(db, p, created_by=uid, note=body.note or "manual publish")
        if d:
            created.append(p.id)
    audit(db, actor, "deploy.publish", "player", None, {"players": [p.id for p in players], "changed": created})
    hub.emit("deployment.published", {"players": created})
    db.commit()
    return {"published": created, "unchanged": [p.id for p in players if p.id not in created]}


def _rollout_out(db: Session, ro: Rollout) -> dict[str, Any]:
    tests = []
    for pid in ro.test_player_ids:
        d = db.scalar(select(Deployment).where(Deployment.player_id == pid, Deployment.rollout_id == ro.id)
                      .order_by(Deployment.id.desc()).limit(1))
        p = db.get(Player, pid)
        tests.append({"player_id": pid, "name": p.name if p else pid, "status": d.status if d else "unknown",
                      "version": d.version if d else None})
    return {"id": ro.id, "status": ro.status, "test_players": tests, "remaining_player_ids": ro.remaining_player_ids,
            "verified": all(t["status"] == "active" for t in tests), "created_at": iso(ro.created_at)}


@router.get("/rollouts")
def list_rollouts(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    return [_rollout_out(db, r) for r in db.scalars(select(Rollout).order_by(Rollout.created_at.desc()).limit(50))]


@router.post("/rollouts/{rid}/promote")
def promote(rid: str, force: bool = False, actor: Actor = Depends(require("deploy.publish")), db: Session = Depends(get_db)):
    ro = get_or_404(db, Rollout, rid, "Rollout")
    info = _rollout_out(db, ro)
    if ro.status != "testing":
        raise HTTPException(409, f"Rollout is {ro.status}")
    if not info["verified"] and not force:
        raise HTTPException(409, "Test players have not confirmed activation yet (pass force=true to override)")
    uid = actor.user.id if actor.user else None
    for pid in ro.remaining_player_ids:
        p = db.get(Player, pid)
        if p:
            publish_player(db, p, created_by=uid, note="staged: promoted", rollout_id=ro.id)
    ro.status = "promoted"
    audit(db, actor, "deploy.promote", "rollout", ro.id, {"forced": force and not info["verified"]})
    db.commit()
    return _rollout_out(db, ro)


@router.post("/rollouts/{rid}/cancel")
def cancel(rid: str, actor: Actor = Depends(require("deploy.publish")), db: Session = Depends(get_db)):
    """Cancel a staged rollout and roll the test players back to their previous deployment."""
    ro = get_or_404(db, Rollout, rid, "Rollout")
    for pid in ro.test_player_ids:
        _rollback_player(db, pid, actor, exclude_rollout=ro.id)
    ro.status = "cancelled"
    audit(db, actor, "deploy.cancel", "rollout", ro.id)
    db.commit()
    return _rollout_out(db, ro)


def _rollback_player(db: Session, player_id: str, actor: Actor, exclude_rollout: str | None = None,
                     to_deployment: int | None = None) -> Deployment | None:
    p = get_or_404(db, Player, player_id, "Player")
    if to_deployment:
        target = get_or_404(db, Deployment, to_deployment, "Deployment")
        if target.player_id != player_id:
            raise HTTPException(422, "Deployment belongs to another player")
    else:
        stmt = select(Deployment).where(Deployment.player_id == player_id, Deployment.status.in_(("active", "superseded")))
        if exclude_rollout:
            stmt = stmt.where((Deployment.rollout_id.is_(None)) | (Deployment.rollout_id != exclude_rollout))
        current = p.active_manifest_version
        cands = [d for d in db.scalars(stmt.order_by(Deployment.id.desc())) if d.version != current or exclude_rollout]
        target = cands[0] if cands else None
    if target is None:
        return None
    return publish_player(db, p, created_by=actor.user.id if actor.user else None, manifest=target.manifest,
                          note=f"rollback to deployment {target.id}", force=True)


class RollbackIn(BaseModel):
    player_id: str
    deployment_id: int | None = None


@router.post("/deployments/rollback")
def rollback(body: RollbackIn, actor: Actor = Depends(require("deploy.publish")), db: Session = Depends(get_db)):
    d = _rollback_player(db, body.player_id, actor, to_deployment=body.deployment_id)
    if d is None:
        raise HTTPException(404, "No earlier deployment to roll back to")
    audit(db, actor, "deploy.rollback", "player", body.player_id, {"to_version": d.version})
    db.commit()
    return {"deployment_id": d.id, "version": d.version}


@router.get("/deployments")
def recent(limit: int = 100, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    rows = db.execute(select(Deployment, Player.name).join(Player, Player.id == Deployment.player_id)
                      .order_by(Deployment.id.desc()).limit(min(limit, 500))).all()
    return [{"id": d.id, "player_id": d.player_id, "player_name": name, "version": d.version, "status": d.status,
             "note": d.note, "rollout_id": d.rollout_id, "created_at": iso(d.created_at),
             "activated_at": iso(d.activated_at)} for d, name in rows]
