"""The 1.2.1 additions, each behind its own feature switch (Settings > Advanced):

  interactive    phone handoff: a QR code on screen opens what that screen is showing on a phone
  queues         tap-to-queue numbers on phones, "now serving" on screens, and call-staff alerts
  controls       voice and swipe control on the player (the server only passes the settings on)
  twin           a floor plan of each site with every screen in place and its live state
  alert_routing  rules choosing which channels hear about which alerts
  history        every saved version of playlists, schedules, layouts, player and server settings
  ambient        ambient mode on players, plus brand theme colours that layouts refer to
  beacons        content shown for a few minutes when a Bluetooth beacon is seen near a screen

All of it keeps working offline where it reaches the player: themes are resolved into the manifest,
ambient hours are checked on the player's clock, and a beacon takeover ends by itself.
"""
from __future__ import annotations

import copy
import json
import re
import secrets
from datetime import datetime, time, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import features
from .models import ConfigVersion, DataSource, Player, Queue, QueueTicket
from .store import get_setting, set_setting

# ------------------------------------------------------------------ phone handoff

HANDOFF_PLACEHOLDERS = ("{handoff}", "{{handoff}}")
URL_RE = re.compile(r"^https?://[^\s<>\"']{3,1000}$")


def clean_handoff(v: Any) -> dict[str, str] | None:
    """{title, text, url} shown on a phone after scanning a screen's handoff QR code."""
    if not isinstance(v, dict):
        return None
    out = {k: str(v[k]).strip()[:lim] for k, lim in (("title", 120), ("text", 1000)) if isinstance(v.get(k), str) and v[k].strip()}
    url = str(v.get("url") or "").strip()
    if url:
        if not URL_RE.match(url):
            raise ValueError("The link must start with http:// or https://")
        out["url"] = url
    return out or None


def handoff_token(db: Session, player: Player) -> str:
    """The player's handoff link token, made the first time it's needed. Replace it to stop old prints."""
    opts = dict(player.options or {})
    if not opts.get("handoff_token"):
        opts["handoff_token"] = secrets.token_urlsafe(9)
        player.options = opts
    return opts["handoff_token"]


def handoff_base(db: Session, player: Player) -> str | None:
    """The address a phone uses: the server's public address, else the one this screen reaches it on."""
    base = (get_setting(db, "public_url") or "").strip().rstrip("/")
    if not base:
        base = str((player.status or {}).get("server_url") or "").strip().rstrip("/")
    return base or None


def handoff_for(db: Session, player: Player) -> dict[str, Any]:
    """What a phone shows after scanning: the details for what the screen is playing now, else the
    screen's own fallback text."""
    from .roadmap import all_meta
    cur = (player.status or {}).get("current") or {}
    meta = all_meta(db)
    for key in ((f"media:{cur['media_id']}" if cur.get("media_id") else None), (f"layout:{cur['layout_id']}" if cur.get("layout_id") else None)):
        if key and (meta.get(key) or {}).get("handoff"):
            return {**meta[key]["handoff"], "now": cur.get("name")}
    own = (player.options or {}).get("handoff") or {}
    return {"title": own.get("title") or cur.get("name") or player.name, "text": own.get("text", ""), "url": own.get("url"), "now": cur.get("name")}


def count_scan(db: Session, kind: str, key: str, now: datetime | None = None) -> None:
    """A per-day count only: no addresses, devices or cookies are kept."""
    day = (now or datetime.now(timezone.utc)).date().isoformat()
    counts = dict(get_setting(db, f"{kind}_scans") or {})
    per = dict(counts.get(key) or {})
    per[day] = int(per.get(day, 0)) + 1
    counts[key] = dict(sorted(per.items())[-90:])
    set_setting(db, f"{kind}_scans", counts)


# ------------------------------------------------------------------ queues

def ticket_label(q: Queue, n: int | None) -> str | None:
    return None if n is None else f"{q.prefix}{n}"


def queue_state(db: Session, q: Queue) -> dict[str, Any]:
    waiting = list(db.scalars(select(QueueTicket).where(QueueTicket.queue_id == q.id, QueueTicket.status == "waiting").order_by(QueueTicket.number)))
    called = list(db.scalars(select(QueueTicket).where(QueueTicket.queue_id == q.id, QueueTicket.status == "called")
                             .order_by(QueueTicket.called_at.desc()).limit(5)))
    return {"name": q.name, "open": q.open, "serving": ticket_label(q, q.serving), "waiting": len(waiting),
            "next": ticket_label(q, waiting[0].number) if waiting else None,
            "recent": [ticket_label(q, t.number) for t in called]}


