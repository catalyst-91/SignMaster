from __future__ import annotations

import io
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

ADMIN = {"username": "admin", "password": "Sup3rSecretPass"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SIGNMASTER_ENABLE_BACKGROUND", "false")
    monkeypatch.setenv("SIGNMASTER_AUTO_BACKUP_HOURS", "0")
    from signmaster.config import reset_settings
    from signmaster.db import reset_engine
    from signmaster.ratelimit import limiter
    from signmaster.main import create_app

    from signmaster import updates

    reset_settings()
    reset_engine()
    limiter.reset()
    updates.reset_state()
    with TestClient(create_app(False)) as c:
        yield c
    reset_engine()
    reset_settings()


@pytest.fixture
def admin(client):
    r = client.post("/api/v1/auth/setup", json={**ADMIN, "server_name": "Test", "site_name": "HQ"})
    assert r.status_code == 200, r.text
    return client


def make_user(client, username, role, password="Passw0rdLong"):
    r = client.post("/api/v1/users", json={"username": username, "password": password, "role": role,
                                           "must_change_password": False})
    assert r.status_code == 201, r.text
    return r.json()


def login_as(client, username, password):
    client.cookies.clear()
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def pair_player(client, name="Lobby", platform="simulator", device_uid=None, **claim):
    r = client.post("/api/v1/pairing/request", json={"platform": platform, "device_uid": device_uid or name,
                                                     "capabilities": {"video_codecs": ["h264"]}})
    assert r.status_code == 201, r.text
    req = r.json()
    r = client.post("/api/v1/pairing/claim", json={"code": req["code"], "name": name, **claim})
    assert r.status_code == 200, r.text
    r = client.get(f"/api/v1/pairing/{req['pairing_id']}", headers={"X-Pairing-Secret": req["poll_secret"]})
    body = r.json()
    assert body["status"] == "approved", body
    return body["player_id"], body["device_token"]


def dev(token):
    return {"Authorization": f"Device {token}"}


def png_bytes(color=(200, 30, 30), size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def upload_png(client, name="red.png", color=(200, 30, 30), size=(64, 48)):
    from signmaster.jobs import run_pending_jobs
    r = client.post("/api/v1/media", files=[("files", (name, png_bytes(color, size), "image/png"))])
    assert r.status_code == 201, r.text
    run_pending_jobs()
    return r.json()[0]
