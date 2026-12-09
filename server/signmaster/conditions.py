"""Conditions: the true-or-false facts that switch conditional schedules on and off.

Kinds
-----
* ``weather``: a weather data source, tested for rain, snow, storms, clear or cloudy skies, or a
  temperature, wind, humidity or rain-chance threshold.
* ``data``: any data source, a value picked out by a path such as ``rows.0.stock``, compared
  with a number or text.
* ``switch``: turned on and off from the dashboard or by posting to a private link (a button,
  a till, a booking system, Home Assistant). Can turn itself off after a set time.
* ``sensor``: a reading posted to a private link (temperature, people count, a door contact),
  compared with a threshold. Can count as false once readings stop arriving.

Players never evaluate these themselves. The server works out each state, sends the states to
players with every heartbeat and straight away over the live connection when one changes, and
players keep the last states they were sent so conditional content keeps working offline.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .events import hub
from .models import Condition, DataSource

log = logging.getLogger("signmaster.conditions")

KINDS = ("weather", "data", "switch", "sensor")

# WMO weather interpretation codes, as Open-Meteo reports them.
_RAIN = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82}
_SNOW = {71, 73, 75, 77, 85, 86}
_STORM = {95, 96, 99}
_CLEAR = {0, 1}
_CLOUDY = {2, 3, 45, 48}

WEATHER_TESTS: dict[str, str] = {
    "rain": "It's raining", "snow": "It's snowing", "storm": "There's a thunderstorm", "clear": "The sky is clear",
    "cloudy": "It's cloudy or foggy", "temp_above": "Temperature is above", "temp_below": "Temperature is below",
    "feels_above": "Feels-like temperature is above", "feels_below": "Feels-like temperature is below",
    "wind_above": "Wind is stronger than", "humidity_above": "Humidity is above",
    "rain_chance_above": "Today's chance of rain is above",
}
NEEDS_NUMBER = {"temp_above", "temp_below", "feels_above", "feels_below", "wind_above", "humidity_above", "rain_chance_above"}
OPS = {"eq": "is", "ne": "is not", "gt": "is more than", "ge": "is at least", "lt": "is less than", "le": "is at most",
       "contains": "contains", "empty": "is empty", "not_empty": "has a value"}


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        f = float(str(v).strip().replace(",", "").lstrip("$£€"))
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def compare(actual: Any, op: str, expected: Any) -> bool:
    """Compare as numbers when both sides are numbers, otherwise as text (ignoring case)."""
    if op == "empty":
        return actual is None or str(actual).strip() == ""
    if op == "not_empty":
        return not (actual is None or str(actual).strip() == "")
    if actual is None:
        return False
    a, e = _num(actual), _num(expected)
    if a is not None and e is not None:
        return {"eq": a == e, "ne": a != e, "gt": a > e, "ge": a >= e, "lt": a < e, "le": a <= e,
                "contains": str(expected).lower() in str(actual).lower()}.get(op, False)
    sa, se = str(actual).strip().lower(), str(expected if expected is not None else "").strip().lower()
    if isinstance(actual, bool):
        sa = "true" if actual else "false"
    return {"eq": sa == se, "ne": sa != se, "contains": se in sa, "gt": sa > se, "ge": sa >= se, "lt": sa < se,
            "le": sa <= se}.get(op, False)


def pick(data: Any, path: str) -> Any:
    """Follow a dotted path (``rows.0.price``, ``current.temp``) through dicts and lists. A list of
    rows also accepts a column name directly, which reads the first row."""
    cur = data
    for part in [p for p in str(path or "").split(".") if p != ""]:
        if isinstance(cur, list):
            if part.lstrip("-").isdigit():
                i = int(part)
                if -len(cur) <= i < len(cur):
                    cur = cur[i]
                    continue
                return None
            cur = cur[0] if cur and isinstance(cur[0], dict) else None
        if isinstance(cur, dict):
            if part in cur:
                cur = cur[part]
                continue
            low = {str(k).lower(): k for k in cur}
            if part.lower() in low:
                cur = cur[low[part.lower()]]
                continue
        return None
    return cur


def paths(data: Any, prefix: str = "", depth: int = 0, out: list[tuple[str, Any]] | None = None) -> list[tuple[str, Any]]:
    """Paths to plain values in a data source's data, with a sample of each, for the dashboard."""
    out = [] if out is None else out
    if depth > 4:
        return out
    items = list(data.items()) if isinstance(data, dict) else list(enumerate(data[:3])) if isinstance(data, list) else []
    for k, v in items:
        if len(out) >= 150:
            break
        if isinstance(v, (dict, list)):
            paths(v, f"{prefix}{k}.", depth + 1, out)
        else:
            out.append((f"{prefix}{k}", v))
    return out


def describe_value(v: Any) -> str:
    s = "" if v is None else str(v)
    return s if len(s) <= 120 else s[:117] + "..."