def sync_queue(db: Session, q: Queue) -> dict[str, Any]:
    """Mirror the queue into its push data source so layouts can show "Now serving", and tell players."""
    from .events import hub
    state = queue_state(db, q)
    ds = db.get(DataSource, q.datasource_id) if q.datasource_id else None
    if ds is None:
        ds = DataSource(name=f"Queue: {q.name}"[:200], kind="push", config={}, refresh_seconds=60)
        db.add(ds)
        db.flush()
        q.datasource_id = ds.id
    ds.cached_data, ds.cached_at, ds.last_error = state, datetime.now(timezone.utc), None
    db.flush()
    for pid in db.scalars(select(Player.id).where(Player.revoked_at.is_(None))):
        hub.notify_player(pid, {"type": "datasource_updated", "id": ds.id})
    hub.emit("queue.changed", {"id": q.id, **state})
    return state


def call_next(db: Session, q: Queue, now: datetime | None = None) -> QueueTicket | None:
    now = now or datetime.now(timezone.utc)
    for t in db.scalars(select(QueueTicket).where(QueueTicket.queue_id == q.id, QueueTicket.status == "called")):
        t.status = "done"
    t = db.scalars(select(QueueTicket).where(QueueTicket.queue_id == q.id, QueueTicket.status == "waiting").order_by(QueueTicket.number)).first()
    if t:
        t.status, t.called_at = "called", now
        q.serving = t.number
    db.flush()
    return t


def take_number(db: Session, q: Queue, browser: str) -> QueueTicket:
    """One live ticket per phone per queue: taking another returns the one it already has."""
    t = db.scalars(select(QueueTicket).where(QueueTicket.queue_id == q.id, QueueTicket.browser == browser,
                                             QueueTicket.status.in_(("waiting", "called")))).first()
    if t:
        return t
    t = QueueTicket(queue_id=q.id, number=q.next_number, browser=browser)
    q.next_number += 1
    db.add(t)
    db.flush()
    return t


def position(db: Session, t: QueueTicket) -> int:
    ahead = db.scalars(select(QueueTicket.id).where(QueueTicket.queue_id == t.queue_id, QueueTicket.status == "waiting",
                                                    QueueTicket.number < t.number)).all()
    return len(ahead)


# ------------------------------------------------------------------ alert routing

ROUTE_EVENTS = ("player_offline", "health", "emergency", "deployment_failed", "call_staff")
SEVERITIES = ("ok", "info", "warning", "critical")
ROUTES_KEY = "alert_routes"


