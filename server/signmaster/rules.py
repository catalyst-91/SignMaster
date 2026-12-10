"""Scheduling rules (pure functions, no database): advertiser separation, share of voice, content
dependencies, reservation capacity, place-and-time content rules, dayparts, and the plain-language
schedule parser.

Content carries rule metadata (see content_meta in rules_data.py):
    advertiser   "Acme"            who paid for it
    category     "soft drinks"     competing advertisers share a category
    share        25                promised share of airtime in %, per loop (share of voice)
    after        "media:12"        only play straight after this item (a two-part ad)
    requires     ["data:3"]        only play while this data source is fresh
    flags        ["alcohol"]       restricted content (alcohol, gambling, age18, political)
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable

RESTRICTED = ("alcohol", "gambling", "age18", "political", "tobacco")


@dataclass
class Slot:
    key: str                      # "media:5" / "layout:3"
    duration_ms: int = 10000
    advertiser: str | None = None
    category: str | None = None
    share: float | None = None    # % of loop airtime promised
    after: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


# ------------------------------------------------------------------ separation

def conflicts(a: Slot, b: Slot) -> bool:
    """Two items shouldn't play back to back: same advertiser, or competitors (same category)."""
    if a.after == b.key or b.after == a.key:
        return False  # a two-part ad is meant to be adjacent
    if a.advertiser and a.advertiser == b.advertiser:
        return True
    return bool(a.category and a.category == b.category)


def separate(slots: list[Slot], gap: int = 1) -> tuple[list[Slot], list[str]]:
    """Reorder so no two conflicting items are within `gap` positions of each other, looping (the
    last item is followed by the first). Keeps the original order wherever it can (stable greedy),
    and keeps "after" pairs together. Returns the order and warnings for what couldn't be met."""
    if len(slots) < 2 or gap < 1:
        return list(slots), []
    units = _units(slots)
    out: list[list[Slot]] = []
    pending = list(units)
    warnings: list[str] = []

    def ok(unit: list[Slot], placed: list[list[Slot]], wrap: list[list[Slot]] | None = None) -> bool:
        flat = [s for u in placed for s in u]
        recent = flat[-gap:] if gap else []
        head = unit[0]
        if any(conflicts(head, r) for r in recent):
            return False
        if wrap is not None:  # last unit must also fit before the start of the loop
            start = [s for u in wrap for s in u][:gap]
            if any(conflicts(unit[-1], s) for s in start):
                return False
        return True

    while pending:
        last = len(pending) == 1
        pick = next((u for u in pending if ok(u, out, out if last or len(pending) == 1 else None)), None)
        if pick is None:
            pick = pending[0]
            warnings.append(f"{_label(pick[0])} can't be kept apart from a competitor in a loop this short")
        pending.remove(pick)
        out.append(pick)
    flat = [s for u in out for s in u]
    # check the wrap-around once more for the report
    n = len(flat)
    for i in range(n):
        for j in range(1, gap + 1):
            if n > gap and conflicts(flat[i], flat[(i + j) % n]) and (i + j) >= n:
                msg = f"{_label(flat[i])} and {_label(flat[(i + j) % n])} meet where the loop restarts"
                if msg not in warnings:
                    warnings.append(msg)
    return flat, warnings


def _units(slots: list[Slot]) -> list[list[Slot]]:
    """Group "after" pairs (and chains) into units that move together."""
    by_key = {s.key: s for s in slots}
    used: set[int] = set()
    units: list[list[Slot]] = []
    for i, s in enumerate(slots):
        if i in used:
            continue
        if s.after and s.after in by_key:
            continue  # placed with its predecessor
        unit = [s]
        used.add(i)
        cur = s
        while True:
            nxt = next((j for j, t in enumerate(slots) if j not in used and t.after == cur.key), None)
            if nxt is None:
                break
            used.add(nxt)
            cur = slots[nxt]
            unit.append(cur)
        units.append(unit)
    for i, s in enumerate(slots):  # orphans whose predecessor isn't in this playlist
        if i not in used:
            units.append([s])
    return units


