"""Outbound alerts: email, Teams, Slack, SMS, offline timers, daily summaries and event notices."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs

import httpx
import pytest

from conftest import dev, pair_player
from signmaster import notify


class Recorder:
    def __init__(self, status=200):
        self.requests: list[httpx.Request] = []
        self.status = status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, json={"sid": "SM1"} if "twilio" in request.url.host else {"ok": True})


class FakeSMTP:
    sent: list = []
    calls: list = []

    def __init__(self, host, port, **kw):
        FakeSMTP.calls.append(("connect", host, port))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        FakeSMTP.calls.append(("starttls",))

    def login(self, u, p):
        FakeSMTP.calls.append(("login", u, p))

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


@pytest.fixture
def rec(monkeypatch):
    r = Recorder()
    monkeypatch.setattr(notify, "transport", httpx.MockTransport(r))
    monkeypatch.setattr(notify, "smtp_factory", FakeSMTP)
    monkeypatch.setattr(notify, "SYNC", True)
    FakeSMTP.sent, FakeSMTP.calls = [], []
    return r


def _db():
    from signmaster.db import SessionLocal
    return SessionLocal()


SLACK = {"name": "Ops Slack", "kind": "slack", "config": {"webhook_url": "https://hooks.slack.com/services/T/B/xyz"},
         "events": ["player_offline", "emergency", "daily_summary"], "offline_minutes": 5}


def test_channel_validation_and_secret_masking(admin, rec):
    bad = admin.post("/api/v1/notifications/channels", json={**SLACK, "config": {"webhook_url": "http://x"}})
    assert bad.status_code == 422
    assert admin.post("/api/v1/notifications/channels", json={"name": "e", "kind": "email", "config": {"to": []}}).status_code == 422
    assert admin.post("/api/v1/notifications/channels", json={**SLACK, "events": ["nope"]}).status_code == 422
    r = admin.post("/api/v1/notifications/channels", json=SLACK)
    assert r.status_code == 201, r.text
    ch = r.json()
    assert ch["config"]["webhook_url"] == "********"
    # saving the masked value keeps the stored secret
    r = admin.patch(f"/api/v1/notifications/channels/{ch['id']}", json={"config": {"webhook_url": "********"}, "offline_minutes": 15})
    assert r.status_code == 200 and r.json()["offline_minutes"] == 15
    with _db() as db:
        raw = db.execute(__import__("sqlalchemy").text("SELECT config FROM notify_channels")).scalar()
        assert "hooks.slack.com" not in str(raw)
        from signmaster.models import NotifyChannel
        assert db.get(NotifyChannel, ch["id"]).config["webhook_url"].startswith("https://hooks.slack.com")
    assert admin.post(f"/api/v1/notifications/channels/{ch['id']}/test").json() == {"ok": True}
    body = json.loads(rec.requests[-1].content)
    assert body["text"] == "Test message from SIGNMASTER"


def test_teams_card_and_sms(admin, rec):
    t = admin.post("/api/v1/notifications/channels", json={"name": "Teams", "kind": "teams", "events": ["emergency"],
                                                           "config": {"webhook_url": "https://example.webhook.office.com/abc"}}).json()
    s = admin.post("/api/v1/notifications/channels", json={"name": "Duty phone", "kind": "sms", "events": ["emergency"],
                   "config": {"account_sid": "AC123", "auth_token": "tok", "from_number": "+61400000000",
                              "to": "+61411111111, +61422222222"}}).json()
    assert s["config"]["to"] == ["+61411111111", "+61422222222"] and s["config"]["auth_token"] == "********"
    pid, _ = pair_player(admin, "Lobby")
    r = admin.post("/api/v1/broadcasts", json={"title": "Evacuate", "message": "Leave now", "level": "evacuation", "scope": "all"})
    assert r.status_code == 201, r.text
    teams = [q for q in rec.requests if "office.com" in q.url.host]
    sms = [q for q in rec.requests if "twilio" in q.url.host]
    assert len(teams) == 1 and len(sms) == 2
    card = json.loads(teams[0].content)["attachments"][0]["content"]
    assert card["type"] == "AdaptiveCard" and any("Evacuate" in b["text"] for b in card["body"])
    form = parse_qs(sms[0].content.decode())
    assert form["From"] == ["+61400000000"] and "Evacuate" in form["Body"][0]
    assert sms[0].headers["authorization"].startswith("Basic ")
    admin.post(f"/api/v1/broadcasts/{r.json()['id']}/clear")
    assert any("Cleared" in json.dumps(json.loads(q.content)) for q in rec.requests if "office.com" in q.url.host)


def test_email_via_smtp(admin, rec):
    r = admin.put("/api/v1/notifications/smtp", json={"host": "smtp.example.com", "port": 587, "security": "starttls",
                                                       "username": "alerts", "password": "pw", "from_addr": "signs@example.com"})
    assert r.status_code == 200 and r.json()["password"] == "********"
    assert "_smtp" not in admin.get("/api/v1/settings").json()
    ch = admin.post("/api/v1/notifications/channels", json={"name": "Facilities", "kind": "email",
                                                            "config": {"to": ["fm@example.com"]}, "events": ["daily_summary"]}).json()
    assert admin.post(f"/api/v1/notifications/channels/{ch['id']}/summary").status_code == 200
    assert ("starttls",) in FakeSMTP.calls and ("login", "alerts", "pw") in FakeSMTP.calls
    msg = FakeSMTP.sent[-1]
    assert msg["Subject"] == "Your screens today" and msg["To"] == "fm@example.com"
    assert "No screens paired yet." in msg.get_body(("plain",)).get_content()


def test_failures_are_logged_not_raised(admin, monkeypatch):
    monkeypatch.setattr(notify, "transport", httpx.MockTransport(Recorder(status=500)))
    ch = admin.post("/api/v1/notifications/channels", json=SLACK).json()
    r = admin.post(f"/api/v1/notifications/channels/{ch['id']}/test")
    assert r.status_code == 502
    log = admin.get("/api/v1/notifications/log").json()
    assert log[0]["ok"] is False and "500" in log[0]["error"]
    assert admin.get("/api/v1/notifications/channels").json()[0]["last_status"] == "error"


def test_offline_after_n_minutes_then_back_online(admin, rec):
    admin.post("/api/v1/notifications/channels", json={**SLACK, "events": ["player_offline"]})
    pid, tok = pair_player(admin, "Café board")
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={})
    from signmaster.models import Player
    now = datetime.now(timezone.utc)
    with _db() as db:
        db.get(Player, pid).last_heartbeat_at = now - timedelta(minutes=3)
        db.commit()
        assert notify.tick(db, now) == 0  # offline, but not yet for 5 minutes
        db.get(Player, pid).last_heartbeat_at = now - timedelta(minutes=6)
        db.commit()
        assert notify.tick(db, now) >= 1
        assert notify.tick(db, now + timedelta(minutes=1)) == 0  # once per outage
    texts = [json.loads(q.content)["text"] for q in rec.requests]
    assert "Café board is offline" in texts
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={})
    with _db() as db:
        notify.tick(db, datetime.now(timezone.utc))
    assert "Café board is back online" in [json.loads(q.content)["text"] for q in rec.requests]


def test_site_filter(admin, rec):
    other = admin.post("/api/v1/sites", json={"name": "Warehouse"}).json()
    admin.post("/api/v1/notifications/channels", json={**SLACK, "events": ["player_offline"], "site_ids": [other["id"]]})
    pid, tok = pair_player(admin, "HQ screen")  # on the first site, not the warehouse
    admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={})
    from signmaster.models import Player
    with _db() as db:
        db.get(Player, pid).last_heartbeat_at = datetime.now(timezone.utc) - timedelta(hours=1)
        db.commit()
        assert notify.tick(db) == 0


def test_daily_summary_once_a_day_after_its_hour(admin, rec):
    admin.put("/api/v1/settings", json={"values": {"default_timezone": "UTC", "public_url": "https://signs.example.com"}})
    admin.post("/api/v1/notifications/channels", json={**SLACK, "events": ["daily_summary"], "daily_hour": 9})
    with _db() as db:
        early = datetime(2026, 12, 9, 8, 30, tzinfo=timezone.utc)
        assert notify.tick(db, early) == 0
        assert notify.tick(db, early + timedelta(hours=1)) == 1
        assert notify.tick(db, early + timedelta(hours=5)) == 0
        assert notify.tick(db, early + timedelta(days=1, hours=1)) == 1
    body = json.loads(rec.requests[-1].content)
    assert body["text"] == "Your screens today" and "https://signs.example.com/" in json.dumps(body)


def test_disabled_channel_and_permissions(admin, rec):
    from conftest import login_as, make_user
    ch = admin.post("/api/v1/notifications/channels", json={**SLACK, "enabled": False}).json()
    admin.post("/api/v1/broadcasts", json={"title": "Hello", "level": "info", "scope": "all"})
    assert rec.requests == []
    make_user(admin, "eddie", "editor")
    login_as(admin, "eddie", "Passw0rdLong")
    assert admin.get("/api/v1/notifications/channels").status_code == 403
    assert admin.delete(f"/api/v1/notifications/channels/{ch['id']}").status_code == 403
