"""Glue between the optional features and the rest of the server: content rule metadata, what goes
into each player's manifest when a feature is on, hot-swap spares, and outage grouping for alerts.

Every hook is a no-op while its feature is off, so turning nothing on changes no manifest.

Offline behaviour (players keep working with no server):
  advertiser rules   order is decided when the manifest is built; the player plays it as sent
  content rules      blocked hours travel with each item; the player checks its own clock
  languages          texts are resolved per player when the manifest is built
  reliability        pixel shift, start-up stagger, dead-man's switch and quarantine run on the player
  hot-swap           needs the server (it reassigns content); the failed screen itself is unaffected
"""
from __future__ import annotations

import copy
import zlib
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import features, rules
from .models import Alert, Player, Site
from .store import get_setting, set_setting

META_KEY = "content_meta"          # {"media:5": {advertiser, category, share, after, requires, flags, provenance}}
COMPLIANCE_KEY = "compliance_rules"
RELIABILITY_KEY = "reliability"
DAYPARTS_KEY = "dayparts"

RELIABILITY_DEFAULTS: dict[str, Any] = {
    "stagger_s": 120,          # after a power cut, players wait up to this long (spread by player) before downloading
    "pixel_shift": {"enabled": False, "px": 4, "minutes": 10},
    "deadman_hours": 0,        # 0 = off; else show fallback content after this long without any server contact
    "quarantine": {"enabled": True, "errors": 3, "window_s": 120},  # roll back a new version that keeps failing
    "spare_after_min": 5,      # hot-swap spare takes over after a screen is offline this long
    "group_outage_min": 3,     # this many screens offline at one site = one "possible outage" notice
}

META_FIELDS = ("advertiser", "category", "share", "after", "requires", "flags", "provenance", "name", "handoff")


# ------------------------------------------------------------------ content metadata

def all_meta(db: Session) -> dict[str, dict[str, Any]]:
    return get_setting(db, META_KEY) or {}