def _label(s: Slot) -> str:
    return s.meta.get("name") or s.advertiser or s.key


# ------------------------------------------------------------------ share of voice

def share_of_voice(slots: list[Slot], loop_ms: int | None = None) -> tuple[list[Slot], dict[str, dict[str, float]], list[str]]:
    """Repeat items so each advertiser with a promised share gets it (by airtime), within one loop.

    Items without a share fill the rest. The loop is as short as possible while meeting every share to
    within a slot. Returns the expanded order, the achieved shares per advertiser, and warnings when
    the promises add up to more than 100%."""
    warnings: list[str] = []
    promised = {s.advertiser: s.share for s in slots if s.advertiser and s.share}
    total = sum(promised.values())
    if total > 100:
        warnings.append(f"Promised shares add up to {total:g}%, more than the whole loop")
    if not promised:
        return list(slots), _achieved(slots), warnings
    # Try loop sizes from short to long; keep the shortest whose worst miss is within 3 points,
    # else the one with the smallest worst miss.
    best: tuple[float, list[Slot]] | None = None
    for scale in range(1, 41):
        counts = {s.key: (0 if (s.advertiser and s.share) else scale) for s in slots}
        others_ms = sum(s.duration_ms * counts[s.key] for s in slots)
        free = max(1.0, 100 - min(total, 99.0))
        loop = others_ms * 100 / free if others_ms else float(loop_ms or sum(s.duration_ms for s in slots) * scale)
        for adv, pct in promised.items():
            items = [s for s in slots if s.advertiser == adv and s.share]
            each = sum(s.duration_ms for s in items)
            n = max(1, round(loop * pct / 100 / each)) if each else 0
            for s in items:
                counts[s.key] = n
        order = _spread(slots, counts)
        got = _achieved(order)
        err = max(abs(got.get(a, {}).get("share", 0) - p) for a, p in promised.items())
        if best is None or err < best[0] - 1e-9:
            best = (err, order)
        if err <= 3:
            break
    order = best[1] if best else list(slots)
    return order, _achieved(order), warnings


def _spread(slots: list[Slot], counts: dict[str, int]) -> list[Slot]:
    """Interleave repeats evenly with smooth weighted round-robin, so repeats aren't bunched."""
    total = sum(counts.values())
    live = [s for s in slots if counts.get(s.key, 0) > 0]
    cur = {s.key: 0 for s in live}
    out: list[Slot] = []
    for _ in range(total):
        for s in live:
            cur[s.key] += counts[s.key]
        pick = max(live, key=lambda s: (cur[s.key], -slots.index(s)))
        cur[pick.key] -= total
        out.append(pick)
    return out


def _achieved(order: Iterable[Slot]) -> dict[str, dict[str, float]]:
    order = list(order)
    total = sum(s.duration_ms for s in order) or 1
    out: dict[str, dict[str, float]] = {}
    for s in order:
        if not s.advertiser:
            continue
        a = out.setdefault(s.advertiser, {"ms": 0.0, "plays": 0.0, "share": 0.0, "promised": s.share or 0})
        a["ms"] += s.duration_ms
        a["plays"] += 1
    for a in out.values():
        a["share"] = round(a["ms"] * 100 / total, 1)
    return out


def arrange(slots: list[Slot], gap: int = 1) -> tuple[list[Slot], dict[str, Any]]:
    """Share of voice first (repeats), then separation over the expanded loop."""
    order, achieved, w1 = share_of_voice(slots)
    order, w2 = separate(order, gap)
    return order, {"achieved": _achieved(order), "warnings": w1 + w2}


# ------------------------------------------------------------------ dependencies

