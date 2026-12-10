"""Outbound alerts: email (SMTP), Microsoft Teams, Slack and SMS (Twilio).

Channels choose which notices they get:
  player_offline     a screen has been offline for the channel's N minutes (and when it's back)
  health             player health alerts (storage, frame rate, frozen video, not playing...)
  emergency          emergency messages shown and cleared
  deployment_failed  a player couldn't apply new content
  daily_summary      one message a day at the channel's hour (server time zone)
  weekly_digest      Monday morning: content expiring soon and content waiting for approval
"""
from __future__ import annotations

import logging
import smtplib
import ssl
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from html import escape
from typing import Any, Callable
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import secretbox
from .config import get_settings
from .db import session_scope
from .models import Alert, NotifyChannel, NotifyLog, PlaybackEvent, Player, Site

log = logging.getLogger("signmaster.notify")

KINDS = ("email", "teams", "slack", "sms")
EVENTS = ("player_offline", "health", "emergency", "deployment_failed", "call_staff", "daily_summary", "weekly_digest")
SMTP_KEY = "_smtp"
SMTP_DEFAULT: dict[str, Any] = {"host": "", "port": 587, "security": "starttls", "username": "", "password": "",
                                "from_addr": ""}

# Tests swap these: an httpx.MockTransport, a fake SMTP class, and synchronous delivery.
transport: httpx.BaseTransport | None = None
smtp_factory: Callable[..., Any] | None = None
SYNC = False


class NotifyError(Exception):
    pass


@dataclass
class Message:
    title: str
    lines: list[str] = field(default_factory=list)
    level: str = "info"  # info|ok|warning|critical
    link: str | None = None

    def text(self) -> str:
        body = "\n".join(self.lines)
        return f"{self.title}\n\n{body}" + (f"\n\n{self.link}" if self.link else "")


# ---------------------------------------------------------------- settings
def load_smtp(db: Session) -> dict[str, Any]:
    from .store import get_setting
    cfg = {**SMTP_DEFAULT, **(get_setting(db, SMTP_KEY) or {})}
    try:
        cfg["password"] = secretbox.decrypt(cfg.get("password") or "")
    except secretbox.SecretKeyError:
        cfg["password"] = ""
    return cfg


def save_smtp(db: Session, values: dict[str, Any]) -> dict[str, Any]:
    from .store import set_setting
    cur = load_smtp(db)
    for k in SMTP_DEFAULT:
        if k in values and not (k == "password" and values[k] in (None, "********")):
            cur[k] = values[k]
    if cur["security"] not in ("starttls", "ssl", "none"):
        raise NotifyError("Security must be starttls, ssl or none")
    cur["port"] = int(cur["port"] or 587)
    set_setting(db, SMTP_KEY, {**cur, "password": secretbox.encrypt(cur["password"]) if cur["password"] else ""})
    return public_smtp(cur)


def public_smtp(cfg: dict[str, Any]) -> dict[str, Any]:
    return {**cfg, "password": "********" if cfg.get("password") else ""}


def validate_channel(kind: str, cfg: dict[str, Any]) -> None:
    if kind not in KINDS:
        raise NotifyError(f"Kind must be one of {', '.join(KINDS)}")
    if kind == "email":
        to = cfg.get("to") or []
        if not to or not all("@" in str(a) for a in to):
            raise NotifyError("Add at least one email address")
    elif kind in ("teams", "slack"):
        url = str(cfg.get("webhook_url") or "")
        if not url.startswith("https://"):
            raise NotifyError("Paste the channel's https webhook address")
    elif kind == "sms":
        if not (cfg.get("account_sid") and cfg.get("auth_token") and cfg.get("from_number") and cfg.get("to")):
            raise NotifyError("SMS needs a Twilio account SID, auth token, sending number and at least one phone number")


# ---------------------------------------------------------------- transports
def _client() -> httpx.Client:
    return httpx.Client(timeout=15, transport=transport)


_EMOJI_FREE_LEVEL = {"critical": "Urgent", "warning": "Attention", "ok": "Resolved", "info": "Update"}
_COLOR = {"critical": "#e0434b", "warning": "#e07b12", "ok": "#1f9d61", "info": "#4b47c9"}


