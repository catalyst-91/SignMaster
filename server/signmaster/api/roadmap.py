"""APIs for the optional feature groups. Each router answers 404 while its feature is off.

  /rules        advertiser rules: content metadata, arranged playlist preview, reservations,
                plain-language scheduling (needs confirmation), dayparts          [ad_rules]
  /compliance   place-and-time content rules, automatic content checks, provenance  [compliance]
  /reliability  settings, spares and quarantine status, remote-hands links         [reliability]
  /insights     proof of play, unusual changes, ROI, what-if, optimiser            [insights / optimiser]
  /audience     anonymous counts from sensors (and a simulated sensor)             [audience]
  /polls, /drivers, /venue-systems                                                 [interactive / venue_systems]
  /requests     request and approval inbox, moderated photo wall                    [staff]
  /kill-switch  always available: blank chosen screens instantly (beats everything but emergencies)
"""
from __future__ import annotations

import hashlib
import secrets
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import checks, drivers, features, insights, proof, roadmap, rules
from ..audit import audit
from ..db import get_db
from ..deps import Actor, current_device, require
from ..events import hub
from ..manifest import build_manifest, content_changed, publish_player
from ..models import (
    AdReservation, AudienceSample, Condition, ContentRequest, Deployment, EmergencyBroadcast, Layout, MediaAsset,
    PlaybackEvent, Player, PlayerGroup, PlayerLog, Playlist, Poll, PollVote, QrScanDay, Site,
)
from ..security import token_hash
from ..store import get_setting, set_setting
from .common import get_or_404

router = APIRouter(tags=["optional features"])
public = APIRouter(include_in_schema=False)


def feat(name: str):
    return Depends(features.require_feature(name))


def _content_names(db: Session, display: bool = False) -> dict[str, str]:
    """name -> key, lower-cased for matching (or as written when display=True, for summaries)."""
    out: dict[str, str] = {}
    f = (lambda n: n) if display else str.lower
    for p in db.scalars(select(Playlist).where(Playlist.deleted_at.is_(None))):
        out[f(p.name)] = f"playlist:{p.id}"
    for l in db.scalars(select(Layout).where(Layout.deleted_at.is_(None), Layout.is_template.is_(False))):
        out.setdefault(f(l.name), f"layout:{l.id}")
    for m in db.scalars(select(MediaAsset).where(MediaAsset.deleted_at.is_(None))):
        out.setdefault(f(m.name), f"media:{m.id}")
    return out


def _target_names(db: Session, display: bool = False) -> dict[str, str]:
    out: dict[str, str] = {}
    f = (lambda n: n) if display else str.lower
    for g in db.scalars(select(PlayerGroup)):
        out[f(g.name)] = f"group:{g.id}"
        if not display:
            out.setdefault(g.name.lower() + " screens", f"group:{g.id}")
    for p in db.scalars(select(Player).where(Player.revoked_at.is_(None))):
        out.setdefault(f(p.name), f"player:{p.id}")
    return out


# =================================================================== advertiser rules

class MetaIn(BaseModel):
    advertiser: str | None = None
    category: str | None = None
    share: float | None = Field(default=None, ge=0, le=100)
    after: str | None = None
    requires: list[str] = []
    flags: list[str] = []
    provenance: dict[str, Any] | None = None


@router.get("/rules/meta", dependencies=[feat("ad_rules")])
def list_meta(actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return roadmap.all_meta(db)


def _put_meta(key: str, body: MetaIn, actor: Actor, db: Session):
    try:
        v = roadmap.set_meta(db, key, body.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e))
    audit(db, actor, "content.rules_meta", "content", key, v)
    db.commit()
    content_changed(db)
    return v


