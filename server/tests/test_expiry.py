"""Content expiry: players get expiry times, expired content leaves manifests, and the weekly digest."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from conftest import dev, pair_player, upload_png
from signmaster import expiry, notify


def _iso(dt):
    return dt.isoformat().replace("+00:00", "Z")


def _setup(admin):
    pid, tok = pair_player(admin, "Lobby")
    m = upload_png(admin)
    lay = admin.post("/api/v1/layouts", json={"name": "Winter sale", "document": {"elements": []}}).json()
    pl = admin.post("/api/v1/playlists", json={"name": "Main", "items": [
        {"item_type": "media", "media_id": m["id"], "duration_ms": 8000},
        {"item_type": "layout", "layout_id": lay["id"]}]}).json()
    r = admin.post("/api/v1/schedules", json={"name": "All day", "content_type": "playlist", "playlist_id": pl["id"],
                                              "start_date": "2026-01-01", "player_ids": [pid]})
    assert r.status_code == 201, r.text
    return pid, tok, m, lay, pl


def test_players_get_expiry_times_and_expired_content_drops_out(admin):
    pid, tok, m, lay, pl = _setup(admin)
    soon = datetime.now(timezone.utc) + timedelta(days=2)
    assert admin.patch(f"/api/v1/media/{m['id']}", json={"expires_at": _iso(soon)}).status_code == 200
    body = {"name": "Winter sale", "document": {"elements": []}, "expires_at": _iso(soon)}
    r = admin.put(f"/api/v1/layouts/{lay['id']}", json=body)
    assert r.status_code == 200 and r.json()["expires_at"].startswith(soon.strftime("%Y-%m-%dT%H:%M"))
    # A save that leaves expires_at out (the Studio's autosave of an older page) keeps it.
    r = admin.put(f"/api/v1/layouts/{lay['id']}", json={"name": "Winter sale", "document": {"elements": []}})
    assert r.json()["expires_at"] is not None

    man = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    ms = int(soon.timestamp() * 1000)
    assert abs(man["media"][str(m["id"])]["expires_ms"] - ms) < 1000
    assert abs(man["layouts"][str(lay["id"])]["expires_ms"] - ms) < 1000

    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    admin.put(f"/api/v1/layouts/{lay['id']}", json={**body, "expires_at": _iso(past)})
    admin.patch(f"/api/v1/media/{m['id']}", json={"expires_at": _iso(past)})
    man = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    assert str(lay["id"]) not in man["layouts"] and str(m["id"]) not in man["media"]
    assert man["playlists"][str(pl["id"])]["items"] == []

    # Clearing the date brings it back.
    admin.put(f"/api/v1/layouts/{lay['id']}", json={**body, "expires_at": None})
    man = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()
    assert man["layouts"][str(lay["id"])]["expires_ms"] is None


def test_report_lists_upcoming_expired_and_pending(admin):
    pid, tok, m, lay, pl = _setup(admin)
    now = datetime.now(timezone.utc)
    admin.patch(f"/api/v1/media/{m['id']}", json={"expires_at": _iso(now - timedelta(days=2))})
    admin.put(f"/api/v1/layouts/{lay['id']}", json={"name": "Winter sale", "document": {"elements": []},
                                                    "expires_at": _iso(now + timedelta(days=3))})
    admin.post("/api/v1/schedules", json={"name": "Christmas", "content_type": "playlist", "playlist_id": pl["id"],
                                          "start_date": "2026-01-01", "end_date": (now + timedelta(days=5)).date().isoformat(),
                                          "player_ids": [pid]})
    other = admin.post("/api/v1/layouts", json={"name": "Draft menu", "document": {"elements": []}}).json()
    from signmaster.db import SessionLocal
    from signmaster.models import Layout
    with SessionLocal() as db:
        db.get(Layout, other["id"]).approval_status = "pending"
        db.commit()

    r = admin.get("/api/v1/content/expiring?days=7").json()
    assert [(x["kind"], x["name"]) for x in r["upcoming"]] == [("layout", "Winter sale"), ("schedule", "Christmas")]
    assert r["upcoming"][0]["used_in"] == ["playlist Main"]
    assert [(x["kind"], x["used_in"]) for x in r["expired"]] == [("media", ["playlist Main"])]
    assert [(x["kind"], x["name"]) for x in r["pending"]] == [("layout", "Draft menu")]

    with SessionLocal() as db:
        msg = expiry.digest(db, now, "https://signs.example.com/")
        lines = expiry.summary_lines(db, now)
    text = msg.text()
    assert "Winter sale (layout)" in text and "Christmas (schedule)" in text
    assert "red (media), still in playlist Main" in text and "Draft menu" in text
    assert lines == ["1 item waiting for approval."]


def test_no_digest_when_nothing_to_report(admin):
    from signmaster.db import SessionLocal
    with SessionLocal() as db:
        assert expiry.digest(db, datetime.now(timezone.utc), None) is None
        assert expiry.summary_lines(db, datetime.now(timezone.utc)) == []


def test_monday_digest_goes_to_channels_that_want_it(admin, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "transport", httpx.MockTransport(lambda req: (sent.append(req), httpx.Response(200))[1]))
    monkeypatch.setattr(notify, "SYNC", True)
    admin.put("/api/v1/settings", json={"values": {"default_timezone": "UTC"}})
    admin.post("/api/v1/notifications/channels", json={"name": "Marketing", "kind": "slack", "events": ["weekly_digest"], "daily_hour": 8,
                                                       "config": {"webhook_url": "https://hooks.slack.com/services/T/B/xyz"}})
    pid, tok, m, lay, pl = _setup(admin)
    monday = datetime(2026, 12, 14, 9, 0, tzinfo=timezone.utc)
    admin.patch(f"/api/v1/media/{m['id']}", json={"expires_at": _iso(monday + timedelta(days=2))})
    from signmaster.db import SessionLocal
    with SessionLocal() as db:
        assert notify.tick(db, monday - timedelta(days=1)) == 0  # Sunday
        assert notify.tick(db, monday) == 1
        assert notify.tick(db, monday + timedelta(hours=2)) == 0  # once per Monday
    body = json.loads(sent[-1].content)
    assert "content ending" in body["text"] and "red (media)" in json.dumps(body)
