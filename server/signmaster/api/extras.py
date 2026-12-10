"""APIs for the 1.2.1 additions. Each answers 404 while its feature is off (Settings > Advanced).

  /handoff          phone handoff settings and scan counts; public page /h/{token}         [interactive]
  /queues           tap-to-queue numbers; public page /queue/{token}                        [queues]
  /staff-calls      call-staff alerts from screens (device: POST /device/call-staff)         [queues]
  /twin             floor plan of a site with every screen placed on it                      [twin]
  /alert-routes     which channels hear about which alerts                                   [alert_routing]
  /history          saved versions of playlists, schedules, layouts, players and settings    [history]
  /theme, /ambient  brand colours that layouts refer to, and ambient mode                    [ambient]
  /beacons          beacon rules, sightings from a scanner, and a simulated beacon           [beacons]
"""
from __future__ import annotations

import html
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import extras, features
from ..audit import audit
from ..db import get_db
from ..deps import Actor, client_ip, current_device, require
from ..events import hub
from ..manifest import content_changed
from ..models import ConfigVersion, Layout, NotifyChannel, Player, Playlist, Queue, QueueTicket, Schedule, Site, StaffCall
from ..ratelimit import limiter
from ..store import DEFAULTS, all_settings, get_setting, set_setting
from .common import get_or_404, iso

router = APIRouter(tags=["optional features"])
device = APIRouter(tags=["device"])
public = APIRouter(include_in_schema=False)


def feat(name: str):
    return Depends(features.require_feature(name))


def _err(fn, *a):
    try:
        return fn(*a)
    except (ValueError, TypeError) as e:
        raise HTTPException(422, str(e))


PAGE_CSS = ("body{font:18px/1.45 system-ui,sans-serif;margin:0;background:#f4f6fb;color:#1c2333}"
            "main{max-width:30rem;margin:auto;padding:24px}h1{font-size:24px;margin:.2em 0}"
            ".big{font-size:64px;font-weight:700;letter-spacing:.02em;margin:.1em 0}"
            "button,a.btn{display:block;width:100%;box-sizing:border-box;font:inherit;padding:14px;margin:12px 0;border-radius:10px;"
            "border:1px solid #1f4fd1;background:#1f4fd1;color:#fff;text-align:center;text-decoration:none}"
            "button.quiet{background:#fff;color:#1f4fd1}.muted{color:#5b6475}")