def send_email(db: Session, cfg: dict[str, Any], msg: Message) -> None:
    smtp = load_smtp(db)
    if not smtp["host"] or not smtp["from_addr"]:
        raise NotifyError("Set up the email server first (Notifications → Email server)")
    em = EmailMessage()
    em["Subject"] = msg.title
    em["From"] = smtp["from_addr"]
    em["To"] = ", ".join(cfg.get("to") or [])
    em.set_content(msg.text())
    items = "".join(f"<li>{escape(l)}</li>" for l in msg.lines)
    link = f'<p><a href="{escape(msg.link)}">Open SIGNMASTER</a></p>' if msg.link else ""
    em.add_alternative(
        f'<div style="font-family:system-ui,sans-serif;color:#24204a">'
        f'<p style="margin:0 0 6px;color:{_COLOR.get(msg.level, "#4b47c9")};font-weight:700">'
        f'{_EMOJI_FREE_LEVEL.get(msg.level, "Update")}</p><h2 style="margin:0 0 12px">{escape(msg.title)}</h2>'
        f'<ul style="padding-left:18px;line-height:1.5">{items}</ul>{link}</div>', subtype="html")
    factory = smtp_factory or (smtplib.SMTP_SSL if smtp["security"] == "ssl" else smtplib.SMTP)
    kwargs: dict[str, Any] = {"timeout": 20}
    if smtp["security"] == "ssl" and smtp_factory is None:
        kwargs["context"] = ssl.create_default_context()
    with factory(smtp["host"], smtp["port"], **kwargs) as s:
        if smtp["security"] == "starttls":
            s.starttls(context=ssl.create_default_context())
        if smtp["username"]:
            s.login(smtp["username"], smtp["password"])
        s.send_message(em)


def send_teams(cfg: dict[str, Any], msg: Message) -> None:
    body: list[dict[str, Any]] = [
        {"type": "TextBlock", "text": _EMOJI_FREE_LEVEL.get(msg.level, "Update"), "weight": "Bolder",
         "color": {"critical": "Attention", "warning": "Warning", "ok": "Good"}.get(msg.level, "Accent")},
        {"type": "TextBlock", "text": msg.title, "size": "Large", "weight": "Bolder", "wrap": True}]
    body += [{"type": "TextBlock", "text": l, "wrap": True, "spacing": "Small"} for l in msg.lines]
    card: dict[str, Any] = {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
                            "version": "1.4", "body": body}
    if msg.link:
        card["actions"] = [{"type": "Action.OpenUrl", "title": "Open SIGNMASTER", "url": msg.link}]
    payload = {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive",
                                                   "content": card}]}
    with _client() as c:
        r = c.post(cfg["webhook_url"], json=payload)
    if r.status_code >= 300:
        raise NotifyError(f"Teams answered {r.status_code}: {r.text[:200]}")


def send_slack(cfg: dict[str, Any], msg: Message) -> None:
    lines = "\n".join(f"• {l}" for l in msg.lines)
    link = f"\n<{msg.link}|Open SIGNMASTER>" if msg.link else ""
    payload = {"text": msg.title, "blocks": [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"*{msg.title}*\n{lines}{link}"}}]}
    with _client() as c:
        r = c.post(cfg["webhook_url"], json=payload)
    if r.status_code >= 300:
        raise NotifyError(f"Slack answered {r.status_code}: {r.text[:200]}")


def send_sms(cfg: dict[str, Any], msg: Message) -> None:
    text = msg.title + (": " + "; ".join(msg.lines) if msg.lines else "")
    text = text[:300] + ("…" if len(text) > 300 else "")
    url = f"https://api.twilio.com/2010-04-01/Accounts/{cfg['account_sid']}/Messages.json"
    errors = []
    with _client() as c:
        for to in cfg.get("to") or []:
            r = c.post(url, data={"To": to, "From": cfg["from_number"], "Body": text},
                       auth=(cfg["account_sid"], cfg["auth_token"]))
            if r.status_code >= 300:
                errors.append(f"{to}: {r.status_code} {r.text[:120]}")
    if errors:
        raise NotifyError("; ".join(errors))


def send(db: Session, ch: NotifyChannel, msg: Message) -> None:
    validate_channel(ch.kind, ch.config or {})
    if ch.kind == "email":
        send_email(db, ch.config, msg)
    elif ch.kind == "teams":
        send_teams(ch.config, msg)
    elif ch.kind == "slack":
        send_slack(ch.config, msg)
    else:
        send_sms(ch.config, msg)