def dependencies_ok(slot: Slot, fresh: dict[str, bool], present: set[str]) -> tuple[bool, str | None]:
    """An item that requires a data source plays only while that source is fresh; one that must
    follow another plays only if that other item is in the loop."""
    for req in slot.meta.get("requires") or []:
        if req.startswith("data:") and not fresh.get(req, False):
            return False, f"waiting for {req} to update"
        if req.startswith(("media:", "layout:")) and req not in present:
            return False, f"needs {req}, which isn't in this playlist"
    if slot.after and slot.after not in present:
        return False, f"plays after {slot.after}, which isn't in this playlist"
    return True, None


# ------------------------------------------------------------------ reservations

@dataclass
class Reservation:
    id: int
    advertiser: str
    share: float                  # % of loop airtime
    start: date
    end: date
    player_ids: list[str]
    status: str = "confirmed"     # held|confirmed|cancelled


def capacity_problems(existing: list[Reservation], new: Reservation, limit: float = 100.0) -> list[str]:
    """Bookings can't promise more than the loop has, on any player on any day."""
    problems = []
    live = [r for r in existing if r.status != "cancelled" and r.id != new.id]
    d = new.start
    reported: set[str] = set()
    while d <= new.end:
        for pid in new.player_ids:
            used = sum(r.share for r in live if r.start <= d <= r.end and pid in r.player_ids)
            if used + new.share > limit and pid not in reported:
                problems.append(f"{pid}: {used:g}% already booked on {d.isoformat()}, so {new.share:g}% more would exceed {limit:g}%")
                reported.add(pid)
        d += timedelta(days=1)
    return problems


# ------------------------------------------------------------------ place and time content rules

def compliance_block(flags: Iterable[str], site_tags: Iterable[str], local: datetime, rules: list[dict[str, Any]]) -> str | None:
    """Return why content with these flags can't play here and now, or None.

    A rule: {"flags": ["alcohol"], "site_tags": ["near_school"], "hours": ["07:00", "17:00"], "days": "12345"}
    meaning: alcohol content is blocked at sites tagged near_school between 07:00 and 17:00 on weekdays.
    An empty site_tags list means every site; no hours means all day."""
    flags, site_tags = set(flags), set(site_tags)
    for r in rules:
        hit = flags & set(r.get("flags") or [])
        if not hit:
            continue
        if r.get("site_tags") and not (site_tags & set(r["site_tags"])):
            continue
        days = r.get("days")
        if days and str(local.isoweekday()) not in days:
            continue
        hrs = r.get("hours")
        if hrs:
            a, b = (time.fromisoformat(h) for h in hrs)
            t = local.time()
            inside = a <= t < b if a <= b else (t >= a or t < b)
            if not inside:
                continue
        return r.get("reason") or f"{', '.join(sorted(hit))} content isn't allowed here at this time"
    return None


# ------------------------------------------------------------------ dayparts

DEFAULT_DAYPARTS = {
    "breakfast": ("06:00", "11:00"), "morning": ("06:00", "12:00"), "lunch": ("11:00", "14:30"),
    "afternoon": ("12:00", "17:00"), "dinner": ("17:00", "21:30"), "evening": ("17:00", "23:00"),
    "late night": ("21:30", "02:00"), "overnight": ("00:00", "06:00"), "business hours": ("09:00", "17:00"),
}


# ------------------------------------------------------------------ plain-language parser

DAY_NAMES = {"monday": 1, "mon": 1, "tuesday": 2, "tue": 2, "tues": 2, "wednesday": 3, "wed": 3, "thursday": 4, "thu": 4,
             "thur": 4, "thurs": 4, "friday": 5, "fri": 5, "saturday": 6, "sat": 6, "sunday": 7, "sun": 7}
MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                          "september", "october", "november", "december"])}
MONTHS.update({m[:3]: v for m, v in list(MONTHS.items())})


def _time(s: str) -> str | None:
    s = s.strip().lower().replace(".", "")
    if s in ("noon", "midday"):
        return "12:00"
    if s == "midnight":
        return "00:00"
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", s)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return None
    return f"{h:02d}:{mi:02d}"


