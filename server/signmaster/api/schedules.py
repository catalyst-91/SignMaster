"""Scheduling: CRUD, timeline lanes, conflict detection, copy, holidays and emergency overrides."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..events import hub
from ..manifest import content_changed, player_timezone, schedule_rule_dict, schedules_for_player
from ..models import Holiday, Layout, MediaAsset, Player, PlayerGroup, Playlist, Schedule, ScheduleTarget
from ..schedule_engine import Rule, find_conflicts, occurrences, resolve, to_local
from ..store import get_setting
from .common import get_or_404, ser_schedule

router = APIRouter(tags=["schedules"])
CONTENT_TYPES = {"playlist", "layout", "media", "blackout", "display_off"}


class ScheduleIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    content_type: str
    playlist_id: int | None = None
    layout_id: int | None = None
    media_id: int | None = None
    start_date: date
    end_date: date | None = None
    start_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end_time: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    days_of_week: str = "0123456"
    exclude_holidays: bool = False
    holidays_only: bool = False
    priority: int = Field(default=10, ge=0, le=1000)
    is_emergency: bool = False
    enabled: bool = True
    campaign_id: int | None = None
    color: str | None = None
    condition_id: int | None = None
    condition_negate: bool = False
    player_ids: list[str] = []
    group_ids: list[int] = []

    @field_validator("days_of_week")
    @classmethod
    def _days(cls, v: str) -> str:
        if not v or any(c not in "0123456" for c in v):
            raise ValueError("days_of_week must contain digits 0-6 (Mon=0)")
        return "".join(sorted(set(v)))

    @model_validator(mode="after")
    def _check(self):
        if self.content_type not in CONTENT_TYPES:
            raise ValueError(f"content_type must be one of {sorted(CONTENT_TYPES)}")
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("end_date is before start_date")
        if (self.start_time is None) != (self.end_time is None) and self.end_time is not None:
            raise ValueError("end_time requires start_time")
        if self.exclude_holidays and self.holidays_only:
            raise ValueError("exclude_holidays and holidays_only are mutually exclusive")
        return self


def _validate_refs(db: Session, body: ScheduleIn) -> None:
    ref = {"playlist": (Playlist, body.playlist_id), "layout": (Layout, body.layout_id),
           "media": (MediaAsset, body.media_id)}.get(body.content_type)
    if ref and (ref[1] is None or getattr(db.get(ref[0], ref[1]), "deleted_at", 1) is not None):
        raise HTTPException(422, f"{body.content_type} not found")
    if not body.player_ids and not body.group_ids:
        raise HTTPException(422, "Select at least one player or group")
    if body.condition_id is not None:
        from ..models import Condition
        if db.get(Condition, body.condition_id) is None:
            raise HTTPException(422, "Unknown condition")
        if body.is_emergency:
            raise HTTPException(422, "Emergency schedules can't depend on a condition")
    for pid in body.player_ids:
        if db.get(Player, pid) is None:
            raise HTTPException(422, f"Unknown player {pid}")
    for gid in body.group_ids:
        if db.get(PlayerGroup, gid) is None:
            raise HTTPException(422, f"Unknown group {gid}")


def _apply(s: Schedule, body: ScheduleIn) -> None:
    for k, v in body.model_dump(exclude={"player_ids", "group_ids"}).items():
        setattr(s, k, v)
    if s.condition_id is None:
        s.condition_negate = False
    if body.content_type != "playlist":
        s.playlist_id = None
    if body.content_type != "layout":
        s.layout_id = None
    if body.content_type != "media":
        s.media_id = None
    s.targets = [ScheduleTarget(player_id=p) for p in dict.fromkeys(body.player_ids)] + \
                [ScheduleTarget(group_id=g) for g in dict.fromkeys(body.group_ids)]


def _conflicts_for(db: Session, s: Schedule, days: int = 60) -> list[dict]:
    """Conflicts between ``s`` and other schedules on any player it reaches."""
    out = []
    holidays = set(db.scalars(select(Holiday.date)))
    affected = _affected_players(db, s)
    seen = set()
    start = max(s.start_date, date.today())
    end = start + timedelta(days=days)
    for p in affected:
        rules = [Rule.from_dict(schedule_rule_dict(x, spec)) for x, spec in schedules_for_player(db, p)]
        mine = [r for r in rules if r.id == s.id]
        if not mine:
            continue
        for c in find_conflicts(rules, start, end, holidays):
            if s.id in (c["a"], c["b"]):
                key = (min(c["a"], c["b"]), max(c["a"], c["b"]), p.id)
                if key not in seen:
                    seen.add(key)
                    other = c["b"] if c["a"] == s.id else c["a"]
                    o = db.get(Schedule, other)
                    out.append({**c, "player_id": p.id, "player_name": p.name, "other_id": other,
                                "other_name": o.name if o else None})
    return out


def _affected_players(db: Session, s: Schedule) -> list[Player]:
    from ..models import PlayerGroupMember
    ids = {t.player_id for t in s.targets if t.player_id}
    gids = [t.group_id for t in s.targets if t.group_id]
    if gids:
        ids |= set(db.scalars(select(PlayerGroupMember.player_id).where(PlayerGroupMember.group_id.in_(gids))))
    return [p for p in (db.get(Player, i) for i in ids) if p]


@router.get("/schedules")
def list_schedules(player_id: str | None = None, actor: Actor = Depends(require("schedules.read")),
                   db: Session = Depends(get_db)):
    if player_id:
        p = get_or_404(db, Player, player_id, "Player")
        return [ser_schedule(s) for s, _ in schedules_for_player(db, p)]
    return [ser_schedule(s) for s in db.scalars(select(Schedule).order_by(Schedule.priority.desc(), Schedule.id))]


@router.post("/schedules", status_code=201)
def create_schedule(body: ScheduleIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    if body.is_emergency and not actor.can("display.control"):
        raise HTTPException(403, "Not allowed to create emergency schedules")
    _validate_refs(db, body)
    s = Schedule(created_by=actor.user.id if actor.user else None)
    _apply(s, body)
    db.add(s)
    db.flush()
    conflicts = _conflicts_for(db, s)
    audit(db, actor, "schedule.create", "schedule", s.id, {"name": s.name, "type": s.content_type})
    db.commit()
    content_changed(db)
    hub.emit("schedule.changed", {"id": s.id, "action": "create"})
    if s.is_emergency:
        hub.emit("emergency.activated", {"schedule_id": s.id, "name": s.name})
    return {**ser_schedule(s), "conflicts": conflicts}


@router.get("/schedules/{sid}")
def get_schedule(sid: int, actor: Actor = Depends(require("schedules.read")), db: Session = Depends(get_db)):
    s = get_or_404(db, Schedule, sid, "Schedule")
    return {**ser_schedule(s), "conflicts": _conflicts_for(db, s)}


@router.put("/schedules/{sid}")
def update_schedule(sid: int, body: ScheduleIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    s = get_or_404(db, Schedule, sid, "Schedule")
    _validate_refs(db, body)
    from .extras import track as _track
    _track(db, "schedule", s.id, actor)
    _apply(s, body)
    db.flush()
    conflicts = _conflicts_for(db, s)
    audit(db, actor, "schedule.update", "schedule", s.id, {"name": s.name})
    _track(db, "schedule", s.id, actor)
    db.commit()
    content_changed(db)
    hub.emit("schedule.changed", {"id": s.id, "action": "update"})
    return {**ser_schedule(s), "conflicts": conflicts}


@router.delete("/schedules/{sid}")
def delete_schedule(sid: int, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    s = get_or_404(db, Schedule, sid, "Schedule")
    was_emergency = s.is_emergency
    audit(db, actor, "schedule.delete", "schedule", sid, {"name": s.name})
    db.delete(s)
    db.commit()
    content_changed(db)
    hub.emit("schedule.changed", {"id": sid, "action": "delete"})
    if was_emergency:
        hub.emit("emergency.cleared", {"schedule_id": sid})
    return {"ok": True}


class CopyIn(BaseModel):
    from_player_id: str
    to_player_ids: list[str] = Field(min_length=1)
    mode: str = Field(default="share", pattern="^(share|clone)$")


@router.post("/schedules/copy")
def copy_schedules(body: CopyIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    """Copy a player's direct schedules to other players. ``share`` adds the targets to the existing
    schedules (edits affect all); ``clone`` creates independent copies per target player."""
    src_ids = list(db.scalars(select(ScheduleTarget.schedule_id).where(ScheduleTarget.player_id == body.from_player_id)))
    n = 0
    for sid in src_ids:
        s = db.get(Schedule, sid)
        for tid in body.to_player_ids:
            get_or_404(db, Player, tid, "Player")
            if body.mode == "share":
                if not any(t.player_id == tid for t in s.targets):
                    s.targets.append(ScheduleTarget(player_id=tid))
                    n += 1
            else:
                c = Schedule(name=s.name, content_type=s.content_type, playlist_id=s.playlist_id, layout_id=s.layout_id,
                             media_id=s.media_id, start_date=s.start_date, end_date=s.end_date, start_time=s.start_time,
                             end_time=s.end_time, days_of_week=s.days_of_week, exclude_holidays=s.exclude_holidays,
                             holidays_only=s.holidays_only, priority=s.priority, is_emergency=s.is_emergency,
                             enabled=s.enabled, campaign_id=s.campaign_id, color=s.color,
                             created_by=actor.user.id if actor.user else None)
                c.targets = [ScheduleTarget(player_id=tid)]
                db.add(c)
                n += 1
    audit(db, actor, "schedule.copy", "player", body.from_player_id, body.model_dump())
    db.commit()
    content_changed(db)
    return {"copied": n}


@router.get("/schedule-timeline")
def timeline(start: date, end: date, player_ids: str | None = None,
             actor: Actor = Depends(require("schedules.read")), db: Session = Depends(get_db)):
    """Per-player lanes of concrete occurrences between ``start`` and ``end`` (inclusive, local time),
    including which occurrence actually wins at each moment (``segments``)."""
    if (end - start).days > 62:
        raise HTTPException(422, "Range limited to 62 days")
    holidays = set(db.scalars(select(Holiday.date)))
    stmt = select(Player).where(Player.revoked_at.is_(None)).order_by(Player.name)
    players = [p for p in db.scalars(stmt) if actor.can_site(p.site_id)]
    if player_ids:
        wanted = set(player_ids.split(","))
        players = [p for p in players if p.id in wanted]
    lanes = []
    for p in players:
        pairs = schedules_for_player(db, p)
        rules = [Rule.from_dict(schedule_rule_dict(s, spec)) for s, spec in pairs]
        names = {s.id: s for s, _ in pairs}
        occ = []
        for r in rules:
            for a, b in occurrences(r, start, end, holidays):
                s = names[r.id]
                occ.append({"schedule_id": r.id, "name": s.name, "content_type": s.content_type, "from": a.isoformat(),
                            "to": b.isoformat(), "priority": s.priority, "is_emergency": s.is_emergency,
                            "color": s.color, "via_group": r.specificity == 1, "condition_id": r.condition_id})
        # winning segments sampled at boundaries
        bounds = sorted({datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())}
                        | {datetime.fromisoformat(o["from"]) for o in occ} | {datetime.fromisoformat(o["to"]) for o in occ})
        segs = []
        for a, b in zip(bounds, bounds[1:]):
            if a < datetime.combine(start, datetime.min.time()) or b <= a:
                continue
            res = resolve(rules, a, holidays, fallback_playlist_id=p.default_playlist_id)
            seg = {"from": a.isoformat(), "to": b.isoformat(), **res.as_dict()}
            if segs and all(segs[-1][k] == seg[k] for k in ("state", "source", "content_type", "content_id", "schedule_id")):
                segs[-1]["to"] = seg["to"]
            else:
                segs.append(seg)
        lanes.append({"player_id": p.id, "player_name": p.name, "timezone": player_timezone(db, p),
                      "occurrences": occ, "segments": segs})
    return {"start": start.isoformat(), "end": end.isoformat(), "lanes": lanes}


@router.get("/schedule-conflicts")
def all_conflicts(days: int = 30, actor: Actor = Depends(require("schedules.read")), db: Session = Depends(get_db)):
    holidays = set(db.scalars(select(Holiday.date)))
    out = []
    for p in db.scalars(select(Player).where(Player.revoked_at.is_(None))):
        pairs = schedules_for_player(db, p)
        rules = [Rule.from_dict(schedule_rule_dict(s, spec)) for s, spec in pairs]
        for c in find_conflicts(rules, date.today(), date.today() + timedelta(days=days), holidays):
            out.append({**c, "player_id": p.id, "player_name": p.name})
    return out


# ------------------------------------------------------------- emergency
class EmergencyIn(BaseModel):
    name: str = "Emergency announcement"
    content_type: str = Field(pattern="^(playlist|layout|media|blackout)$")
    playlist_id: int | None = None
    layout_id: int | None = None
    media_id: int | None = None
    player_ids: list[str] = []
    group_ids: list[int] = []
    all_players: bool = False
    duration_minutes: int | None = Field(default=None, ge=1, le=60 * 24 * 7)


@router.post("/emergency", status_code=201)
def activate_emergency(body: EmergencyIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    """Create an emergency override that pre-empts all schedules and manual blackouts."""
    tz = get_setting(db, "default_timezone")
    now_local = to_local(datetime.now(timezone.utc), tz)
    end_local = now_local + timedelta(minutes=body.duration_minutes) if body.duration_minutes else None
    pids = body.player_ids
    if body.all_players:
        pids = list(db.scalars(select(Player.id).where(Player.revoked_at.is_(None))))
    sched = ScheduleIn(name=body.name, content_type=body.content_type, playlist_id=body.playlist_id,
                       layout_id=body.layout_id, media_id=body.media_id, start_date=now_local.date(),
                       end_date=end_local.date() if end_local else None,
                       start_time=now_local.strftime("%H:%M") if end_local else None,
                       end_time=end_local.strftime("%H:%M") if end_local else None,
                       priority=1000, is_emergency=True, player_ids=pids, group_ids=body.group_ids, color="#ff3b30")
    if end_local and end_local.date() != now_local.date():
        # multi-day: all-day windows bounded by dates (simplification documented in admin manual)
        sched.start_time = sched.end_time = None
    return create_schedule(sched, actor, db)


@router.delete("/emergency")
def clear_emergencies(actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    ids = list(db.scalars(select(Schedule.id).where(Schedule.is_emergency.is_(True))))
    db.execute(delete(Schedule).where(Schedule.id.in_(ids)))
    audit(db, actor, "emergency.clear", "schedule", None, {"ids": ids})
    db.commit()
    content_changed(db)
    hub.emit("emergency.cleared", {"schedule_ids": ids})
    return {"cleared": len(ids)}


# ---------------------------------------------------------------- holidays
class HolidayIn(BaseModel):
    date: date
    name: str = Field(min_length=1, max_length=200)
    region: str | None = None


@router.get("/holidays")
def list_holidays(year: int | None = None, actor: Actor = Depends(require("schedules.read")), db: Session = Depends(get_db)):
    region = get_setting(db, "holiday_region")
    stmt = select(Holiday).where(Holiday.region == region).order_by(Holiday.date)
    rows = db.scalars(stmt)
    return [{"id": h.id, "date": h.date.isoformat(), "name": h.name, "region": h.region} for h in rows
            if year is None or h.date.year == year]


@router.post("/holidays", status_code=201)
def add_holiday(body: HolidayIn, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    h = Holiday(date=body.date, name=body.name, region=body.region or get_setting(db, "holiday_region"))
    db.add(h)
    db.commit()
    content_changed(db)
    return {"id": h.id, "date": h.date.isoformat(), "name": h.name, "region": h.region}


@router.delete("/holidays/{hid}")
def delete_holiday(hid: int, actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    h = get_or_404(db, Holiday, hid, "Holiday")
    db.delete(h)
    db.commit()
    content_changed(db)
    return {"ok": True}


@router.post("/holidays/seed")
def seed(actor: Actor = Depends(require("schedules.write")), db: Session = Depends(get_db)):
    from ..jobs import seed_holidays
    y = date.today().year
    n = seed_holidays(db, get_setting(db, "holiday_region"), [y, y + 1])
    content_changed(db)
    return {"added": n}