def _weather(cfg: dict[str, Any], data: Any) -> tuple[bool, str]:
    cur = (data or {}).get("current") or {}
    test = cfg.get("test", "rain")
    code = cur.get("code")
    target = _num(cfg.get("value"))
    summary = cur.get("summary") or ""
    temp = cur.get("temp")
    unit = "°F" if (data or {}).get("units") == "imperial" else "°C"
    seen = ", ".join(x for x in (summary, f"{temp}{unit}" if temp is not None else "") if x)
    if test in ("rain", "snow", "storm", "clear", "cloudy"):
        if code is None:
            raise ValueError("The weather source has no current conditions yet")
        group = {"rain": _RAIN | _STORM, "snow": _SNOW, "storm": _STORM, "clear": _CLEAR, "cloudy": _CLOUDY}[test]
        return int(code) in group, seen
    if target is None:
        raise ValueError("Enter a number to compare with")
    if test == "rain_chance_above":
        days = (data or {}).get("daily") or []
        chance = days[0].get("precip_prob") if days else None
        if chance is None:
            raise ValueError("The weather source has no rain forecast yet")
        return float(chance) > target, f"{chance}% chance of rain today"
    field = {"temp_above": "temp", "temp_below": "temp", "feels_above": "feels_like", "feels_below": "feels_like",
             "wind_above": "wind", "humidity_above": "humidity"}[test]
    v = _num(cur.get(field))
    if v is None:
        raise ValueError("The weather source has no current reading yet")
    shown = {"wind": f"wind {v}", "humidity": f"humidity {v}%"}.get(field, f"{v}{unit}")
    return (v < target) if test.endswith("_below") else (v > target), (summary + ", " if summary else "") + shown


def evaluate(db: Session, c: Condition, now: datetime) -> tuple[bool | None, str | None, str | None]:
    """(state, what was seen, error). A state of None means unknown: keep the previous one."""
    cfg = c.config or {}
    if c.kind == "switch":
        if c.state and c.on_until and now >= c.on_until:
            return False, "Turned off automatically", None
        return (bool(c.state) if c.state is not None else False), c.value, None
    if c.kind == "sensor":
        stale = int(cfg.get("stale_minutes") or 0)
        if c.reading_at is None:
            return False, None, "No reading yet"
        if stale and now - c.reading_at > timedelta(minutes=stale):
            return False, c.value, f"No reading for {stale} minutes"
        return compare(c.value, cfg.get("op", "gt"), cfg.get("value")), c.value, None
    ds = db.get(DataSource, cfg.get("datasource_id")) if cfg.get("datasource_id") else None
    if ds is None:
        return None, None, "The data source was deleted"
    if ds.cached_data is None:
        return None, None, ds.last_error or "The data source hasn't loaded yet"
    try:
        if c.kind == "weather":
            state, seen = _weather(cfg, ds.cached_data)
            return state, seen, None
        v = pick(ds.cached_data, cfg.get("path", ""))
        return compare(v, cfg.get("op", "eq"), cfg.get("value")), describe_value(v), None
    except (ValueError, TypeError, KeyError) as exc:
        return None, None, str(exc)[:300]


def states(db: Session) -> dict[str, bool]:
    """Every known state, as players receive it."""
    return {str(c.id): bool(c.state) for c in db.scalars(select(Condition)) if c.state is not None}


def broadcast(db: Session) -> None:
    msg = {"type": "conditions", "states": states(db)}
    for pid in list(hub.players):
        hub.notify_player(pid, msg)
    hub.notify_dashboards({"type": "conditions"})


def _record(c: Condition, state: bool | None, seen: str | None, error: str | None, now: datetime, why: str) -> bool:
    """Store a fresh evaluation; returns True when the state changed."""
    c.error = error
    if seen is not None:
        c.value = describe_value(seen)[:300]
    if state is None or state == c.state:
        return False
    c.state = state
    c.changed_at = now
    if not state:
        c.on_until = None
    c.history = ([{"at": now.isoformat(), "state": state, "value": c.value, "why": why}] + list(c.history or []))[:20]
    hub.emit("condition.changed", {"condition_id": c.id, "name": c.name, "state": state})
    return True


def refresh(db: Session, c: Condition, now: datetime | None = None, why: str = "checked") -> bool:
    now = now or datetime.now(timezone.utc)
    state, seen, error = evaluate(db, c, now)
    return _record(c, state, seen, error, now, why)


def tick(db: Session, now: datetime | None = None) -> int:
    """Re-check every condition (data sources have just refreshed). Sends states when any changed."""
    now = now or datetime.now(timezone.utc)
    changed = 0
    for c in db.scalars(select(Condition)).all():
        try:
            changed += refresh(db, c, now)
        except Exception:
            log.exception("condition %s failed", c.id)
    db.commit()
    if changed:
        broadcast(db)
    return changed


def set_switch(db: Session, c: Condition, state: bool | str, minutes: float | None, now: datetime, why: str) -> None:
    if state == "toggle":
        state = not bool(c.state)
    state = bool(state)
    mins = minutes if minutes is not None else (c.config or {}).get("auto_off_minutes")
    c.on_until = now + timedelta(minutes=float(mins)) if state and mins else None
    c.value = "On" if state else "Off"
    if c.state is None:
        c.state = not state  # so the first change is recorded
    _record(c, state, None, None, now, why)


def set_reading(db: Session, c: Condition, value: Any, now: datetime, why: str) -> None:
    c.reading_at = now
    c.value = describe_value(value)[:300]
    state, seen, error = evaluate(db, c, now)
    _record(c, state, seen, error, now, why)