@router.put("/rules/meta/{key}", dependencies=[feat("ad_rules")])
def put_meta(key: str, body: MetaIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    return _put_meta(key, body, actor, db)


@router.get("/rules/playlists/{playlist_id}", dependencies=[feat("ad_rules")])
def preview_playlist(playlist_id: int, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    """The loop as players will play it with the rules applied, and how well promises are met."""
    pl = get_or_404(db, Playlist, playlist_id, "Playlist")
    meta = roadmap.all_meta(db)
    slots = []
    for it in pl.items:
        ref = it.media_id if it.item_type == "media" else it.layout_id
        key = f"{it.item_type}:{ref}"
        name = (db.get(MediaAsset, ref).name if it.item_type == "media" and db.get(MediaAsset, ref) else
                db.get(Layout, ref).name if it.item_type == "layout" and db.get(Layout, ref) else key)
        m = meta.get(key, {})
        slots.append(rules.Slot(key, it.duration_ms or 10000, m.get("advertiser"), m.get("category"), m.get("share"), m.get("after"), {**m, "name": name}))
    order, rep = rules.arrange(slots)
    loop_ms = sum(s.duration_ms for s in order)
    return {"playlist": pl.name, "loop_seconds": round(loop_ms / 1000, 1),
            "order": [{"key": s.key, "name": s.meta.get("name"), "advertiser": s.advertiser, "category": s.category, "seconds": s.duration_ms / 1000} for s in order],
            **rep}


class ReservationIn(BaseModel):
    advertiser: str = Field(min_length=1, max_length=200)
    share: float = Field(gt=0, le=100)
    start_date: date
    end_date: date
    player_ids: list[str] = Field(min_length=1)
    status: Literal["held", "confirmed", "cancelled"] = "confirmed"
    content_keys: list[str] = []
    notes: str | None = None


def _res(r: AdReservation) -> dict[str, Any]:
    return {"id": r.id, "advertiser": r.advertiser, "share": r.share, "start_date": r.start_date.isoformat(), "end_date": r.end_date.isoformat(),
            "player_ids": r.player_ids, "status": r.status, "content_keys": r.content_keys, "notes": r.notes}


def _check_capacity(db: Session, body: ReservationIn, rid: int | None) -> None:
    if body.end_date < body.start_date:
        raise HTTPException(422, "The end date is before the start date")
    if body.status == "cancelled":
        return
    existing = [rules.Reservation(r.id, r.advertiser, r.share, r.start_date, r.end_date, r.player_ids, r.status)
                for r in db.scalars(select(AdReservation).where(AdReservation.end_date >= body.start_date, AdReservation.start_date <= body.end_date))]
    probs = rules.capacity_problems(existing, rules.Reservation(rid or -1, body.advertiser, body.share, body.start_date, body.end_date, body.player_ids, body.status))
    if probs:
        raise HTTPException(409, {"message": "Not enough airtime left for this booking", "problems": probs})


@router.get("/rules/reservations", dependencies=[feat("ad_rules")])
def list_reservations(actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return [_res(r) for r in db.scalars(select(AdReservation).order_by(AdReservation.start_date))]


@router.post("/rules/reservations", status_code=201, dependencies=[feat("ad_rules")])
def create_reservation(body: ReservationIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    _check_capacity(db, body, None)
    r = AdReservation(**body.model_dump(), created_by=actor.user.id if actor.user else None)
    db.add(r)
    db.flush()
    audit(db, actor, "reservation.create", "reservation", r.id, body.model_dump(mode="json"))
    db.commit()
    return _res(r)


@router.put("/rules/reservations/{rid}", dependencies=[feat("ad_rules")])
def update_reservation(rid: int, body: ReservationIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    r = get_or_404(db, AdReservation, rid, "Reservation")
    _check_capacity(db, body, rid)
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    audit(db, actor, "reservation.update", "reservation", r.id, body.model_dump(mode="json"))
    db.commit()
    return _res(r)


@router.get("/rules/availability", dependencies=[feat("ad_rules")])
def availability(player_id: str, start: date, end: date, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    days = []
    rs = [r for r in db.scalars(select(AdReservation).where(AdReservation.status != "cancelled")) if player_id in r.player_ids]
    d = start
    while d <= end and len(days) < 366:
        used = sum(r.share for r in rs if r.start_date <= d <= r.end_date)
        days.append({"date": d.isoformat(), "booked": used, "free": max(0, 100 - used)})
        d += timedelta(days=1)
    return days


class ParseIn(BaseModel):
    text: str = Field(min_length=3, max_length=500)


@router.post("/rules/parse", dependencies=[feat("ad_rules")])
def parse(body: ParseIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    """A proposal only: nothing is saved until it's confirmed."""
    tz_today = date.today()
    p = rules.parse_schedule(body.text, _content_names(db), _target_names(db), tz_today, get_setting(db, roadmap.DAYPARTS_KEY) or None)
    p["summary"] = rules.summarise(p, _content_names(db, True), _target_names(db, True))  # with names as written
    return p


class ConfirmIn(BaseModel):
    proposal: dict[str, Any]
    name: str | None = Field(default=None, max_length=200)


@router.post("/rules/parse/confirm", status_code=201, dependencies=[feat("ad_rules")])
def confirm(body: ConfirmIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    from .schedules import ScheduleIn, create_schedule
    p = body.proposal
    if not p.get("content") or not p.get("targets"):
        raise HTTPException(422, "The proposal is missing its content or screens")
    ctype, cid = p["content"].split(":")
    player_ids = [t.split(":", 1)[1] for t in p["targets"] if t.startswith("player:")]
    group_ids = [int(t.split(":", 1)[1]) for t in p["targets"] if t.startswith("group:")]
    if p["targets"] == ["all"]:
        player_ids = [x.id for x in db.scalars(select(Player).where(Player.revoked_at.is_(None)))]
    days = "".join(str(int(d) - 1) for d in (p.get("days") or "1234567"))  # schedules count Monday as 0
    si = ScheduleIn(name=body.name or p.get("summary", "Schedule")[:200], content_type=ctype, **{f"{ctype}_id": int(cid)},
                    start_date=date.fromisoformat(p["start_date"]) if p.get("start_date") else date.today(),
                    end_date=date.fromisoformat(p["end_date"]) if p.get("end_date") else None,
                    start_time=p.get("start_time"), end_time=p.get("end_time"), days_of_week=days,
                    priority=50 if p.get("priority") == "high" else 10, player_ids=player_ids, group_ids=group_ids)
    return create_schedule(si, actor, db)


@router.get("/rules/dayparts", dependencies=[feat("ad_rules")])
def get_dayparts(actor: Actor = Depends(require("schedules.read")), db: Session = Depends(get_db)):
    return {**rules.DEFAULT_DAYPARTS, **(get_setting(db, roadmap.DAYPARTS_KEY) or {})}


@router.put("/rules/dayparts", dependencies=[feat("ad_rules")])
def put_dayparts(body: dict[str, list[str]], actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    import re as _re
    clean = {}
    for k, v in body.items():
        if not (isinstance(v, list) and len(v) == 2 and all(_re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", x) for x in v)):
            raise HTTPException(422, f"{k}: give a start and end time like [\"06:00\", \"11:00\"]")
        clean[k.lower().strip()[:40]] = v
    set_setting(db, roadmap.DAYPARTS_KEY, clean)
    db.commit()
    return get_dayparts(actor, db)


# =================================================================== governance

class ComplianceRule(BaseModel):
    flags: list[str] = Field(min_length=1)
    site_tags: list[str] = []
    hours: list[str] | None = None
    days: str | None = Field(default=None, pattern=r"^[1-7]{1,7}$")
    reason: str | None = Field(default=None, max_length=200)


@router.get("/compliance/rules", dependencies=[feat("compliance")])
def get_compliance(actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return {"rules": get_setting(db, roadmap.COMPLIANCE_KEY) or [], "flags": list(rules.RESTRICTED)}


@router.put("/compliance/rules", dependencies=[feat("compliance")])
def put_compliance(body: list[ComplianceRule], actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    out = []
    for r in body:
        bad = set(r.flags) - set(rules.RESTRICTED)
        if bad:
            raise HTTPException(422, f"Unknown content flag: {', '.join(sorted(bad))}")
        if r.hours and (len(r.hours) != 2 or any(len(h) != 5 for h in r.hours)):
            raise HTTPException(422, "hours must be a start and end time like [\"07:00\", \"17:00\"]")
        out.append(r.model_dump(exclude_none=True))
    set_setting(db, roadmap.COMPLIANCE_KEY, out)
    audit(db, actor, "compliance.rules", "setting", "compliance_rules", {"rules": out})
    db.commit()
    content_changed(db)
    return get_compliance(actor, db)


@router.put("/compliance/meta/{key}", dependencies=[feat("compliance")])
def put_flags(key: str, body: MetaIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    """Content flags and provenance (shares the content metadata store with advertiser rules)."""
    cur = roadmap.all_meta(db).get(key, {})
    merged = MetaIn(**{**cur, "flags": body.flags, "provenance": body.provenance if body.provenance is not None else cur.get("provenance")})
    return _put_meta(key, merged, actor, db)


@router.get("/compliance/checks", dependencies=[feat("compliance")])
def content_checks(layout_id: int | None = None, safe_pct: float = Query(5.0, ge=0, le=20), actor: Actor = Depends(require("content.read")),
                   db: Session = Depends(get_db)):
    q = select(Layout).where(Layout.deleted_at.is_(None), Layout.is_template.is_(False))
    if layout_id:
        q = q.where(Layout.id == layout_id)
    out = []
    for lay in db.scalars(q):
        found = checks.check_layout(lay.document or {}, lay.width, lay.height, safe_pct)
        out.append({"layout_id": lay.id, "name": lay.name, "findings": found,
                    "errors": sum(1 for f in found if f["level"] == "error"), "warnings": sum(1 for f in found if f["level"] == "warning")})
    return out


@router.get("/compliance/provenance", dependencies=[feat("compliance")])
def provenance(actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    """Where each media file came from: who uploaded it, its fingerprint, and any recorded source."""
    meta = roadmap.all_meta(db)
    out = []
    for m in db.scalars(select(MediaAsset).where(MediaAsset.deleted_at.is_(None)).order_by(MediaAsset.id)):
        pv = (meta.get(f"media:{m.id}") or {}).get("provenance") or {}
        out.append({"key": f"media:{m.id}", "name": m.name, "sha256": m.sha256, "uploaded": m.created_at.isoformat() if m.created_at else None,
                    "uploaded_by": m.created_by, "original_name": m.original_name, **pv})
    return out


class KillIn(BaseModel):
    scope: Literal["all", "sites", "groups", "players"] = "players"
    target_ids: list[Any] = []
    reason: str = Field(min_length=3, max_length=300)
    minutes: int | None = Field(default=None, ge=1, le=7 * 24 * 60)


@router.post("/kill-switch", status_code=201)
def kill_switch(body: KillIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    """Blank chosen screens now (wrong content on air, a legal take-down). Always available. Shown above
    all content and schedules; only emergency messages appear over it. Clear it like any broadcast."""
    from .emergency import _push
    if body.scope != "all" and not body.target_ids:
        raise HTTPException(422, "Choose the screens to blank")
    now = datetime.now(timezone.utc)
    b = EmergencyBroadcast(title="Screens blanked", message=body.reason, level="blank", scope=body.scope, target_ids=body.target_ids,
                           style={"layout": "fullscreen"}, starts_at=now, ends_at=now + timedelta(minutes=body.minutes) if body.minutes else None,
                           created_by=actor.user.id if actor.user else None)
    db.add(b)
    db.flush()
    audit(db, actor, "kill_switch.on", "broadcast", b.id, body.model_dump())
    db.commit()
    _push(db, b)
    hub.emit("kill_switch", {"id": b.id, "scope": body.scope, "reason": body.reason})
    return {"id": b.id, "clear": f"/api/v1/broadcasts/{b.id}/clear"}


# =================================================================== reliability

@router.get("/reliability", dependencies=[feat("reliability")])
def get_reliability(actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    players = list(db.scalars(select(Player).where(Player.revoked_at.is_(None))))
    quarantined = list(db.scalars(select(Deployment).where(Deployment.status == "failed", Deployment.note.like("quarantined%"))
                                  .order_by(Deployment.id.desc()).limit(20)))
    return {
        "settings": roadmap.reliability(db),
        "spares": [{"id": p.id, "name": p.name, "site_id": p.site_id, "standing_in_for": (p.options or {}).get("standing_in_for")}
                   for p in players if (p.options or {}).get("spare")],
        "quarantined": [{"player_id": d.player_id, "version": d.version[:12], "note": d.note, "at": d.created_at.isoformat()} for d in quarantined],
        "stagger": {p.id: roadmap.stagger_delay(p.id, int(roadmap.reliability(db)["stagger_s"])) for p in players},
    }


@router.put("/reliability", dependencies=[feat("reliability")])
def put_reliability(body: dict[str, Any], actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    allowed = set(roadmap.RELIABILITY_DEFAULTS)
    bad = set(body) - allowed
    if bad:
        raise HTTPException(422, f"Unknown setting: {', '.join(sorted(bad))}")
    if "pixel_shift" in body and not (0 <= int(body["pixel_shift"].get("px", 4)) <= 20):
        raise HTTPException(422, "Pixel shift is 0 to 20 pixels")
    if "deadman_hours" in body and not (0 <= float(body["deadman_hours"]) <= 24 * 30):
        raise HTTPException(422, "The dead-man's switch is 0 (off) to 720 hours")
    set_setting(db, roadmap.RELIABILITY_KEY, {**(get_setting(db, roadmap.RELIABILITY_KEY) or {}), **body})
    audit(db, actor, "reliability.settings", "setting", "reliability", body)
    db.commit()
    content_changed(db)
    return roadmap.reliability(db)


@router.post("/players/{player_id}/hands-link", dependencies=[feat("reliability")])
def hands_link(player_id: str, request: Request, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    """A link (shown as a QR code on the screen's setup panel and printable) for whoever is at the
    screen: what it is, whether it's online, and the usual fixes. They can report back without logging in."""
    p = get_or_404(db, Player, player_id, "Player")
    tok = secrets.token_urlsafe(18)
    p.options = {**(p.options or {}), "hands_token": token_hash(tok)}
    audit(db, actor, "player.hands_link", "player", p.id, {})
    db.commit()
    return {"url": str(request.base_url).rstrip("/") + f"/hands/{tok}", "token": tok}


def _hands_player(db: Session, tok: str) -> Player:
    h = token_hash(tok)
    for p in db.scalars(select(Player).where(Player.revoked_at.is_(None))):
        if (p.options or {}).get("hands_token") == h:
            return p
    raise HTTPException(404, "This link isn't valid any more")


@public.get("/hands/{tok}", response_class=HTMLResponse)
def hands_page(tok: str, db: Session = Depends(get_db)):
    import html
    if not features.is_on(db, "reliability"):
        raise HTTPException(404, "Not found")
    p = _hands_player(db, tok)
    site = db.get(Site, p.site_id) if p.site_id else None
    online = p.last_heartbeat_at and datetime.now(timezone.utc) - p.last_heartbeat_at < timedelta(minutes=2)
    e = html.escape
    steps = ["Check the screen and the player have power (lights on).", "Check the network cable or Wi-Fi.",
             "Turn the player off at the wall, wait 10 seconds, turn it back on.", "Wait two minutes: it shows its last content even without a network."]
    body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>{e(p.name)}</title><style>body{{font:17px/1.5 system-ui,sans-serif;margin:0;padding:20px;max-width:560px;color:#14202b}}h1{{font-size:24px;margin:0 0 4px}}
.st{{display:inline-block;padding:2px 10px;border-radius:99px;background:{'#dff3e4' if online else '#fde2e2'}}}li{{margin:6px 0}}textarea,input,button{{font:inherit;width:100%;box-sizing:border-box;padding:10px;margin:6px 0;border-radius:8px;border:1px solid #9aa8b5}}button{{background:#1d4f7a;color:#fff;border:0}}</style></head>
<body><h1>{e(p.name)}</h1><p>{e(site.name if site else '')}</p><p class="st">{'Online' if online else 'Not reporting'}</p>
<h2>Usual fixes</h2><ol>{''.join(f'<li>{e(s)}</li>' for s in steps)}</ol>
<h2>Tell us what you did</h2><form method="post"><input name="name" placeholder="Your name" maxlength="80" required><textarea name="note" rows="4" maxlength="1000" placeholder="What you found or did" required></textarea><button>Send</button></form></body></html>"""
    return HTMLResponse(body, headers={"Cache-Control": "no-store"})


@public.post("/hands/{tok}", response_class=HTMLResponse)
def hands_report(tok: str, name: str = Form(..., max_length=80), note: str = Form(..., max_length=1000), db: Session = Depends(get_db)):
    if not features.is_on(db, "reliability"):
        raise HTTPException(404, "Not found")
    p = _hands_player(db, tok)
    db.add(PlayerLog(player_id=p.id, level="info", message=f"On-site report from {name[:80]}: {note[:1000]}"))
    db.commit()
    hub.emit("player.hands_report", {"player_id": p.id, "name": name[:80]})
    return HTMLResponse("<!doctype html><meta name=viewport content='width=device-width'><p style='font:18px system-ui;padding:20px'>Thanks, that's been passed on.</p>")


# =================================================================== insights

@router.post("/insights/proof/seal", dependencies=[feat("insights")])
def seal(until: date | None = None, actor: Actor = Depends(require("reports.read")), db: Session = Depends(get_db)):
    n = proof.seal_through(db, until or (datetime.now(timezone.utc) - timedelta(days=1)).date())
    db.commit()
    return {"sealed_days": n, **proof.verify(db)}


@router.get("/insights/proof/verify", dependencies=[feat("insights")])
def verify(actor: Actor = Depends(require("reports.read")), db: Session = Depends(get_db)):
    return proof.verify(db)


@router.get("/insights/proof/receipt/{event_id}", dependencies=[feat("insights")])
def receipt(event_id: int, actor: Actor = Depends(require("reports.read")), db: Session = Depends(get_db)):
    ev = get_or_404(db, PlaybackEvent, event_id, "Play")
    r = proof.receipt(db, ev)
    if not r:
        raise HTTPException(409, "That day hasn't been sealed yet")
    return {**r, "valid": proof.check_receipt(r)}


@router.get("/insights/anomalies", dependencies=[feat("insights")])
def anomalies(metric: Literal["plays", "scans", "audience"] = "plays", days: int = Query(60, ge=15, le=365),
              actor: Actor = Depends(require("reports.read")), db: Session = Depends(get_db)):
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=days - 1)
    counts: dict[date, float] = {start + timedelta(days=i): 0.0 for i in range(days)}
    if metric == "plays":
        for d, n in db.execute(select(func.date(PlaybackEvent.started_at), func.count()).where(PlaybackEvent.started_at >= datetime.combine(start, datetime.min.time(), timezone.utc))
                               .group_by(func.date(PlaybackEvent.started_at))):
            counts[date.fromisoformat(str(d))] = float(n)
    elif metric == "scans":
        for d, n in db.execute(select(QrScanDay.day, func.sum(QrScanDay.count)).where(QrScanDay.day >= start).group_by(QrScanDay.day)):
            counts[d if isinstance(d, date) else date.fromisoformat(str(d))] = float(n or 0)
    else:
        for d, n in db.execute(select(func.date(AudienceSample.bucket), func.sum(AudienceSample.people)).where(AudienceSample.bucket >= datetime.combine(start, datetime.min.time(), timezone.utc))
                               .group_by(func.date(AudienceSample.bucket))):
            counts[date.fromisoformat(str(d))] = float(n or 0)
    days_list = sorted(counts)
    series = [counts[d] for d in days_list]
    found = insights.anomalies(series)
    return {"metric": metric, "series": [{"date": d.isoformat(), "value": v} for d, v in zip(days_list, series)],
            "anomalies": [{**a, "date": days_list[a["index"]].isoformat()} for a in found]}


class RoiIn(BaseModel):
    screens: int = Field(ge=1, le=100000)
    hardware_cost: float = Field(ge=0)
    monthly_running: float = Field(ge=0)
    months: int = Field(ge=1, le=240)
    revenue_per_month: float = Field(ge=0)
    content_cost_per_month: float = Field(default=0, ge=0)


@router.post("/insights/roi", dependencies=[feat("insights")])
def roi(body: RoiIn, actor: Actor = Depends(require("reports.read"))):
    return insights.roi(**body.model_dump())


@router.post("/insights/what-if", dependencies=[feat("insights")])
def what_if(change: dict[str, float], player_id: str | None = None, on: date | None = None,
            actor: Actor = Depends(require("reports.read")), db: Session = Depends(get_db)):
    on = on or date.today()
    current: dict[str, float] = {}
    for r in db.scalars(select(AdReservation).where(AdReservation.status != "cancelled", AdReservation.start_date <= on, AdReservation.end_date >= on)):
        if player_id is None or player_id in r.player_ids:
            current[r.advertiser] = current.get(r.advertiser, 0) + r.share
    return insights.what_if_share(current, change)


class OutcomeIn(BaseModel):
    key: str = Field(pattern=r"^(media|layout):\d+$")
    count: int = Field(ge=1, le=100000)


@router.post("/insights/outcomes", dependencies=[feat("optimiser")])
def add_outcome(body: OutcomeIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    """Record results (a sale, a scan, a sign-up) credited to a piece of content, from a till, a CRM
    or a webhook. The optimiser learns from plays versus these."""
    out = dict(get_setting(db, "outcomes") or {})
    out[body.key] = int(out.get(body.key, 0)) + body.count
    set_setting(db, "outcomes", out)
    db.commit()
    return {"key": body.key, "total": out[body.key]}


@router.get("/insights/optimiser/{playlist_id}", dependencies=[feat("optimiser")])
def optimiser(playlist_id: int, days: int = Query(28, ge=1, le=365), floor: float = Query(5, ge=0, le=50), cap: float = Query(60, ge=10, le=100),
              actor: Actor = Depends(require("reports.read")), db: Session = Depends(get_db)):
    """Suggested airtime per item from plays and recorded results. A suggestion: apply it by editing
    the playlist or setting shares under advertiser rules."""
    pl = get_or_404(db, Playlist, playlist_id, "Playlist")
    since = datetime.now(timezone.utc) - timedelta(days=days)
    outcomes = get_setting(db, "outcomes") or {}
    arms = []
    for it in pl.items:
        ref = it.media_id if it.item_type == "media" else it.layout_id
        col = PlaybackEvent.media_id if it.item_type == "media" else PlaybackEvent.layout_id
        plays = db.scalar(select(func.count()).where(col == ref, PlaybackEvent.started_at >= since)) or 0
        key = f"{it.item_type}:{ref}"
        arms.append(insights.Arm(key, plays, min(plays, int(outcomes.get(key, 0))), floor, cap))
    res = insights.optimise(arms, seed=playlist_id)
    return {"playlist": pl.name, **res, "evidence": {a.key: {"plays": a.plays, "results": a.wins} for a in arms}}


# =================================================================== audience

class AudienceIn(BaseModel):
    bucket: datetime | None = None
    people: int = Field(ge=0, le=100000)
    near: int = Field(default=0, ge=0, le=100000)
    dwell_s: float = Field(default=0, ge=0, le=3600)


def _bucket(t: datetime) -> datetime:
    t = t.astimezone(timezone.utc)
    return t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0)


@router.post("/device/audience", dependencies=[feat("audience")])
def device_audience(body: AudienceIn, player: Player = Depends(current_device), db: Session = Depends(get_db)):
    """Counts from a sensor processed on the player. Counts only."""
    b = _bucket(body.bucket or datetime.now(timezone.utc))
    row = db.scalar(select(AudienceSample).where(AudienceSample.player_id == player.id, AudienceSample.bucket == b))
    if row:
        row.people, row.near, row.dwell_s = row.people + body.people, row.near + body.near, max(row.dwell_s, body.dwell_s)
    else:
        db.add(AudienceSample(player_id=player.id, bucket=b, people=body.people, near=body.near, dwell_s=body.dwell_s))
    db.commit()
    return {"ok": True}


@router.post("/audience/simulate", dependencies=[feat("audience")])
def simulate_audience(player_id: str, hours: int = Query(24, ge=1, le=24 * 31), actor: Actor = Depends(require("players.manage")),
                      db: Session = Depends(get_db)):
    """Fill in counts from the simulated sensor, to try reports and audience rules without hardware."""
    get_or_404(db, Player, player_id, "Player")
    sim = drivers.SimPeopleCounter()
    now = _bucket(datetime.now(timezone.utc))
    n = 0
    for i in range(hours * 4):
        b = now - timedelta(minutes=15 * i)
        if db.scalar(select(AudienceSample.id).where(AudienceSample.player_id == player_id, AudienceSample.bucket == b)):
            continue
        c = sim.count(b, seed=hash(player_id) % 1000)
        db.add(AudienceSample(player_id=player_id, bucket=b, people=c["people"], near=c["near"], dwell_s=c["dwell_s"], source="simulated"))
        n += 1
    db.commit()
    return {"added": n, "simulated": True}


@router.get("/audience/summary", dependencies=[feat("audience")])
def audience_summary(player_id: str | None = None, days: int = Query(7, ge=1, le=90), actor: Actor = Depends(require("reports.read")),
                     db: Session = Depends(get_db)):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    q = select(AudienceSample).where(AudienceSample.bucket >= since)
    if player_id:
        q = q.where(AudienceSample.player_id == player_id)
    rows = list(db.scalars(q))
    by_hour = [0] * 24
    for r in rows:
        by_hour[r.bucket.hour] += r.people
    total = sum(r.people for r in rows)
    return {"people": total, "by_hour_utc": by_hour, "busiest_hour_utc": max(range(24), key=lambda h: by_hour[h]) if total else None,
            "average_dwell_s": round(sum(r.dwell_s for r in rows) / len(rows), 1) if rows else None,
            "simulated": bool(rows) and all(r.source == "simulated" for r in rows), "samples": len(rows)}


# =================================================================== interactive

class PollIn(BaseModel):
    question: str = Field(min_length=3, max_length=300)
    options: list[str] = Field(min_length=2, max_length=8)


def _poll(db: Session, p: Poll, base: str = "") -> dict[str, Any]:
    counts = dict(db.execute(select(PollVote.option, func.count()).where(PollVote.poll_id == p.id).group_by(PollVote.option)).all())
    total = sum(counts.values())
    return {"id": p.id, "question": p.question, "open": p.open, "url": f"{base}/p/{p.token}", "total": total,
            "results": [{"option": o, "votes": counts.get(i, 0), "pct": round(counts.get(i, 0) * 100 / total) if total else 0} for i, o in enumerate(p.options)]}


@router.post("/polls", status_code=201, dependencies=[feat("interactive")])
def create_poll(body: PollIn, request: Request, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    p = Poll(question=body.question, options=[o.strip()[:80] for o in body.options], token=secrets.token_urlsafe(9))
    db.add(p)
    db.flush()
    audit(db, actor, "poll.create", "poll", p.id, body.model_dump())
    db.commit()
    return _poll(db, p, str(request.base_url).rstrip("/"))


@router.get("/polls", dependencies=[feat("interactive")])
def list_polls(request: Request, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return [_poll(db, p, str(request.base_url).rstrip("/")) for p in db.scalars(select(Poll).order_by(Poll.id.desc()))]


@router.post("/polls/{pid}/close", dependencies=[feat("interactive")])
def close_poll(pid: int, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    p = get_or_404(db, Poll, pid, "Poll")
    p.open = False
    db.commit()
    return _poll(db, p)


@public.get("/p/{tok}", response_class=HTMLResponse)
def poll_page(tok: str, db: Session = Depends(get_db)):
    import html
    if not features.is_on(db, "interactive"):
        raise HTTPException(404, "Not found")
    p = db.scalar(select(Poll).where(Poll.token == tok))
    if not p:
        raise HTTPException(404, "Not found")
    e = html.escape
    opts = "".join(f'<button name="option" value="{i}">{e(o)}</button>' for i, o in enumerate(p.options)) if p.open else "<p>This poll has closed.</p>"
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(p.question)}</title>
<style>body{{font:18px/1.4 system-ui,sans-serif;padding:20px;max-width:520px;margin:auto}}button{{display:block;width:100%;font:inherit;padding:14px;margin:10px 0;border-radius:10px;border:1px solid #1d4f7a;background:#fff}}</style></head>
<body><h1 style="font-size:22px">{e(p.question)}</h1><form method="post">{opts}</form></body></html>""", headers={"Cache-Control": "no-store"})


@public.post("/p/{tok}", response_class=HTMLResponse)
def poll_vote(tok: str, request: Request, response: Response, option: int = Form(...), db: Session = Depends(get_db)):
    if not features.is_on(db, "interactive"):
        raise HTTPException(404, "Not found")
    p = db.scalar(select(Poll).where(Poll.token == tok))
    if not p or not p.open or not (0 <= option < len(p.options)):
        raise HTTPException(404, "This poll isn't open")
    cookie = request.cookies.get("sm_voter") or secrets.token_urlsafe(16)
    voter = hashlib.sha256(f"{p.id}:{cookie}".encode()).hexdigest()  # one vote per browser; nobody identified
    existing = db.scalar(select(PollVote).where(PollVote.poll_id == p.id, PollVote.voter == voter))
    if existing:
        existing.option = option
    else:
        db.add(PollVote(poll_id=p.id, option=option, voter=voter))
    db.commit()
    hub.emit("poll.vote", {"poll_id": p.id})
    resp = HTMLResponse("<!doctype html><meta name=viewport content='width=device-width'><p style='font:20px system-ui;padding:20px'>Thanks! Watch the screen for the results.</p>")
    resp.set_cookie("sm_voter", cookie, max_age=86400 * 30, httponly=True, samesite="lax")
    return resp


@public.get("/p/{tok}/results.json")
def poll_results(tok: str, db: Session = Depends(get_db)):
    """For a layout data source or widget on screen (no sign-in; results only)."""
    if not features.is_on(db, "interactive"):
        raise HTTPException(404, "Not found")
    p = db.scalar(select(Poll).where(Poll.token == tok))
    if not p:
        raise HTTPException(404, "Not found")
    r = _poll(db, p)
    r.pop("url", None)
    return r


@router.get("/drivers")
def list_drivers(actor: Actor = Depends(require("players.read"))):
    return drivers.catalogue()


class CueIn(BaseModel):
    driver: Literal["SimDmx", "ArtNetDmx"] = "SimDmx"
    host: str | None = Field(default=None, max_length=100)
    universe: int = Field(default=0, ge=0, le=32767)
    channels: dict[int, int]
    name: str = "test"


@router.post("/venue-systems/cue", dependencies=[feat("venue_systems")])
def send_cue(body: CueIn, actor: Actor = Depends(require("display.control"))):
    """Send a lighting cue now (to test a rig). Art-Net goes out over UDP on this server's network."""
    if body.driver == "ArtNetDmx" and not actor.can("system.manage"):
        raise HTTPException(403, "Only an admin can send to real lighting equipment")  # it sends UDP to a host you name
    cfg = {"host": body.host} if body.driver == "ArtNetDmx" and body.host else {}
    drv = drivers.make(body.driver, **cfg)
    return drv.send(drivers.Cue(body.name, body.universe, {int(k): int(v) for k, v in body.channels.items()}))


class BuildingEventIn(BaseModel):
    event: str = Field(min_length=2, max_length=60)
    where: str = Field(default="", max_length=120)


@router.post("/venue-systems/building-event", dependencies=[feat("venue_systems")])
def building_event(body: BuildingEventIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    """A building system reports something (from its webhook or the simulator). If a switch condition
    is mapped to the event, it's turned on or off, and schedules using that condition follow."""
    mapping = (get_setting(db, "building_map") or {}).get(body.event)
    changed = None
    if mapping and mapping.get("condition_id"):
        c = db.get(Condition, int(mapping["condition_id"]))
        if c and c.kind == "switch":
            c.state = bool(mapping.get("state", True))
            changed = {"condition_id": c.id, "state": c.state}
            from .. import conditions as cond
            db.commit()
            cond.broadcast(db)
    hub.emit("building.event", {"event": body.event, "where": body.where, "condition": changed})
    db.commit()
    return {"event": body.event, "condition": changed}


@router.put("/venue-systems/building-map", dependencies=[feat("venue_systems")])
def building_map(body: dict[str, dict[str, Any]], actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    set_setting(db, "building_map", body)
    db.commit()
    return body


# =================================================================== staff

class RequestIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(default="", max_length=4000)
    site_id: int | None = None


def _req(r: ContentRequest) -> dict[str, Any]:
    return {"id": r.id, "kind": r.kind, "title": r.title, "body": r.body, "media_id": r.media_id, "site_id": r.site_id,
            "submitted_by": r.submitted_by, "status": r.status, "decided_by": r.decided_by, "note": r.note,
            "created_at": r.created_at.isoformat() if r.created_at else None}


@router.post("/requests", status_code=201, dependencies=[feat("staff")])
def create_request(body: RequestIn, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    r = ContentRequest(kind="request", title=body.title, body=body.body, site_id=body.site_id, submitted_by=actor.name)
    db.add(r)
    db.flush()
    hub.emit("request.created", {"id": r.id, "title": r.title, "by": actor.name})
    db.commit()
    return _req(r)


@router.get("/requests", dependencies=[feat("staff")])
def list_requests(status: str | None = None, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    q = select(ContentRequest).order_by(ContentRequest.id.desc())
    if status:
        q = q.where(ContentRequest.status == status)
    if not actor.can("content.approve"):
        q = q.where(ContentRequest.submitted_by == actor.name)  # staff see their own
    return [_req(r) for r in db.scalars(q.limit(500))]


class DecideIn(BaseModel):
    status: Literal["approved", "rejected", "done"]
    note: str | None = Field(default=None, max_length=1000)


@router.put("/requests/{rid}", dependencies=[feat("staff")])
def decide(rid: int, body: DecideIn, actor: Actor = Depends(require("content.approve")), db: Session = Depends(get_db)):
    r = get_or_404(db, ContentRequest, rid, "Request")
    r.status, r.note, r.decided_by, r.decided_at = body.status, body.note, actor.name, datetime.now(timezone.utc)
    if r.media_id and body.status in ("approved", "rejected"):
        m = db.get(MediaAsset, r.media_id)
        if m:
            m.approval_status = "approved" if body.status == "approved" else "rejected"
    audit(db, actor, f"request.{body.status}", "request", r.id, {"note": body.note})
    db.commit()
    if r.media_id:
        content_changed(db)
    return _req(r)


@router.post("/sites/{site_id}/photo-wall-link", dependencies=[feat("staff")])
def photo_wall_link(site_id: int, request: Request, actor: Actor = Depends(require("content.approve")), db: Session = Depends(get_db)):
    site = get_or_404(db, Site, site_id, "Site")
    tok = secrets.token_urlsafe(12)
    site.options = {**(site.options or {}), "photo_wall_token": token_hash(tok)}
    db.commit()
    return {"url": str(request.base_url).rstrip("/") + f"/share/{tok}"}


def _wall_site(db: Session, tok: str) -> Site:
    h = token_hash(tok)
    for s in db.scalars(select(Site)):
        if (s.options or {}).get("photo_wall_token") == h:
            return s
    raise HTTPException(404, "This link isn't valid any more")


@public.get("/share/{tok}", response_class=HTMLResponse)
def share_page(tok: str, db: Session = Depends(get_db)):
    import html
    if not features.is_on(db, "staff"):
        raise HTTPException(404, "Not found")
    s = _wall_site(db, tok)
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Share a photo</title>
<style>body{{font:18px/1.4 system-ui,sans-serif;padding:20px;max-width:520px;margin:auto}}input,button{{display:block;width:100%;font:inherit;margin:10px 0;padding:12px;box-sizing:border-box}}button{{background:#1d4f7a;color:#fff;border:0;border-radius:10px}}</style></head>
<body><h1 style="font-size:22px">Share a photo at {html.escape(s.name)}</h1><p>It appears on the screens once a member of staff has checked it.</p>
<form method="post" enctype="multipart/form-data"><input type="file" name="file" accept="image/jpeg,image/png" required><input name="name" placeholder="Your first name (optional)" maxlength="40"><button>Send photo</button></form></body></html>""",
                        headers={"Cache-Control": "no-store"})


@public.post("/share/{tok}", response_class=HTMLResponse)
async def share_submit(tok: str, file: UploadFile = File(...), name: str = Form("", max_length=40), db: Session = Depends(get_db)):
    from ..deps import Actor as _A
    from .media import ingest_file
    if not features.is_on(db, "staff"):
        raise HTTPException(404, "Not found")
    s = _wall_site(db, tok)
    if (file.content_type or "") not in ("image/jpeg", "image/png"):
        raise HTTPException(415, "Send a JPEG or PNG photo")
    data = await file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(413, "Photos can be up to 10 MB")
    with tempfile.NamedTemporaryFile(delete=False, suffix=Path(file.filename or "photo.jpg").suffix[:6]) as tmp:
        tmp.write(data)
    who = f"public: {name.strip()[:40] or 'anonymous'}"
    actor = _A("public", None, who, "viewer")
    asset, _ = ingest_file(db, actor, Path(tmp.name), file.filename or "photo.jpg", file.content_type, None, ["photo-wall"], True)
    asset.approval_status = "pending"  # always checked by staff first
    db.add(ContentRequest(kind="submission", title=f"Photo from {who[8:]}", media_id=asset.id, site_id=s.id, submitted_by=who))
    db.commit()
    hub.emit("request.created", {"kind": "submission", "site_id": s.id})
    return HTMLResponse("<!doctype html><meta name=viewport content='width=device-width'><p style='font:20px system-ui;padding:20px'>Thanks! Staff will check your photo before it goes on the screens.</p>")
