"""Schedule resolution engine.

This module defines the canonical semantics of SIGNMASTER schedules. The
player runtime (``player/src/schedule.ts``) implements the *same* rules so
players can resolve their schedule offline; both implementations are tested
against the shared vectors in ``protocol/test-vectors/schedule.json``.

Rules
-----
* A schedule is valid on a calendar day ``d`` when
  ``start_date <= d <= end_date`` (end optional), ``weekday(d)`` (Mon=0) is in
  ``days`` and holiday rules pass (``exclude_holidays`` skips holidays,
  ``holidays_only`` runs only on holidays).
* Without times the schedule covers the whole day.
* ``start_time < end_time`` covers ``[start, end)`` on a valid day.
* ``start_time >= end_time`` is an overnight window: ``[start, 24:00)`` on a
  valid day ``d`` and ``[00:00, end)`` on ``d+1`` (the occurrence belongs to
  the day it started). ``start == end`` means a full 24h window.
* A schedule with a ``condition`` (``{"id": N, "negate": bool}``) is active only while that
  condition's last known state is true (false with ``negate``). A condition whose state is not
  known yet keeps the schedule inactive either way, so conditional content never shows by accident.
* Winner among active schedules: emergency first, then higher ``priority``,
  then higher specificity (player-targeted=2 beats group-targeted=1), then
  most recently created (higher ``seq``).
* Precedence of the final display state: active emergency schedule >
  manual override (until expiry) > winning schedule > fallback playlist > idle.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable
from zoneinfo import ZoneInfo

ACTIVE, BLACKOUT, DISPLAY_OFF = "ACTIVE", "BLACKOUT", "DISPLAY_OFF"
STATE_FOR_TYPE = {"blackout": BLACKOUT, "display_off": DISPLAY_OFF}


def _parse_date(v: Any) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v))


def _parse_time(v: Any) -> time | None:
    if v is None or v == "":
        return None
    if isinstance(v, time):
        return v
    h, m = str(v).split(":")[:2]
    return time(int(h), int(m))


@dataclass
class Rule:
    id: Any
    content_type: str
    content_id: Any = None
    start_date: date | None = None
    end_date: date | None = None
    start_time: time | None = None
    end_time: time | None = None
    days: frozenset[int] = frozenset(range(7))
    exclude_holidays: bool = False
    holidays_only: bool = False
    priority: int = 10
    is_emergency: bool = False
    specificity: int = 2
    seq: int = 0
    condition_id: Any = None
    condition_negate: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Rule":
        days = d.get("days", "0123456")
        if isinstance(days, str):
            days_set = frozenset(int(c) for c in days if c.isdigit())
        else:
            days_set = frozenset(int(x) for x in days)
        return cls(
            id=d.get("id"),
            content_type=d["content_type"],
            content_id=d.get("content_id"),
            start_date=_parse_date(d.get("start_date")),
            end_date=_parse_date(d.get("end_date")),
            start_time=_parse_time(d.get("start_time")),
            end_time=_parse_time(d.get("end_time")),
            days=days_set,
            exclude_holidays=bool(d.get("exclude_holidays")),
            holidays_only=bool(d.get("holidays_only")),
            priority=int(d.get("priority", 10)),
            is_emergency=bool(d.get("is_emergency")),
            specificity=int(d.get("specificity", 2)),
            seq=int(d.get("seq", 0)),
            condition_id=(d.get("condition") or {}).get("id"),
            condition_negate=bool((d.get("condition") or {}).get("negate")),
        )

    # ------------------------------------------------------------------
    def valid_on(self, d: date, holidays: set[date]) -> bool:
        if self.start_date and d < self.start_date:
            return False
        if self.end_date and d > self.end_date:
            return False
        if d.weekday() not in self.days:
            return False
        is_hol = d in holidays
        if self.exclude_holidays and is_hol:
            return False
        if self.holidays_only and not is_hol:
            return False
        return True

    def active_at(self, local: datetime, holidays: set[date]) -> bool:
        d, t = local.date(), local.time().replace(tzinfo=None)
        st, et = self.start_time, self.end_time
        if st is None and et is None:
            return self.valid_on(d, holidays)
        st = st or time(0, 0)
        if et is None:  # open-ended to midnight
            return t >= st and self.valid_on(d, holidays)
        if st < et:
            return st <= t < et and self.valid_on(d, holidays)
        # overnight (or 24h when equal)
        if t >= st:
            return self.valid_on(d, holidays)
        if t < et:
            return self.valid_on(d - timedelta(days=1), holidays)
        return False

    def condition_met(self, conditions: dict[str, bool] | None) -> bool:
        if self.condition_id is None:
            return True
        state = (conditions or {}).get(str(self.condition_id))
        if state is None:
            return False
        return bool(state) != self.condition_negate

    def sort_key(self) -> tuple:
        return (1 if self.is_emergency else 0, self.priority, self.specificity, self.seq)


@dataclass
class Resolution:
    state: str
    source: str  # emergency|manual|schedule|fallback|idle
    content_type: str | None = None
    content_id: Any = None
    schedule_id: Any = None

    def as_dict(self) -> dict[str, Any]:
        return {"state": self.state, "source": self.source, "content_type": self.content_type,
                "content_id": self.content_id, "schedule_id": self.schedule_id}


def winning_rule(rules: Iterable[Rule], local: datetime, holidays: set[date],
                 conditions: dict[str, bool] | None = None) -> Rule | None:
    active = [r for r in rules if r.active_at(local, holidays) and r.condition_met(conditions)]
    if not active:
        return None
    return max(active, key=Rule.sort_key)


def resolve(rules: Iterable[Rule], local: datetime, holidays: set[date] | None = None, *,
            manual_state: str | None = None, manual_until: datetime | None = None,
            fallback_playlist_id: Any = None, conditions: dict[str, bool] | None = None,
            takeover: dict[str, Any] | None = None) -> Resolution:
    """Resolve what a player should display at ``local`` (a naive local datetime).

    ``takeover`` is "show this now" content ({"type", "id"}) that the caller has already checked is
    still within its time; it beats everything except emergency schedules."""
    holidays = holidays or set()
    rules = list(rules)
    win = winning_rule(rules, local, holidays, conditions)
    if win is not None and win.is_emergency:
        return _from_rule(win, "emergency")
    if takeover and takeover.get("type") in ("playlist", "layout", "media") and takeover.get("id") is not None:
        return Resolution(ACTIVE, "takeover", takeover["type"], takeover["id"])
    if manual_state and (manual_until is None or local < manual_until):
        if manual_state in (BLACKOUT, DISPLAY_OFF):
            return Resolution(manual_state, "manual")
        if manual_state == ACTIVE and win is not None and win.content_type in STATE_FOR_TYPE:
            # manual "force on" overrides scheduled blackout -> show fallback/idle content
            win = winning_rule([r for r in rules if r.content_type not in STATE_FOR_TYPE], local, holidays, conditions)
    if win is not None:
        return _from_rule(win, "schedule")
    if fallback_playlist_id is not None:
        return Resolution(ACTIVE, "fallback", "playlist", fallback_playlist_id)
    return Resolution(ACTIVE, "idle")


def _from_rule(rule: Rule, source: str) -> Resolution:
    state = STATE_FOR_TYPE.get(rule.content_type, ACTIVE)
    if state != ACTIVE:
        return Resolution(state, source, schedule_id=rule.id)
    return Resolution(ACTIVE, source, rule.content_type, rule.content_id, rule.id)


def to_local(instant: datetime, tz: str) -> datetime:
    """Convert an aware instant to a naive local wall-clock datetime in ``tz``."""
    return instant.astimezone(ZoneInfo(tz)).replace(tzinfo=None)


# --------------------------------------------------------------------------
# Timeline expansion & conflict detection (used by the dashboard)
# --------------------------------------------------------------------------
def occurrences(rule: Rule, start: date, end: date, holidays: set[date]) -> list[tuple[datetime, datetime]]:
    """Concrete [from, to) local windows of ``rule`` for days in ``[start, end]``."""
    out: list[tuple[datetime, datetime]] = []
    d = start - timedelta(days=1)  # include overnight spill from previous day
    while d <= end:
        if rule.valid_on(d, holidays):
            st = rule.start_time or time(0, 0)
            begin = datetime.combine(d, st)
            if rule.start_time is None and rule.end_time is None:
                finish = datetime.combine(d + timedelta(days=1), time(0, 0))
            elif rule.end_time is None:
                finish = datetime.combine(d + timedelta(days=1), time(0, 0))
            elif st < rule.end_time:
                finish = datetime.combine(d, rule.end_time)
            else:
                finish = datetime.combine(d + timedelta(days=1), rule.end_time)
            window_start = datetime.combine(start, time(0, 0))
            window_end = datetime.combine(end + timedelta(days=1), time(0, 0))
            if finish > window_start and begin < window_end:
                out.append((begin, finish))
        d += timedelta(days=1)
    return out


def find_conflicts(rules: list[Rule], start: date, end: date, holidays: set[date]) -> list[dict[str, Any]]:
    """Pairs of schedules overlapping in time with equal emergency flag, priority and specificity
    (i.e. where the winner is decided only by creation order)."""
    conflicts = []
    occ = {id(r): occurrences(r, start, end, holidays) for r in rules}
    for i, a in enumerate(rules):
        for b in rules[i + 1:]:
            if (a.is_emergency, a.priority, a.specificity) != (b.is_emergency, b.priority, b.specificity):
                continue
            for a0, a1 in occ[id(a)]:
                hit = next(((b0, b1) for b0, b1 in occ[id(b)] if a0 < b1 and b0 < a1), None)
                if hit:
                    conflicts.append({"a": a.id, "b": b.id, "from": max(a0, hit[0]).isoformat(),
                                      "to": min(a1, hit[1]).isoformat()})
                    break
    return conflicts