def _page(title: str, body: str, refresh: int | None = None) -> HTMLResponse:
    meta = f'<meta http-equiv="refresh" content="{refresh}">' if refresh else ""
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
{meta}<title>{html.escape(title)}</title><style>{PAGE_CSS}</style></head><body><main>{body}</main></body></html>""",
                        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


# ================================================================== phone handoff  [interactive]

class HandoffIn(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    text: str | None = Field(default=None, max_length=1000)
    url: str | None = Field(default=None, max_length=1000)


@router.get("/handoff/players/{player_id}", dependencies=[feat("interactive")])
def get_handoff(player_id: str, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    tok = extras.handoff_token(db, p)
    db.commit()
    base = extras.handoff_base(db, p)
    scans = (get_setting(db, "handoff_scans") or {}).get(p.id, {})
    return {"player_id": p.id, "link": f"{base}/h/{tok}" if base else f"/h/{tok}", "has_public_address": bool(get_setting(db, "public_url")),
            "fallback": (p.options or {}).get("handoff") or {}, "now": extras.handoff_for(db, p), "scans": scans,
            "scans_total": sum(scans.values())}


@router.put("/handoff/players/{player_id}", dependencies=[feat("interactive")])
def put_handoff(player_id: str, body: HandoffIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    p = get_or_404(db, Player, player_id, "Player")
    h = _err(extras.clean_handoff, body.model_dump())
    opts = dict(p.options or {})
    if h:
        opts["handoff"] = h
    else:
        opts.pop("handoff", None)
    p.options = opts
    audit(db, actor, "handoff.update", "player", p.id, h or {})
    db.commit()
    return get_handoff(player_id, actor, db)


@router.post("/handoff/players/{player_id}/new-link", dependencies=[feat("interactive")])
def new_handoff_link(player_id: str, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    """Make a new link so printed or photographed old codes stop working."""
    p = get_or_404(db, Player, player_id, "Player")
    p.options = {**(p.options or {}), "handoff_token": secrets.token_urlsafe(9)}
    audit(db, actor, "handoff.new_link", "player", p.id, {})
    db.commit()
    content_changed(db)
    return get_handoff(player_id, actor, db)


@router.get("/handoff/content/{key}", dependencies=[feat("interactive")])
def get_content_handoff(key: str, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    from ..roadmap import all_meta
    return (all_meta(db).get(key) or {}).get("handoff") or {}


@router.put("/handoff/content/{key}", dependencies=[feat("interactive")])
def put_content_handoff(key: str, body: HandoffIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    """What a phone shows while this media file or layout (key media:<id> or layout:<id>) is on screen."""
    from ..roadmap import all_meta, set_meta
    current = dict(all_meta(db).get(key) or {})
    h = _err(extras.clean_handoff, body.model_dump())
    if h:
        current["handoff"] = h
    else:
        current.pop("handoff", None)
    _err(set_meta, db, key, current)
    audit(db, actor, "handoff.content", "content", key, h or {})
    db.commit()
    return h or {}


@public.get("/h/{tok}", response_class=HTMLResponse)
def handoff_page(tok: str, request: Request, db: Session = Depends(get_db)):
    if not features.is_on(db, "interactive"):
        raise HTTPException(404, "Not found")
    p = next((p for p in db.scalars(select(Player).where(Player.revoked_at.is_(None))) if (p.options or {}).get("handoff_token") == tok[:40]), None)
    if p is None:
        return _page("This code isn't in use", "<h1>This code isn't in use any more</h1><p class=muted>Scan the code on the screen again.</p>")
    if limiter.hit(f"handoff:{p.id}:{client_ip(request)}", 1, 10):
        extras.count_scan(db, "handoff", p.id)
        db.commit()
    h = extras.handoff_for(db, p)
    e = html.escape
    now = f'<p class=muted>On screen now: {e(h["now"])}</p>' if h.get("now") and h.get("now") != h.get("title") else ""
    link = f'<a class=btn href="{e(h["url"])}" rel="noopener noreferrer">Open</a>' if h.get("url") else ""
    return _page(h.get("title") or p.name, f'<h1>{e(h.get("title") or p.name)}</h1>{now}<p>{e(h.get("text") or "")}</p>{link}')


# ================================================================== queues and call staff  [queues]

class QueueIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    site_id: int | None = None
    prefix: str = Field(default="", max_length=4)
    open: bool = True


def _ser_queue(db: Session, q: Queue) -> dict[str, Any]:
    return {"id": q.id, "name": q.name, "site_id": q.site_id, "prefix": q.prefix, "open": q.open, "token": q.token,
            "link": f"/queue/{q.token}", "datasource_id": q.datasource_id, **{k: v for k, v in extras.queue_state(db, q).items() if k != "name"}}


@router.get("/queues", dependencies=[feat("queues")])
def list_queues(actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    return [_ser_queue(db, q) for q in db.scalars(select(Queue).order_by(Queue.name))]


@router.post("/queues", status_code=201, dependencies=[feat("queues")])
def create_queue(body: QueueIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    q = Queue(name=body.name, site_id=body.site_id, prefix=body.prefix.strip().upper(), open=body.open, token=secrets.token_urlsafe(12))
    db.add(q)
    db.flush()
    extras.sync_queue(db, q)
    audit(db, actor, "queue.create", "queue", q.id, {"name": q.name})
    db.commit()
    return _ser_queue(db, q)


@router.put("/queues/{qid}", dependencies=[feat("queues")])
def update_queue(qid: int, body: QueueIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    q = get_or_404(db, Queue, qid, "Queue")
    q.name, q.site_id, q.prefix, q.open = body.name, body.site_id, body.prefix.strip().upper(), body.open
    extras.sync_queue(db, q)
    db.commit()
    return _ser_queue(db, q)


@router.delete("/queues/{qid}", dependencies=[feat("queues")])
def delete_queue(qid: int, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    q = get_or_404(db, Queue, qid, "Queue")
    audit(db, actor, "queue.delete", "queue", q.id, {"name": q.name})
    db.delete(q)
    db.commit()
    return {"ok": True}


@router.post("/queues/{qid}/next", dependencies=[feat("queues")])
def queue_next(qid: int, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    q = get_or_404(db, Queue, qid, "Queue")
    t = extras.call_next(db, q)
    extras.sync_queue(db, q)
    db.commit()
    return {"called": extras.ticket_label(q, t.number) if t else None, **_ser_queue(db, q)}


@router.post("/queues/{qid}/reset", dependencies=[feat("queues")])
def queue_reset(qid: int, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    """Start again from 1 (for example each morning). Tickets still waiting are closed."""
    q = get_or_404(db, Queue, qid, "Queue")
    for t in db.scalars(select(QueueTicket).where(QueueTicket.queue_id == q.id, QueueTicket.status.in_(("waiting", "called")))):
        t.status = "done"
    q.next_number, q.serving = 1, None
    extras.sync_queue(db, q)
    audit(db, actor, "queue.reset", "queue", q.id, {})
    db.commit()
    return _ser_queue(db, q)


def _queue_by_token(db: Session, tok: str) -> Queue:
    if not features.is_on(db, "queues"):
        raise HTTPException(404, "Not found")
    q = db.scalar(select(Queue).where(Queue.token == tok[:40]))
    if q is None:
        raise HTTPException(404, "Not found")
    return q


def _ticket_page(db: Session, q: Queue, t: QueueTicket | None) -> HTMLResponse:
    e = html.escape
    st = extras.queue_state(db, q)
    serving = f'<p class=muted>Now serving: <b>{e(st["serving"] or "nobody yet")}</b></p>'
    if t is None or t.status not in ("waiting", "called"):
        if not q.open:
            return _page(q.name, f"<h1>{e(q.name)}</h1><p>This queue is closed right now.</p>{serving}")
        return _page(q.name, f'<h1>{e(q.name)}</h1>{serving}<p>{st["waiting"]} waiting.</p><form method="post"><button>Take a number</button></form>')
    label = e(extras.ticket_label(q, t.number) or "")
    if t.status == "called":
        return _page(q.name, f"<h1>{e(q.name)}</h1><p>It's your turn.</p><p class=big>{label}</p><p>Please come to the counter.</p>", refresh=20)
    ahead = extras.position(db, t)
    leave = '<form method="post" action="leave"><button class=quiet>Leave the queue</button></form>'
    return _page(q.name, f'<h1>{e(q.name)}</h1><p>Your number</p><p class=big>{label}</p>'
                         f'<p>{ahead} ahead of you. This page updates by itself.</p>{serving}{leave}', refresh=15)


def _browser(request: Request) -> tuple[str, bool]:
    b = request.cookies.get("sm_queue")
    return (b, False) if b and 10 <= len(b) <= 64 else (secrets.token_urlsafe(16), True)


@public.get("/queue/{tok}", response_class=HTMLResponse)
def queue_page(tok: str, request: Request, db: Session = Depends(get_db)):
    q = _queue_by_token(db, tok)
    b, _ = _browser(request)
    t = db.scalars(select(QueueTicket).where(QueueTicket.queue_id == q.id, QueueTicket.browser == b)
                   .order_by(QueueTicket.id.desc())).first()
    return _ticket_page(db, q, t)


@public.post("/queue/{tok}", response_class=HTMLResponse)
def queue_take(tok: str, request: Request, db: Session = Depends(get_db)):
    q = _queue_by_token(db, tok)
    if not q.open:
        return _ticket_page(db, q, None)
    if not limiter.hit(f"queue:{client_ip(request)}", 10, 600):
        raise HTTPException(429, "Too many numbers taken from here. Ask staff for help.")
    b, new = _browser(request)
    t = extras.take_number(db, q, b)
    extras.sync_queue(db, q)
    db.commit()
    resp = RedirectResponse(f"/queue/{q.token}", status_code=303)
    if new:
        resp.set_cookie("sm_queue", b, max_age=86400, httponly=True, samesite="lax")
    return resp


@public.post("/queue/{tok}/leave", response_class=HTMLResponse)
def queue_leave(tok: str, request: Request, db: Session = Depends(get_db)):
    q = _queue_by_token(db, tok)
    b, _ = _browser(request)
    for t in db.scalars(select(QueueTicket).where(QueueTicket.queue_id == q.id, QueueTicket.browser == b, QueueTicket.status == "waiting")):
        t.status = "left"
    extras.sync_queue(db, q)
    db.commit()
    return RedirectResponse(f"/queue/{q.token}", status_code=303)


@public.get("/queue/{tok}/state.json")
def queue_json(tok: str, db: Session = Depends(get_db)):
    return extras.queue_state(db, _queue_by_token(db, tok))


class CallIn(BaseModel):
    source: Literal["touch", "voice", "phone"] = "touch"
    note: str = Field(default="", max_length=300)


def _ser_call(db: Session, c: StaffCall) -> dict[str, Any]:
    p = db.get(Player, c.player_id) if c.player_id else None
    return {"id": c.id, "player_id": c.player_id, "player": p.name if p else None, "site_id": c.site_id, "source": c.source,
            "note": c.note, "created_at": iso(c.created_at), "done_at": iso(c.done_at), "done_by": c.done_by}


@device.post("/device/call-staff", status_code=201)
def device_call_staff(body: CallIn, player: Player = Depends(current_device), db: Session = Depends(get_db)):
    """A person at the screen asked for help (touch button or voice). One call per screen per minute."""
    if not features.is_on(db, "queues"):
        raise HTTPException(404, "Not found")
    open_call = db.scalars(select(StaffCall).where(StaffCall.player_id == player.id, StaffCall.done_at.is_(None))
                           .order_by(StaffCall.id.desc())).first()
    if open_call and datetime.now(timezone.utc) - open_call.created_at.replace(tzinfo=open_call.created_at.tzinfo or timezone.utc) < timedelta(minutes=1):
        return {**_ser_call(db, open_call), "repeat": True}
    if not limiter.hit(f"callstaff:{player.id}", 6, 600):
        raise HTTPException(429, "Staff have already been called from this screen")
    c = StaffCall(player_id=player.id, site_id=player.site_id, source=body.source, note=body.note.strip())
    db.add(c)
    db.commit()
    hub.emit("staff.called", {"id": c.id, "player_id": player.id, "player": player.name, "site_id": player.site_id,
                              "source": c.source, "note": c.note})
    return _ser_call(db, c)


@router.get("/staff-calls", dependencies=[feat("queues")])
def list_calls(open_only: bool = True, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    q = select(StaffCall).order_by(StaffCall.id.desc()).limit(200)
    if open_only:
        q = q.where(StaffCall.done_at.is_(None))
    return [_ser_call(db, c) for c in db.scalars(q)]


@router.post("/staff-calls/{cid}/done", dependencies=[feat("queues")])
def call_done(cid: int, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    c = get_or_404(db, StaffCall, cid, "Call")
    if c.done_at is None:
        c.done_at, c.done_by = datetime.now(timezone.utc), actor.name
        db.commit()
        hub.emit("staff.call_done", {"id": c.id})
    return _ser_call(db, c)


# ================================================================== digital twin  [twin]

class PlanIn(BaseModel):
    media_id: int | None = None
    width_m: float = Field(default=50, gt=0, le=5000)
    height_m: float = Field(default=30, gt=0, le=5000)


class PlaceIn(BaseModel):
    x: float = Field(ge=-10000, le=10000)
    y: float = Field(ge=-10000, le=10000)
    facing_deg: float = Field(default=0, ge=0, lt=360)
    floor: str = Field(default="", max_length=40)


@router.get("/twin/sites/{site_id}", dependencies=[feat("twin")])
def twin(site_id: int, actor: Actor = Depends(require("players.read")), db: Session = Depends(get_db)):
    from .players import takeover_active
    s = get_or_404(db, Site, site_id, "Site")
    now = datetime.now(timezone.utc)
    screens = []
    for p in db.scalars(select(Player).where(Player.site_id == s.id, Player.revoked_at.is_(None)).order_by(Player.name)):
        w = (p.options or {}).get("wayfinding") or {}
        st = p.status or {}
        last = p.last_heartbeat_at
        online = bool(last and now - (last if last.tzinfo else last.replace(tzinfo=timezone.utc)) < timedelta(minutes=3))
        to = takeover_active(p, now)
        screens.append({"id": p.id, "name": p.name, "placed": w.get("x") is not None and w.get("y") is not None,
                        "x": w.get("x"), "y": w.get("y"), "facing_deg": w.get("facing_deg", 0), "floor": w.get("floor", ""),
                        "online": online, "last_seen_at": iso(last), "orientation": p.orientation,
                        "showing": (st.get("current") or {}).get("name"), "takeover": to.get("name") if to else None,
                        "display": p.manual_display_state or "on", "screenshot": f"/api/v1/players/{p.id}/screenshot"})
    return {"site": {"id": s.id, "name": s.name}, "plan": (s.options or {}).get("twin") or {"media_id": None, "width_m": 50, "height_m": 30},
            "screens": screens}


@router.put("/twin/sites/{site_id}/plan", dependencies=[feat("twin")])
def twin_plan(site_id: int, body: PlanIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    s = get_or_404(db, Site, site_id, "Site")
    s.options = {**(s.options or {}), "twin": body.model_dump()}
    audit(db, actor, "twin.plan", "site", s.id, body.model_dump())
    db.commit()
    return twin(site_id, actor, db)


@router.put("/twin/players/{player_id}", dependencies=[feat("twin")])
def twin_place(player_id: str, body: PlaceIn, actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    """Place a screen on its site's plan (the same position wayfinding uses)."""
    p = get_or_404(db, Player, player_id, "Player")
    opts = dict(p.options or {})
    opts["wayfinding"] = {**(opts.get("wayfinding") or {}), **body.model_dump()}
    p.options = opts
    audit(db, actor, "twin.place", "player", p.id, body.model_dump())
    db.commit()
    content_changed(db)
    return {"ok": True, "wayfinding": opts["wayfinding"]}