def _date(s: str, today: date) -> date | None:
    s = s.strip().lower().rstrip(".,")
    if s == "today":
        return today
    if s == "tomorrow":
        return today + timedelta(days=1)
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:\s+(\d{4}))?", s) or None
    if m and m.group(2) in MONTHS:
        y = int(m.group(3)) if m.group(3) else today.year
        d = date(y, MONTHS[m.group(2)], int(m.group(1)))
        return d if m.group(3) or d >= today else date(y + 1, d.month, d.day)
    m = re.fullmatch(r"([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", s)
    if m and m.group(1) in MONTHS:
        y = int(m.group(3)) if m.group(3) else today.year
        d = date(y, MONTHS[m.group(1)], int(m.group(2)))
        return d if m.group(3) or d >= today else date(y + 1, d.month, d.day)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?", s)  # day/month (Australian order)
    if m:
        y = int(m.group(3)) if m.group(3) else today.year
        if y < 100:
            y += 2000
        return date(y, int(m.group(2)), int(m.group(1)))
    return None


def parse_schedule(text: str, content_names: dict[str, str], target_names: dict[str, str], today: date,
                   dayparts: dict[str, tuple[str, str]] | None = None) -> dict[str, Any]:
    """Turn a sentence into a schedule proposal. Nothing is created: the result has a plain summary
    and a list of what wasn't understood, and must be confirmed before it's saved.

    "Show Summer Menu on Foyer screens weekdays 7am to 11am until 31 March"
    content_names / target_names map lowercase names to keys ("playlist:4", "group:2", "player:abc").
    """
    dayparts = {**DEFAULT_DAYPARTS, **(dayparts or {})}
    t = " " + re.sub(r"\s+", " ", text.strip()) + " "
    low = t.lower()
    out: dict[str, Any] = {"content": None, "targets": [], "days": None, "start_time": None, "end_time": None,
                           "start_date": None, "end_date": None, "priority": None, "unclear": []}

    def longest(names: dict[str, str], hay: str) -> list[tuple[str, str]]:
        found: list[tuple[str, str]] = []
        taken: list[tuple[int, int]] = []
        for name in sorted(names, key=len, reverse=True):
            for m in re.finditer(r"(?<![a-z0-9])" + re.escape(name) + r"(?![a-z0-9])", hay):
                if any(not (m.end() <= a or m.start() >= b) for a, b in taken):
                    continue
                taken.append((m.start(), m.end()))
                found.append((name, names[name]))
        return found

    # content: after show/play/run, before " on "/" in "/" at "
    m = re.search(r"\b(?:show|play|run|display|put)\s+(.+?)\s+(?:on|in|at|across)\s", low)
    seg = m.group(1) if m else low
    c = longest(content_names, seg)
    if c:
        out["content"] = c[0][1]
    else:
        out["unclear"].append("which content to show")
    # targets: after on/in/at
    m = re.search(r"\s(?:on|in|at|across)\s+(.+?)(?:\s(?:every|each|on weekdays|weekdays|weekends|from|between|until|till|starting|daily|at breakfast|at lunch|at dinner|during|mon|tue|wed|thu|fri|sat|sun)\b|$)", low)
    tseg = m.group(1) if m else ""
    if re.search(r"\b(all|every) (screens|players|displays)\b", low):
        out["targets"] = ["all"]
    else:
        tg = longest(target_names, tseg or low.replace(seg, " "))
        out["targets"] = [k for _, k in tg]
        if not tg:
            out["unclear"].append("which screens")
    # days
    if re.search(r"\bweekdays?\b|\bmonday to friday\b|\bmon-fri\b", low):
        out["days"] = "12345"
    elif re.search(r"\bweekends?\b", low):
        out["days"] = "67"
    elif re.search(r"\b(every day|daily|each day)\b", low):
        out["days"] = "1234567"
    else:
        rng = re.search(r"\b([a-z]+)\s*(?:to|-|through|until)\s*([a-z]+)\b", low)
        if rng and rng.group(1) in DAY_NAMES and rng.group(2) in DAY_NAMES:
            a, b = DAY_NAMES[rng.group(1)], DAY_NAMES[rng.group(2)]
            out["days"] = "".join(str(d) for d in (range(a, b + 1) if a <= b else list(range(a, 8)) + list(range(1, b + 1))))
        else:
            rest = low.replace(seg, " ")  # a day name inside the content's name doesn't count
            ds = sorted({DAY_NAMES[w] for w in re.findall(r"[a-z]+", rest) if w in DAY_NAMES})
            if ds:
                out["days"] = "".join(str(d) for d in ds)
    # times: "7am to 11am", "from 7:30 until 11", "between 9 and 5pm", dayparts
    tm = re.search(r"(?:from|between)?\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm)?|noon|midday|midnight)\s*(?:to|until|till|-|and)\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm)?|noon|midday|midnight)", low)
    if tm:
        a, b = tm.group(1).strip(), tm.group(2).strip()
        sfx = re.search(r"am|pm", b)
        if not re.search(r"am|pm", a) and sfx and a[:1].isdigit():
            # "9 to 5pm" is 9am; "11:30 to 2pm" is 11:30am; "1 to 3pm" is 1pm
            same, other = a + sfx.group(), a + ("am" if sfx.group() == "pm" else "pm")
            tb = _time(b)
            a = same if (_time(same) or "") < (tb or "") else other
        st, en = _time(a), _time(b)
        if st and en:
            out["start_time"], out["end_time"] = st, en
        else:
            out["unclear"].append("the times")
    else:
        for name in sorted(dayparts, key=len, reverse=True):
            if re.search(r"\b" + re.escape(name) + r"\b", low):
                out["start_time"], out["end_time"] = dayparts[name]
                out["daypart"] = name
                break
    # dates
    def first_date(pattern: str) -> date | None:
        for mm in re.finditer(pattern, low):
            d = _date(mm.group(1), today)
            if d:
                return d
        return None

    DATE = r"((?:\d{4}-\d{2}-\d{2})|(?:\d{1,2}(?:st|nd|rd|th)?\s+[a-z]+(?:\s+\d{4})?)|(?:[a-z]+\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?)|(?:\d{1,2}/\d{1,2}(?:/\d{2,4})?)|today|tomorrow)\b"
    d_end = first_date(r"\b(?:until|till|through|ending|to)\s+" + DATE)
    if d_end:
        out["end_date"] = d_end.isoformat()
    d_start = first_date(r"\b(?:from|starting|beginning|on)\s+" + DATE)
    if d_start:
        out["start_date"] = d_start.isoformat()
    if re.search(r"\b(urgent|priority|override|takeover|take over)\b", low):
        out["priority"] = "high"
    if out["start_date"] and out["end_date"] and out["end_date"] < out["start_date"]:
        out["unclear"].append("the end date is before the start date")
    out["summary"] = summarise(out, content_names, target_names)
    out["ok"] = not out["unclear"]
    return out


def summarise(p: dict[str, Any], content_names: dict[str, str], target_names: dict[str, str]) -> str:
    rev_c = {v: k for k, v in content_names.items()}
    rev_t = {v: k for k, v in target_names.items()}
    days = {"12345": "on weekdays", "67": "at weekends", "1234567": "every day"}.get(p.get("days") or "", None)
    if days is None and p.get("days"):
        names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        days = "on " + ", ".join(names[int(d) - 1] for d in p["days"])
    parts = [f"Show {rev_c.get(p['content'], '(content not recognised)')}"]
    tg = p.get("targets") or []
    parts.append("on every screen" if tg == ["all"] else f"on {', '.join(rev_t.get(x, x) for x in tg)}" if tg else "on (screens not recognised)")
    if days:
        parts.append(days)
    if p.get("start_time"):
        parts.append(f"from {p['start_time']} to {p['end_time']}")
    else:
        parts.append("all day")
    if p.get("start_date"):
        parts.append(f"starting {p['start_date']}")
    if p.get("end_date"):
        parts.append(f"until {p['end_date']}")
    if p.get("priority"):
        parts.append("at high priority")
    return " ".join(parts) + "."