def deliver(db: Session, ch: NotifyChannel, event: str, msg: Message, key: str | None = None) -> NotifyLog | None:
    """Send and record. With a key, a second delivery for the same key is skipped."""
    if key and db.scalar(select(NotifyLog.id).where(NotifyLog.channel_id == ch.id, NotifyLog.key == key)):
        return None
    entry = NotifyLog(channel_id=ch.id, event=event, key=key, title=msg.title[:300])
    try:
        send(db, ch, msg)
        entry.ok, ch.last_status, ch.last_error = True, "ok", None
    except Exception as exc:  # any transport failure is recorded, never raised into the caller
        entry.ok, entry.error = False, str(exc)[:500]
        ch.last_status, ch.last_error = "error", str(exc)[:500]
        log.warning("notification to %s failed: %s", ch.name, exc)
    ch.last_sent_at = datetime.now(timezone.utc)
    db.add(entry)
    try:
        db.flush()
    except IntegrityError:  # another worker recorded the same key first
        db.rollback()
        return None
    return entry


# ---------------------------------------------------------------- helpers
def _link(db: Session, path: str = "/") -> str | None:
    from .store import get_setting
    base = (get_setting(db, "public_url") or "").strip().rstrip("/")
    return base + path if base else None


def _tz(db: Session) -> ZoneInfo:
    from .store import get_setting
    try:
        return ZoneInfo(get_setting(db, "default_timezone") or get_settings().timezone)
    except Exception:
        return ZoneInfo("UTC")


_ANY = object()


def _local_now(db: Session, site_id: Any = None, now: datetime | None = None) -> datetime:
    """Now on the clock of the site (when it has a timezone), else the server's default timezone."""
    now = now or datetime.now(timezone.utc)
    if isinstance(site_id, int):
        site = db.get(Site, site_id)
        if site is not None and getattr(site, "timezone", None):
            try:
                return now.astimezone(ZoneInfo(site.timezone))
            except Exception:
                pass
    return now.astimezone(_tz(db))


def _hears(db: Session, ch: NotifyChannel, kind: str, site_id: Any, level: str, now: datetime | None = None) -> bool:
    """With alert routing on and a rule matching, the rules choose the channels; otherwise each
    channel's own alert choices and sites apply."""
    from .extras import route_targets
    targets = route_targets(db, kind, None if site_id is _ANY else site_id, level, _local_now(db, site_id, now))
    if targets is None:
        return _wants(ch, kind, site_id)
    return ch.enabled and ch.id in targets


def _routing(db: Session) -> bool:
    from . import features
    from .store import get_setting
    return features.is_on(db, "alert_routing") and bool(get_setting(db, "alert_routes"))


def _wants(ch: NotifyChannel, event: str, site_id: Any = _ANY) -> bool:
    """Site-limited channels only hear about players at their sites (not unassigned ones);
    notices that aren't about one player (emergencies, summaries) go to every channel."""
    if not ch.enabled or event not in (ch.events or []):
        return False
    return not ch.site_ids or site_id is _ANY or site_id in ch.site_ids


def _channels(db: Session) -> list[NotifyChannel]:
    return list(db.scalars(select(NotifyChannel).where(NotifyChannel.enabled.is_(True))))


