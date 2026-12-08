import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from signmaster import integrations

NOW = datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
def fake_api(monkeypatch):
    """Routes integration HTTP calls to a handler instead of the internet."""
    calls = []
    state = {"handler": None}

    def client():
        def handle(req: httpx.Request):
            calls.append(req)
            return state["handler"](req)
        return httpx.Client(transport=httpx.MockTransport(handle))

    monkeypatch.setattr(integrations, "_client", client)
    return calls, state


def test_instagram_renews_when_expiry_is_near(fake_api):
    calls, state = fake_api
    state["handler"] = lambda req: httpx.Response(200, json={"access_token": "IG-NEW", "token_type": "bearer", "expires_in": 5184000})
    cfg = {"access_token": "IG-OLD", "token_expires_at": (NOW + timedelta(days=10)).isoformat()}
    new = integrations.renew_token("instagram", cfg, NOW)
    assert new["access_token"] == "IG-NEW" and "token_renew_error" not in new
    assert new["token_expires_at"] == (NOW + timedelta(seconds=5184000)).isoformat()
    req = calls[0]
    assert req.url.host == "graph.instagram.com" and req.url.params["grant_type"] == "ig_refresh_token"
    assert req.url.params["access_token"] == "IG-OLD"


def test_no_renewal_when_token_has_plenty_of_time_or_kind_unsupported(fake_api):
    calls, state = fake_api
    state["handler"] = lambda req: httpx.Response(500)
    fresh = {"access_token": "T", "token_expires_at": (NOW + timedelta(days=40)).isoformat()}
    assert integrations.renew_token("instagram", fresh, NOW) is None
    recent = {"access_token": "T", "token_renewed_at": (NOW - timedelta(days=2)).isoformat()}
    assert integrations.renew_token("instagram", recent, NOW) is None
    # Page tokens for Instagram Business don't expire; LinkedIn without a refresh token can't renew.
    assert integrations.renew_token("instagram_business", {"access_token": "T"}, NOW) is None
    assert integrations.renew_token("linkedin", {"access_token": "T"}, NOW) is None
    assert calls == []


def test_unknown_expiry_tries_once_then_backs_off_after_failure(fake_api):
    calls, state = fake_api
    state["handler"] = lambda req: httpx.Response(400, json={"error": {"message": "token too new"}})
    new = integrations.renew_token("instagram", {"access_token": "T"}, NOW)
    assert new["access_token"] == "T" and "400" in new["token_renew_error"]
    assert integrations.renew_token("instagram", new, NOW + timedelta(hours=2)) is None   # backing off
    state["handler"] = lambda req: httpx.Response(200, json={"access_token": "T2", "expires_in": 5184000})
    again = integrations.renew_token("instagram", new, NOW + timedelta(hours=13))
    assert again["access_token"] == "T2" and "token_renew_error" not in again
    assert len(calls) == 2


def test_linkedin_refresh_token_flow(fake_api):
    calls, state = fake_api
    state["handler"] = lambda req: httpx.Response(200, json={
        "access_token": "LI-NEW", "expires_in": 5183999, "refresh_token": "RT-NEW", "refresh_token_expires_in": 31535999})
    cfg = {"organization_id": "123", "access_token": "LI-OLD", "refresh_token": "RT-OLD", "client_id": "cid",
           "client_secret": "cs", "token_expires_at": (NOW + timedelta(days=3)).isoformat()}
    new = integrations.renew_token("linkedin", cfg, NOW)
    assert new["access_token"] == "LI-NEW" and new["refresh_token"] == "RT-NEW"
    assert new["refresh_token_expires_at"] == (NOW + timedelta(seconds=31535999)).isoformat()
    req = calls[0]
    assert req.method == "POST" and req.url.host == "www.linkedin.com"
    body = dict(x.split("=", 1) for x in req.content.decode().split("&"))
    assert body == {"grant_type": "refresh_token", "refresh_token": "RT-OLD", "client_id": "cid", "client_secret": "cs"}


def test_refresh_saves_renewed_token_encrypted_and_new_token_resets_timing(admin, fake_api):
    calls, state = fake_api

    def handler(req):
        if req.url.path == "/refresh_access_token":
            return httpx.Response(200, json={"access_token": "IG-RENEWED", "expires_in": 5184000})
        assert req.url.params["access_token"] == "IG-RENEWED"   # the fetch uses the renewed token
        return httpx.Response(200, json={"data": []})
    state["handler"] = handler
    ds = admin.post("/api/v1/datasources", json={"name": "IG", "kind": "instagram", "config": {"access_token": "IG-FIRST"}}).json()
    r = admin.get(f"/api/v1/datasources/{ds['id']}?refresh=true")
    assert r.status_code == 200, r.text
    from signmaster.db import session_scope
    from signmaster.models import DataSource
    with session_scope() as db:
        cfg = db.get(DataSource, ds["id"]).config
        assert cfg["access_token"] == "IG-RENEWED" and cfg["token_expires_at"]
    import sqlite3
    from signmaster.backup import sqlite_db_path
    con = sqlite3.connect(str(sqlite_db_path()))
    raw = json.loads(con.execute("SELECT config FROM data_sources WHERE id=?", (ds["id"],)).fetchone()[0])
    con.close()
    assert raw["access_token"].startswith("enc:v1:")
    # Pasting a new token clears the old expiry so renewal timing starts again.
    out = admin.get("/api/v1/datasources").json()
    mine = next(d for d in out if d["id"] == ds["id"])
    upd = admin.put(f"/api/v1/datasources/{ds['id']}", json={"name": "IG", "kind": "instagram", "refresh_seconds": 900,
                                                            "config": {**mine["config"], "access_token": "IG-PASTED"}})
    assert upd.status_code == 200, upd.text
    with session_scope() as db:
        cfg = db.get(DataSource, ds["id"]).config
        assert cfg["access_token"] == "IG-PASTED" and "token_expires_at" not in cfg