# ================================================================== alert routing  [alert_routing]

class RoutesIn(BaseModel):
    routes: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


@router.get("/alert-routes", dependencies=[feat("alert_routing")])
def get_routes(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    return {"routes": get_setting(db, extras.ROUTES_KEY) or [], "events": list(extras.ROUTE_EVENTS), "severities": list(extras.SEVERITIES)}


@router.put("/alert-routes", dependencies=[feat("alert_routing")])
def put_routes(body: RoutesIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    chans = set(db.scalars(select(NotifyChannel.id)))
    routes = [_err(extras.clean_route, r, chans) for r in body.routes]
    set_setting(db, extras.ROUTES_KEY, routes)
    audit(db, actor, "alert_routes.update", "settings", None, {"routes": len(routes)})
    db.commit()
    return get_routes(actor, db)


class RouteTestIn(BaseModel):
    event: str
    site_id: int | None = None
    severity: str = "warning"
    at: datetime | None = None


@router.post("/alert-routes/test", dependencies=[feat("alert_routing")])
def test_routes(body: RouteTestIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    """Which channels would hear about this alert (nothing is sent)."""
    from ..notify import _local_now
    local = body.at or _local_now(db, body.site_id)
    ids = extras.route_targets(db, body.event, body.site_id, body.severity, local)
    names = {c.id: c.name for c in db.scalars(select(NotifyChannel))}
    return {"routed": ids is not None, "channels": [{"id": i, "name": names.get(i)} for i in sorted(ids or [])],
            "explain": "A routing rule matched" if ids is not None else "No rule matched, so each channel's own alert choices apply"}


# ================================================================== configuration history  [history]

def snapshot(db: Session, entity_type: str, entity_id: Any) -> tuple[str, dict[str, Any]] | None:
    """(name, saved state) in the same shape its save endpoint takes, so a version can be restored."""
    from .common import ser_layout, ser_player, ser_playlist, ser_schedule
    from .content import LayoutIn, PlaylistIn
    from .players import PlayerPatch
    from .schedules import ScheduleIn
    if entity_type == "playlist":
        o = db.get(Playlist, int(entity_id))
        return (o.name, PlaylistIn.model_validate(ser_playlist(o)).model_dump()) if o else None
    if entity_type == "layout":
        o = db.get(Layout, int(entity_id))
        if not o:
            return None
        return o.name, LayoutIn.model_validate(ser_layout(o)).model_dump(exclude={"thumbnail", "expires_at"})
    if entity_type == "schedule":
        o = db.get(Schedule, int(entity_id))
        return (o.name, ScheduleIn.model_validate(ser_schedule(o)).model_dump(mode="json")) if o else None
    if entity_type == "player":
        o = db.get(Player, str(entity_id))
        if not o:
            return None
        d = ser_player(o)
        keep = set(PlayerPatch.model_fields) - {"group_ids"}
        return o.name, {k: d.get(k) for k in keep if k in d}
    if entity_type == "settings":
        s = all_settings(db)
        return "Server settings", {k: s.get(k) for k in DEFAULTS}
    return None


def track(db: Session, entity_type: str, entity_id: Any, actor: Actor | str, note: str = "") -> None:
    """Called by the save endpoints before and after a change: keeps a version whenever the saved state differs."""
    if not features.is_on(db, "history"):
        return
    snap = snapshot(db, entity_type, entity_id)
    if snap:
        extras.record(db, entity_type, entity_id, snap[0], snap[1], actor if isinstance(actor, str) else actor.name, note)


HISTORY_TYPES = ("playlist", "layout", "schedule", "player", "settings")
PERM = {"playlist": "content.write", "layout": "content.write", "schedule": "schedules.write", "player": "players.manage", "settings": "system.manage"}


def _ser_v(v: ConfigVersion, data: bool = False) -> dict[str, Any]:
    d = {"id": v.id, "entity_type": v.entity_type, "entity_id": v.entity_id, "version": v.version, "name": v.name,
         "actor": v.actor, "note": v.note, "created_at": iso(v.created_at)}
    if data:
        d["data"] = v.data
    return d


@router.get("/history", dependencies=[feat("history")])
def history_recent(limit: int = 50, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return [_ser_v(v) for v in db.scalars(select(ConfigVersion).order_by(ConfigVersion.id.desc()).limit(max(1, min(limit, 500))))]


@router.get("/history/{entity_type}/{entity_id}", dependencies=[feat("history")])
def history_list(entity_type: str, entity_id: str, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    if entity_type not in HISTORY_TYPES:
        raise HTTPException(404, "Not found")
    rows = db.scalars(select(ConfigVersion).where(ConfigVersion.entity_type == entity_type, ConfigVersion.entity_id == entity_id)
                      .order_by(ConfigVersion.version.desc()))
    return [_ser_v(v) for v in rows]


@router.get("/history/versions/{vid}", dependencies=[feat("history")])
def history_get(vid: int, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return _ser_v(get_or_404(db, ConfigVersion, vid, "Version"), data=True)


@router.get("/history/diff", dependencies=[feat("history")])
def history_diff(a: int, b: int | None = None, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    """Changes from version a to version b (or to what is saved now when b is left out)."""
    va = get_or_404(db, ConfigVersion, a, "Version")
    if b is not None:
        vb = get_or_404(db, ConfigVersion, b, "Version")
        if (vb.entity_type, vb.entity_id) != (va.entity_type, va.entity_id):
            raise HTTPException(422, "Both versions must be of the same thing")
        after, label = vb.data, f"version {vb.version}"
    else:
        snap = snapshot(db, va.entity_type, va.entity_id)
        if snap is None:
            raise HTTPException(404, "That item no longer exists")
        import json
        after, label = json.loads(json.dumps(snap[1], default=str)), "now"
    return {"from": f"version {va.version}", "to": label, "changes": extras.diff(va.data, after)}


@router.post("/history/versions/{vid}/restore", dependencies=[feat("history")])
def history_restore(vid: int, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    """Save this version again through the normal save (checks, approvals and history all apply)."""
    v = get_or_404(db, ConfigVersion, vid, "Version")
    if not actor.can(PERM[v.entity_type]):
        raise HTTPException(403, "You don't have permission to change this")
    from . import content, players, schedules, system
    d = dict(v.data)
    if v.entity_type == "playlist":
        get_or_404(db, Playlist, int(v.entity_id), "Playlist")
        content.update_playlist(int(v.entity_id), content.PlaylistIn.model_validate(d), actor, db)
    elif v.entity_type == "layout":
        lay = get_or_404(db, Layout, int(v.entity_id), "Layout")
        d["thumbnail"] = lay.thumbnail
        content.update_layout(int(v.entity_id), content.LayoutIn.model_validate(d), None, actor, db)
    elif v.entity_type == "schedule":
        schedules.update_schedule(int(v.entity_id), schedules.ScheduleIn.model_validate(d), actor, db)
    elif v.entity_type == "player":
        players.update_player(v.entity_id, players.PlayerPatch.model_validate(d), actor, db)
    elif v.entity_type == "settings":
        system.put_settings(system.SettingsIn(values={k: val for k, val in d.items() if k in DEFAULTS}), actor, db)
    audit(db, actor, "history.restore", v.entity_type, v.entity_id, {"version": v.version})
    db.commit()
    return {"ok": True, "restored": _ser_v(v)}


# ================================================================== themes and ambient  [ambient]

class ThemeIn(BaseModel):
    colours: dict[str, str] = Field(default_factory=dict)


def _clean_theme(c: dict[str, str]) -> dict[str, str]:
    bad = [k for k, v in c.items() if k not in extras.THEME_DEFAULT or not extras.HEX.match(v or "")]
    if bad:
        raise HTTPException(422, f"Use names {', '.join(extras.THEME_DEFAULT)} with colours like #1f4fd1 (problem with: {', '.join(bad)})")
    return {k: v.lower() for k, v in c.items()}


@router.get("/theme", dependencies=[feat("ambient")])
def get_theme(site_id: int | None = None, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    site = db.get(Site, site_id) if site_id else None
    return {"theme": extras.theme(db, site.options if site else None), "server": get_setting(db, extras.THEME_KEY) or {},
            "site": ((site.options or {}).get("theme") or {}) if site else None, "defaults": extras.THEME_DEFAULT,
            "names": list(extras.THEME_DEFAULT)}


@router.put("/theme", dependencies=[feat("ambient")])
def put_theme(body: ThemeIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    set_setting(db, extras.THEME_KEY, _clean_theme(body.colours))
    audit(db, actor, "theme.update", "settings", None, body.colours)
    db.commit()
    content_changed(db)
    return get_theme(None, actor, db)


@router.put("/theme/sites/{site_id}", dependencies=[feat("ambient")])
def put_site_theme(site_id: int, body: ThemeIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    s = get_or_404(db, Site, site_id, "Site")
    opts = dict(s.options or {})
    if body.colours:
        opts["theme"] = _clean_theme(body.colours)
    else:
        opts.pop("theme", None)
    s.options = opts
    audit(db, actor, "theme.site", "site", s.id, body.colours)
    db.commit()
    content_changed(db)
    return get_theme(site_id, actor, db)


@router.get("/ambient", dependencies=[feat("ambient")])
def get_ambient(actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return {**extras.AMBIENT_DEFAULT, **(get_setting(db, extras.AMBIENT_KEY) or {})}


@router.put("/ambient", dependencies=[feat("ambient")])
def put_ambient(body: dict[str, Any], actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    a = _err(extras.clean_ambient, body)
    set_setting(db, extras.AMBIENT_KEY, a)
    audit(db, actor, "ambient.update", "settings", None, a)
    db.commit()
    content_changed(db)
    return a


@router.put("/ambient/players/{player_id}", dependencies=[feat("ambient")])
def put_player_ambient(player_id: str, body: dict[str, Any], actor: Actor = Depends(require("players.manage")), db: Session = Depends(get_db)):
    """A screen's own ambient settings; send {} to follow the server-wide ones."""
    p = get_or_404(db, Player, player_id, "Player")
    opts = dict(p.options or {})
    if body:
        opts["ambient"] = _err(extras.clean_ambient, body)
    else:
        opts.pop("ambient", None)
    p.options = opts
    db.commit()
    content_changed(db)
    return extras.ambient_for(db, p)


# ================================================================== beacons  [beacons]

class BeaconRulesIn(BaseModel):
    rules: list[dict[str, Any]] = Field(default_factory=list, max_length=200)


class Sighting(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    rssi: int = Field(default=-60, ge=-130, le=20)


class SightingsIn(BaseModel):
    beacons: list[Sighting] = Field(default_factory=list, max_length=100)


class ScannerIn(SightingsIn):
    player_id: str


@router.get("/beacons/rules", dependencies=[feat("beacons")])
def get_beacon_rules(actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return {"rules": get_setting(db, extras.BEACON_KEY) or []}


@router.put("/beacons/rules", dependencies=[feat("beacons")])
def put_beacon_rules(body: BeaconRulesIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    rules = [_err(extras.clean_beacon_rule, r) for r in body.rules]
    set_setting(db, extras.BEACON_KEY, rules)
    audit(db, actor, "beacons.update", "settings", None, {"rules": len(rules)})
    db.commit()
    return {"rules": rules}


def _sightings(db: Session, p: Player, body: SightingsIn) -> dict[str, Any]:
    if not features.is_on(db, "beacons"):
        raise HTTPException(404, "Not found")
    shown = extras.handle_sightings(db, p, [b.model_dump() for b in body.beacons])
    db.commit()
    return {"shown": shown}


@device.post("/device/beacons")
def device_beacons(body: SightingsIn, player: Player = Depends(current_device), db: Session = Depends(get_db)):
    """Beacons the screen's own Bluetooth scanner can see (Android and Electron players with a scanner)."""
    return _sightings(db, player, body)


@router.post("/beacons/sighting", dependencies=[feat("beacons")])
def beacon_sighting(body: ScannerIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    """From a separate scanner (a Raspberry Pi, ESP32 or gateway) using an API key."""
    return _sightings(db, get_or_404(db, Player, body.player_id, "Player"), body)


@router.post("/beacons/simulate", dependencies=[feat("beacons")])
def beacon_simulate(body: ScannerIn, actor: Actor = Depends(require("display.control")), db: Session = Depends(get_db)):
    """SimBeacon: pretend these beacons were seen, to try rules without any hardware."""
    r = _sightings(db, get_or_404(db, Player, body.player_id, "Player"), body)
    return {**r, "simulated": True}