def clean_route(r: dict[str, Any], channel_ids: set[int]) -> dict[str, Any]:
    ev = [e for e in r.get("events") or [] if e in ROUTE_EVENTS]
    if not ev:
        raise ValueError(f"Choose at least one alert type: {', '.join(ROUTE_EVENTS)}")
    ch = [int(c) for c in r.get("channel_ids") or []]
    if not ch or not set(ch) <= channel_ids:
        raise ValueError("Choose channels that exist")
    hours = r.get("hours") or None
    if hours:
        if not (isinstance(hours, list) and len(hours) == 2 and all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", h or "") for h in hours)):
            raise ValueError('Hours are a start and end like ["08:00", "18:00"]')
    days = str(r.get("days") or "")
    if days and not re.fullmatch(r"[1-7]{1,7}", days):
        raise ValueError("Days are digits 1 (Monday) to 7 (Sunday)")
    sev = [s for s in r.get("severity") or [] if s in SEVERITIES]
    return {"name": str(r.get("name") or "")[:100], "events": ev, "site_ids": [int(s) for s in r.get("site_ids") or []],
            "severity": sev, "hours": hours, "days": days or None, "channel_ids": ch}


def route_matches(r: dict[str, Any], event: str, site_id: Any, severity: str, local: datetime) -> bool:
    if event not in r["events"]:
        return False
    if r.get("site_ids") and site_id not in r["site_ids"]:
        return False
    if r.get("severity") and severity not in r["severity"]:
        return False
    if r.get("days") and str(local.isoweekday()) not in r["days"]:
        return False
    if r.get("hours"):
        a, b = (time.fromisoformat(h) for h in r["hours"])
        t = local.time()
        if not (a <= t < b if a <= b else (t >= a or t < b)):
            return False
    return True


def route_targets(db: Session, event: str, site_id: Any, severity: str, local: datetime) -> set[int] | None:
    """Channel ids that should hear about this alert, or None to use each channel's own choices
    (routing off, no rules, or no rule matches)."""
    if not features.is_on(db, "alert_routing"):
        return None
    out: set[int] = set()
    for r in get_setting(db, ROUTES_KEY) or []:
        if route_matches(r, event, site_id, severity, local):
            out.update(r["channel_ids"])
    return out or None


# ------------------------------------------------------------------ configuration history

def record(db: Session, entity_type: str, entity_id: Any, name: str, data: dict[str, Any], actor: str, note: str = "") -> ConfigVersion | None:
    """Keep this saved state as a new version (when history is on and it differs from the last one)."""
    if not features.is_on(db, "history"):
        return None
    data = json.loads(json.dumps(data, default=str))
    last = db.scalars(select(ConfigVersion).where(ConfigVersion.entity_type == entity_type, ConfigVersion.entity_id == str(entity_id))
                      .order_by(ConfigVersion.version.desc())).first()
    if last and last.data == data:
        return None
    v = ConfigVersion(entity_type=entity_type, entity_id=str(entity_id), version=(last.version + 1) if last else 1,
                      name=name[:200], data=data, actor=actor[:200], note=note[:200])
    db.add(v)
    db.flush()
    return v


def diff(a: Any, b: Any, path: str = "") -> list[dict[str, Any]]:
    """Field-by-field changes from a to b: [{path, change: added|removed|changed, before, after}]."""
    out: list[dict[str, Any]] = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            p = f"{path}.{k}" if path else str(k)
            if k not in a:
                out.append({"path": p, "change": "added", "before": None, "after": b[k]})
            elif k not in b:
                out.append({"path": p, "change": "removed", "before": a[k], "after": None})
            else:
                out.extend(diff(a[k], b[k], p))
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            out.extend(diff(x, y, f"{path}[{i}]"))
    elif a != b:
        out.append({"path": path or "(all)", "change": "changed", "before": a, "after": b})
    return out


# ------------------------------------------------------------------ themes and ambient

THEME_KEY = "theme"
THEME_DEFAULT = {"primary": "#1f4fd1", "secondary": "#0f2a6b", "accent": "#f5b301", "background": "#ffffff", "text": "#111827",
                 "muted": "#6b7280"}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def theme(db: Session, site_options: dict[str, Any] | None = None) -> dict[str, str]:
    t = {**THEME_DEFAULT, **(get_setting(db, THEME_KEY) or {})}
    t.update({k: v for k, v in ((site_options or {}).get("theme") or {}).items() if k in THEME_DEFAULT and isinstance(v, str) and HEX.match(v)})
    return t


def resolve_theme(doc: Any, t: dict[str, str]) -> Any:
    """Replace "theme:primary" style values (anywhere in a layout) with the theme's colour."""
    if isinstance(doc, dict):
        return {k: resolve_theme(v, t) for k, v in doc.items()}
    if isinstance(doc, list):
        return [resolve_theme(v, t) for v in doc]
    if isinstance(doc, str) and doc.startswith("theme:"):
        return t.get(doc[6:], doc)
    return doc


AMBIENT_KEY = "ambient"
AMBIENT_DEFAULT = {"enabled": False, "hours": None, "days": None, "condition_id": None, "content": None, "dim": 0.6}


def clean_ambient(v: dict[str, Any]) -> dict[str, Any]:
    out = {**AMBIENT_DEFAULT}
    out["enabled"] = bool(v.get("enabled"))
    if v.get("hours"):
        h = v["hours"]
        if not (isinstance(h, list) and len(h) == 2 and all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", x or "") for x in h)):
            raise ValueError('Ambient hours are a start and end like ["22:00", "06:00"]')
        out["hours"] = h
    if v.get("days"):
        if not re.fullmatch(r"[1-7]{1,7}", str(v["days"])):
            raise ValueError("Days are digits 1 (Monday) to 7 (Sunday)")
        out["days"] = str(v["days"])
    out["condition_id"] = int(v["condition_id"]) if v.get("condition_id") else None
    c = v.get("content")
    if c:
        if not (isinstance(c, dict) and c.get("type") in ("playlist", "layout", "media") and int(c.get("id") or 0) > 0):
            raise ValueError("Ambient content is a playlist, layout or media file")
        out["content"] = {"type": c["type"], "id": int(c["id"])}
    out["dim"] = max(0.1, min(1.0, float(v.get("dim", 0.6))))
    return out


def ambient_for(db: Session, player: Player) -> dict[str, Any]:
    g = {**AMBIENT_DEFAULT, **(get_setting(db, AMBIENT_KEY) or {})}
    own = (player.options or {}).get("ambient")
    return {**g, **own} if isinstance(own, dict) else g


def ambient_manifest(db: Session, player: Player, col: Any) -> dict[str, Any] | None:
    """The ambient block for the manifest, with its content collected so it plays offline."""
    if not features.is_on(db, "ambient"):
        return None
    a = ambient_for(db, player)
    c = a.get("content")
    if not (a.get("enabled") and c):
        return None
    add = {"playlist": col.add_playlist, "layout": col.add_layout, "media": col.add_media}[c["type"]]
    if not add(int(c["id"])):
        col.warnings.append("ambient content unavailable")
        return None
    return {"hours": a.get("hours"), "days": a.get("days"), "condition_id": a.get("condition_id"), "content": c, "dim": a.get("dim", 0.6)}


# ------------------------------------------------------------------ beacons

BEACON_KEY = "beacon_rules"
BEACON_STATE = "beacon_state"


def clean_beacon_rule(r: dict[str, Any]) -> dict[str, Any]:
    bid = str(r.get("beacon_id") or "").strip()
    if not bid or len(bid) > 80:
        raise ValueError("Give the beacon's ID (as your scanner reports it)")
    c = r.get("content") or {}
    if c.get("type") not in ("playlist", "layout", "media") or not int(c.get("id") or 0):
        raise ValueError("Choose the content to show")
    return {"name": str(r.get("name") or bid)[:100], "beacon_id": bid, "min_rssi": max(-120, min(0, int(r.get("min_rssi", -75)))),
            "content": {"type": c["type"], "id": int(c["id"])}, "minutes": max(1, min(60, int(r.get("minutes", 2)))),
            "cooldown_min": max(0, min(24 * 60, int(r.get("cooldown_min", 10)))), "player_ids": [str(p) for p in r.get("player_ids") or []]}


def handle_sightings(db: Session, player: Player, seen: list[dict[str, Any]], now: datetime | None = None) -> list[dict[str, Any]]:
    """Beacons seen near this player: the first matching rule shows its content for a few minutes,
    unless the screen is already showing something chosen by a person, or the rule is cooling down."""
    from .api.players import takeover_active
    from .manifest import publish_player
    from .models import Layout, MediaAsset, Playlist
    if not features.is_on(db, "beacons"):
        return []
    now = now or datetime.now(timezone.utc)
    cur = takeover_active(player, now)
    if cur and not str(cur.get("by", "")).startswith("beacon "):
        return []
    state = dict(get_setting(db, BEACON_STATE) or {})
    for i, r in enumerate(get_setting(db, BEACON_KEY) or []):
        if r["player_ids"] and player.id not in r["player_ids"]:
            continue
        hit = next((s for s in seen if str(s.get("id")) == r["beacon_id"] and int(s.get("rssi", -999)) >= r["min_rssi"]), None)
        if not hit:
            continue
        skey = f"{player.id}:{i}"
        last = state.get(skey)
        if last and now - datetime.fromisoformat(last) < timedelta(minutes=r["minutes"] + r["cooldown_min"]):
            continue
        model = {"playlist": Playlist, "layout": Layout, "media": MediaAsset}[r["content"]["type"]]
        obj = db.get(model, r["content"]["id"])
        if obj is None or getattr(obj, "deleted_at", None) is not None:
            continue
        player.takeover = {"type": r["content"]["type"], "id": obj.id, "name": obj.name, "started": now.isoformat(),
                           "until": (now + timedelta(minutes=r["minutes"])).isoformat(), "by": f"beacon {r['beacon_id']}"}
        state[skey] = now.isoformat()
        set_setting(db, BEACON_STATE, state)
        publish_player(db, player, note=f"beacon {r['beacon_id']}: {obj.name}")
        return [{"rule": r["name"], "beacon_id": r["beacon_id"], "content": obj.name, "until": player.takeover["until"]}]
    return []


# ------------------------------------------------------------------ manifest

def apply(db: Session, player: Player, body: dict[str, Any], flags: dict[str, bool]) -> None:
    """Called from roadmap.apply with the freshly built manifest body."""
    from .manifest import _qr_svg
    from .models import Site
    site = db.get(Site, player.site_id) if player.site_id else None
    t = None
    for lay in body["layouts"].values():
        doc = lay.get("document") or {}
        if "theme:" in json.dumps(doc):  # only layouts that use theme colours change
            t = t or theme(db, site.options if site else None)
            lay["document"] = resolve_theme(copy.deepcopy(doc), t)
        if flags.get("interactive"):
            for el in (lay.get("document") or {}).get("elements", []):
                props = el.get("props") or {}
                if el.get("type") == "qr" and str(props.get("data", "")).strip() in HANDOFF_PLACEHOLDERS:
                    base = handoff_base(db, player)
                    if base:
                        props["svg"] = _qr_svg(f"{base}/h/{handoff_token(db, player)}")
                    else:
                        props.pop("svg", None)  # a code for the placeholder text would be useless
                        body["warnings"].append("Phone handoff needs the server's public address (Settings) to make its QR code")
    if flags.get("controls"):
        c = (player.options or {}).get("controls") or {}
        body["player"]["controls"] = {"gestures": c.get("gestures", True) is not False, "voice": bool(c.get("voice")),
                                      "lang": str(c.get("lang") or "en-AU")[:10]}
    if flags.get("queues"):
        body["player"]["call_staff"] = True