def clean_meta(v: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k in ("advertiser", "category", "after", "name"):
        if isinstance(v.get(k), str) and v[k].strip():
            out[k] = v[k].strip()[:200]
    if v.get("share") not in (None, ""):
        out["share"] = max(0.0, min(100.0, float(v["share"])))
    if isinstance(v.get("requires"), list):
        out["requires"] = [str(x)[:40] for x in v["requires"] if isinstance(x, str)][:10]
    if isinstance(v.get("flags"), list):
        out["flags"] = sorted({f for f in v["flags"] if f in rules.RESTRICTED})
    if v.get("handoff"):
        from .extras import clean_handoff
        h = clean_handoff(v["handoff"])
        if h:
            out["handoff"] = h
    if isinstance(v.get("provenance"), dict):
        p = v["provenance"]
        out["provenance"] = {k: str(p[k])[:300] for k in ("source", "creator", "licence", "generated_by", "notes") if p.get(k)}
        if p.get("ai_generated") is not None:
            out["provenance"]["ai_generated"] = bool(p["ai_generated"])
    return out


def set_meta(db: Session, key: str, value: dict[str, Any] | None) -> dict[str, Any]:
    if not (key.startswith("media:") or key.startswith("layout:")):
        raise ValueError("key must be media:<id> or layout:<id>")
    m = dict(all_meta(db))
    v = clean_meta(value or {})
    if v:
        m[key] = v
    else:
        m.pop(key, None)
    set_setting(db, META_KEY, m)
    return v


def reliability(db: Session) -> dict[str, Any]:
    cfg = copy.deepcopy(RELIABILITY_DEFAULTS)
    stored = get_setting(db, RELIABILITY_KEY) or {}
    for k, v in stored.items():
        if isinstance(cfg.get(k), dict) and isinstance(v, dict):
            cfg[k].update(v)
        elif k in cfg:
            cfg[k] = v
    return cfg


# ------------------------------------------------------------------ manifest

def _slot(item: dict[str, Any], meta: dict[str, dict[str, Any]], names: dict[str, str]) -> rules.Slot:
    key = f"{item['type']}:{item['ref']}"
    m = meta.get(key, {})
    return rules.Slot(key=key, duration_ms=int(item.get("duration_ms") or 10000), advertiser=m.get("advertiser"),
                      category=m.get("category"), share=m.get("share"), after=m.get("after"),
                      meta={**m, "name": names.get(key, key), "item": item})


def apply(db: Session, player: Player, body: dict[str, Any]) -> None:
    """Change a freshly built manifest body according to the features that are on."""
    flags = features.all_flags(db)
    meta = all_meta(db) if (flags.get("ad_rules") or flags.get("compliance")) else {}
    names = {f"media:{k}": v.get("name", "") for k, v in body["media"].items()}
    names.update({f"layout:{k}": v.get("name", "") for k, v in body["layouts"].items()})
    report: dict[str, Any] = {}
    if flags.get("ad_rules"):
        for pid, pl in body["playlists"].items():
            if pl.get("shuffle") or len(pl["items"]) < 2:
                continue
            slots = [_slot(it, meta, names) for it in pl["items"]]
            if not any(s.advertiser or s.category for s in slots):
                continue
            order, rep = rules.arrange(slots)
            seen: dict[int, int] = {}
            items = []
            for s in order:
                it = dict(s.meta["item"])
                n = seen.get(it["id"], 0)
                seen[it["id"]] = n + 1
                if n:
                    it["id"] = it["id"] + 10_000_000 * n  # repeats need their own ids
                    it["repeat_of"] = s.meta["item"]["id"]
                items.append(it)
            pl["items"] = items
            report[pid] = rep
            body["warnings"].extend(f"{pl['name']}: {w}" for w in rep["warnings"])
    if flags.get("compliance"):
        site = db.get(Site, player.site_id) if player.site_id else None
        tags = set((site.options or {}).get("tags") or []) if site else set()
        crules = get_setting(db, COMPLIANCE_KEY) or []
        for pl in body["playlists"].values():
            for it in pl["items"]:
                m = meta.get(f"{it['type']}:{it['ref']}", {})
                fl = set(m.get("flags") or [])
                windows = [{"hours": r.get("hours"), "days": r.get("days"),
                            "reason": r.get("reason") or f"{', '.join(sorted(fl & set(r.get('flags') or [])))} content isn't allowed here at this time"}
                           for r in crules if fl & set(r.get("flags") or []) and (not r.get("site_tags") or tags & set(r["site_tags"]))]
                if windows:
                    it["blocked"] = windows  # the player checks these against its own clock, offline too
    lang = (player.options or {}).get("language")
    if lang and flags.get("languages"):
        for lay in body["layouts"].values():
            for el in (lay.get("document") or {}).get("elements", []):
                tr = (el.get("props") or {}).get("i18n") or {}
                if isinstance(tr, dict) and isinstance(tr.get(lang), str):
                    el["props"]["text"] = tr[lang]
    if flags.get("reliability"):
        cfg = reliability(db)
        po = (player.options or {}).get("reliability") or {}
        body["player"]["reliability"] = {
            "stagger_s": int(po.get("stagger_s", cfg["stagger_s"])),
            "pixel_shift": {**cfg["pixel_shift"], **(po.get("pixel_shift") or {})},
            "deadman_hours": float(po.get("deadman_hours", cfg["deadman_hours"])),
            "quarantine": {**cfg["quarantine"], **(po.get("quarantine") or {})},
        }
        rel = body["player"]["reliability"]
        rel["stagger_delay_s"] = stagger_delay(player.id, rel["stagger_s"])
        stand = (player.options or {}).get("standing_in_for")
        if stand:
            body["player"]["standing_in_for"] = stand
    if report:
        body["rules_report"] = report
    from . import extras
    extras.apply(db, player, body, flags)


def stagger_delay(player_id: str, window_s: int) -> int:
    """Seconds this player waits before its first download after starting (same answer every time, so
    a whole site restarting together spreads out evenly)."""
    if window_s <= 0:
        return 0
    return zlib.crc32(player_id.encode()) % (window_s + 1)


# ------------------------------------------------------------------ hot-swap spares

def hot_swap_tick(db: Session, now: datetime | None = None) -> list[dict[str, Any]]:
    """A player marked as a spare (options.spare = true) takes over the content of a screen at its
    site that has been offline for `spare_after_min`, and hands it back when that screen returns."""
    if not features.is_on(db, "reliability"):
        return []
    from .manifest import build_manifest, publish_player
    now = now or datetime.now(timezone.utc)
    cfg = reliability(db)
    after = timedelta(minutes=max(1, int(cfg["spare_after_min"])))
    players = list(db.scalars(select(Player).where(Player.revoked_at.is_(None))))
    online = lambda p: p.last_heartbeat_at is not None and now - p.last_heartbeat_at < timedelta(minutes=2)
    changes: list[dict[str, Any]] = []
    spares = [p for p in players if (p.options or {}).get("spare")]
    covering = {(p.options or {}).get("standing_in_for"): p for p in spares if (p.options or {}).get("standing_in_for")}
    # hand back
    for failed_id, spare in list(covering.items()):
        failed = db.get(Player, failed_id)
        if failed is None or online(failed):
            spare.options = {k: v for k, v in spare.options.items() if k != "standing_in_for"}
            publish_player(db, spare, note="hot-swap: handed back")
            changes.append({"spare": spare.id, "released": failed_id})
            del covering[failed_id]
            if failed:
                db.add(Alert(severity="info", kind="hot_swap", player_id=failed.id, message=f"'{failed.name}' is back; spare '{spare.name}' handed its content back."))
    # take over
    for p in players:
        if p in spares or p.id in covering or p.last_heartbeat_at is None or now - p.last_heartbeat_at < after:
            continue
        spare = next((s for s in spares if online(s) and not (s.options or {}).get("standing_in_for") and s.site_id == p.site_id), None)
        if not spare:
            continue
        spare.options = {**(spare.options or {}), "standing_in_for": p.id}
        man = build_manifest(db, p)  # the failed screen's content...
        man["player"].update({"id": spare.id, "name": spare.name, "standing_in_for": p.id})  # ...played by the spare
        for k in ("orientation", "resolution_override"):
            man["player"][k] = getattr(spare, k)
        extra = {k: man.pop(k, None) for k in ("version", "generated_at", "total_bytes")}
        import hashlib
        import json as _json
        man["version"] = hashlib.sha256(_json.dumps(man, sort_keys=True, default=str).encode()).hexdigest()
        man["generated_at"], man["total_bytes"] = extra["generated_at"], extra["total_bytes"]
        publish_player(db, spare, manifest=man, note=f"hot-swap: standing in for {p.name}")
        covering[p.id] = spare
        db.add(Alert(severity="warning", kind="hot_swap", player_id=p.id,
                     message=f"'{p.name}' has been offline {int((now - p.last_heartbeat_at).total_seconds() // 60)} min; spare '{spare.name}' is showing its content."))
        changes.append({"spare": spare.id, "covers": p.id})
    db.commit()
    return changes


# ------------------------------------------------------------------ outage grouping

def group_offline(players: list[Player], min_group: int) -> tuple[dict[int | None, list[Player]], list[Player]]:
    """Split offline players into site outages (min_group or more at one site) and singles."""
    by_site: dict[int | None, list[Player]] = {}
    for p in players:
        by_site.setdefault(p.site_id, []).append(p)
    groups = {s: ps for s, ps in by_site.items() if s is not None and len(ps) >= max(2, min_group)}
    singles = [p for s, ps in by_site.items() if s not in groups for p in ps]
    return groups, singles


# ------------------------------------------------------------------ hourly jobs

RETENTION_KEY = "retention"
RETENTION_DEFAULTS = {"audience_days": 90, "requests_days": 180, "poll_days": 90}


def retention(db: Session) -> dict[str, int]:
    return {**RETENTION_DEFAULTS, **(get_setting(db, RETENTION_KEY) or {})}


def hourly(db: Session, now: datetime | None = None) -> dict[str, int]:
    """Seal yesterday's proof of play (insights on) and delete anonymous data past its retention."""
    from sqlalchemy import delete

    from . import proof
    from .models import AudienceSample, ContentRequest, Poll, PollVote
    now = now or datetime.now(timezone.utc)
    done = {"sealed": 0, "deleted": 0}
    if features.is_on(db, "insights"):
        done["sealed"] = proof.seal_through(db, (now - timedelta(days=1)).date())
    r = retention(db)
    if r["audience_days"] > 0:
        done["deleted"] += db.execute(delete(AudienceSample).where(AudienceSample.bucket < now - timedelta(days=r["audience_days"]))).rowcount or 0
    if r["requests_days"] > 0:
        done["deleted"] += db.execute(delete(ContentRequest).where(ContentRequest.status.in_(("rejected", "done")),
                                                                   ContentRequest.created_at < now - timedelta(days=r["requests_days"]))).rowcount or 0
    if r["poll_days"] > 0:
        old = [p.id for p in db.scalars(select(Poll).where(Poll.open.is_(False), Poll.created_at < now - timedelta(days=r["poll_days"])))]
        if old:
            done["deleted"] += db.execute(delete(PollVote).where(PollVote.poll_id.in_(old))).rowcount or 0
    db.commit()
    return done