def _ago(delta: timedelta) -> str:
    m = int(delta.total_seconds() // 60)
    if m < 60:
        return f"{m} minute{'s' if m != 1 else ''}"
    h, m = divmod(m, 60)
    return f"{h} h {m} min" if m else f"{h} hour{'s' if h != 1 else ''}"


# ---------------------------------------------------------------- timed notices
def tick(db: Session, now: datetime | None = None) -> int:
    """Offline screens, back-online notices, daily summaries and weekly digests. Returns sends."""
    chans = _channels(db)
    if not chans:
        return 0
    now = now or datetime.now(timezone.utc)
    sent = 0
    cutoff = now - timedelta(seconds=get_settings().offline_after_seconds)
    players = list(db.scalars(select(Player).where(Player.revoked_at.is_(None), Player.last_heartbeat_at.is_not(None))))
    offline = [p for p in players if p.last_heartbeat_at < cutoff]
    by_id = {p.id: p for p in players}
    local = now.astimezone(_tz(db))
    routing = _routing(db)
    for ch in chans:
        if "player_offline" in (ch.events or []) or routing:
            sent += _outages(db, ch, offline, now, local)
            for p in offline:
                if not _hears(db, ch, "player_offline", p.site_id, "warning", now):
                    continue
                gone = now - p.last_heartbeat_at
                if gone < timedelta(minutes=max(1, ch.offline_minutes)):
                    continue
                key = f"offline:{p.id}:{int(p.last_heartbeat_at.timestamp())}"
                when = p.last_heartbeat_at.astimezone(local.tzinfo)
                since = f"{when:%I:%M %p}".lstrip("0") + f" {when:%a} {when.day} {when:%b}"
                msg = Message(f"{p.name} is offline", [f"No contact for {_ago(gone)}, since {since}.",
                              "Check the screen has power and a network connection."], "warning", _link(db, "/players"))
                if deliver(db, ch, "player_offline", msg, key):
                    sent += 1
            for entry in db.scalars(select(NotifyLog).where(NotifyLog.channel_id == ch.id, NotifyLog.event == "player_offline",
                                                            NotifyLog.resolved.is_(False), NotifyLog.ok.is_(True))):
                pid = (entry.key or "").split(":")[1] if entry.key and entry.key.count(":") >= 2 else None
                p = by_id.get(pid) if pid else None
                if p is None:
                    entry.resolved = True
                elif p.last_heartbeat_at >= cutoff:
                    entry.resolved = True
                    deliver(db, ch, "player_online", Message(f"{p.name} is back online", ["It's reporting again."], "ok",
                                                              _link(db, "/players")))
                    sent += 1
        if _wants(ch, "daily_summary") and local.hour >= ch.daily_hour:
            if deliver(db, ch, "daily_summary", daily_summary(db, ch, now), f"daily:{local.date().isoformat()}"):
                sent += 1
        if _wants(ch, "weekly_digest") and local.weekday() == 0 and local.hour >= ch.daily_hour:
            msg = weekly_digest(db, ch, now)
            if msg and deliver(db, ch, "weekly_digest", msg, f"weekly:{local.date().isoformat()}"):
                sent += 1
    db.commit()
    return sent


def _outages(db: Session, ch: NotifyChannel, offline: list[Player], now: datetime, local: datetime) -> int:
    """With Extra reliability on: several screens offline at one site is one "possible outage" notice,
    not one message per screen. Each screen is recorded as covered, so it isn't sent again singly."""
    from . import features, roadmap
    if not features.is_on(db, "reliability"):
        return 0
    cfg = roadmap.reliability(db)
    due = []
    for p in offline:
        if not _hears(db, ch, "player_offline", p.site_id, "warning", now) or now - p.last_heartbeat_at < timedelta(minutes=max(1, ch.offline_minutes)):
            continue
        key = f"offline:{p.id}:{int(p.last_heartbeat_at.timestamp())}"
        if not db.scalar(select(NotifyLog.id).where(NotifyLog.channel_id == ch.id, NotifyLog.key == key)):
            due.append(p)
    groups, _ = roadmap.group_offline(due, int(cfg["group_outage_min"]))
    sent = 0
    for site_id, ps in groups.items():
        site = db.get(Site, site_id)
        first = min(p.last_heartbeat_at for p in ps)
        names = ", ".join(p.name for p in sorted(ps, key=lambda x: x.name)[:8]) + (" and more" if len(ps) > 8 else "")
        msg = Message(f"Possible outage at {site.name if site else 'a site'}: {len(ps)} screens offline",
                      [f"{names} stopped reporting within minutes of each other, from {first.astimezone(local.tzinfo):%I:%M %p}.".replace(" 0", " "),
                       "Check power and the network at the site before visiting each screen."], "warning", _link(db, "/players"))
        if deliver(db, ch, "player_offline", msg, f"outage:{site_id}:{int(first.timestamp())}"):
            sent += 1
            for p in ps:  # covered by the outage notice; "back online" still reports each one
                db.add(NotifyLog(channel_id=ch.id, event="player_offline", key=f"offline:{p.id}:{int(p.last_heartbeat_at.timestamp())}",
                                 title=f"{p.name} (in outage notice)", ok=True))
            db.flush()
    return sent


def daily_summary(db: Session, ch: NotifyChannel, now: datetime) -> Message:
    cutoff = now - timedelta(seconds=get_settings().offline_after_seconds)
    players = [p for p in db.scalars(select(Player).where(Player.revoked_at.is_(None)))
               if not ch.site_ids or p.site_id in ch.site_ids]
    off = [p for p in players if not p.last_heartbeat_at or p.last_heartbeat_at < cutoff]
    plays = db.scalar(select(func.count(PlaybackEvent.id)).where(PlaybackEvent.started_at >= now - timedelta(hours=24))) or 0
    alerts = db.scalar(select(func.count(Alert.id)).where(Alert.resolved.is_(False))) or 0
    lines = [f"{len(players) - len(off)} of {len(players)} screens online." if players else "No screens paired yet."]
    if off:
        names = ", ".join(p.name for p in off[:8]) + (f" and {len(off) - 8} more" if len(off) > 8 else "")
        lines.append(f"Offline: {names}.")
    lines.append(f"{plays} plays confirmed in the last 24 hours.")
    lines.append("No open alerts." if not alerts else f"{alerts} open alert{'s' if alerts != 1 else ''}.")
    try:
        from .expiry import summary_lines
        lines += summary_lines(db, now)
    except ImportError:
        pass
    level = "warning" if off or alerts else "ok"
    return Message("Your screens today", lines, level, _link(db, "/"))


def weekly_digest(db: Session, ch: NotifyChannel, now: datetime) -> Message | None:
    try:
        from .expiry import digest
    except ImportError:
        return None
    return digest(db, now, _link(db, "/"))


# ---------------------------------------------------------------- event notices
_EVENT_MAP = {"alert.raised": "health", "emergency.activated": "emergency", "emergency.cleared": "emergency",
              "deployment.failed": "deployment_failed", "staff.called": "call_staff"}


def _message_for(db: Session, event: str, data: dict[str, Any]) -> tuple[Message, Any]:
    player = db.get(Player, data["player_id"]) if data.get("player_id") else None
    site = player.site_id if player else None
    name = player.name if player else "A player"
    if event == "alert.raised":
        return Message(f"{name}: {data.get('message', 'health alert')}", ["Opened by the player's health checks."],
                       "warning", _link(db, "/monitoring")), site
    if event == "emergency.activated":
        title = data.get("title") or data.get("name") or "Emergency message"
        lvl = data.get("level") or "critical"
        extra = [f"Showing on {data['players']} screen{'s' if data['players'] != 1 else ''}."] if data.get("players") is not None else []
        return Message(f"Emergency message on screens: {title}", extra or ["Showing now."],
                       "critical" if lvl in ("critical", "evacuation") else "warning", _link(db, "/emergency")), _ANY
    if event == "emergency.cleared":
        title = data.get("title") or "Emergency message"
        return Message(f"Cleared from screens: {title}", ["Screens are back to normal content."], "ok",
                       _link(db, "/emergency")), _ANY
    if event == "staff.called":
        how = {"voice": "by voice", "phone": "from a phone"}.get(data.get("source"), "on the screen")
        note = [f"Note: {data['note']}"] if data.get("note") else []
        return Message(f"Help needed at {name}", [f"Someone asked for staff {how}.", *note], "warning", _link(db, "/staff-calls")), site
    return Message(f"{name} couldn't apply new content", [str(data.get("reason") or "The deployment failed.")],
                   "warning", _link(db, "/deployments")), site


def dispatch_event(event: str, data: dict[str, Any]) -> int:
    kind = _EVENT_MAP.get(event)
    if not kind:
        return 0
    n = 0
    with session_scope() as db:
        chans = [c for c in _channels(db) if kind in (c.events or [])] if not _routing(db) else _channels(db)
        if not chans:
            return 0
        msg, site = _message_for(db, event, data)
        for ch in chans:
            if _hears(db, ch, kind, site, msg.level):
                deliver(db, ch, kind, msg)
                n += 1
    return n


def _on_event(event: str, data: dict[str, Any]) -> None:
    if event not in _EVENT_MAP:
        return
    if SYNC:
        dispatch_event(event, data)
    else:
        threading.Thread(target=dispatch_event, args=(event, data), daemon=True).start()


def install() -> None:
    from .events import hub
    if _on_event not in hub.listeners:
        hub.listeners.append(_on_event)
