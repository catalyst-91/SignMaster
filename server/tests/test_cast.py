"""Screen sharing: staff turn it on, a guest joins with the code, setup messages pass both ways."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from conftest import ADMIN, dev, login_as, make_user, pair_player


class FakeWs:
    def __init__(self):
        self.sent = []

    async def send_text(self, text):
        self.sent.append(text)


def _online(monkeypatch, pid):
    from signmaster.events import hub
    monkeypatch.setitem(hub.players, pid, {FakeWs()})
    sent = []
    monkeypatch.setattr(hub, "notify_player", lambda player_id, m: sent.append((player_id, m)))
    return sent


def test_cast_flow(client, admin, monkeypatch):
    pid, tok = pair_player(admin, "Meeting room")
    r = admin.post(f"/api/v1/players/{pid}/cast", json={"enabled": True, "minutes": 30, "show_code": True})
    assert r.status_code == 200, r.text
    st = r.json()
    code = st["code"]
    assert st["enabled"] and len(code) == 6 and code.isdigit() and st["join_path"] == "/cast"
    m = admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["player"]["cast"]
    assert m["enabled"] and m["code"] == code and m["show_code"]
    assert [x["player_id"] for x in admin.get("/api/v1/cast/screens").json()] == [pid]
    # turning it on again keeps the code unless a new one is asked for
    assert admin.post(f"/api/v1/players/{pid}/cast", json={"enabled": True, "minutes": 30}).json()["code"] == code
    assert admin.get("/api/v1/device/manifest", headers=dev(tok)).json()["player"]["cast"]["code"] is None  # not shown on screen

    client.cookies.clear()
    assert client.post("/api/v1/cast/join", json={"code": "000000" if code != "000000" else "111111"}).status_code == 404
    assert client.post("/api/v1/cast/join", json={"code": code}).status_code == 409  # screen not connected
    sent = _online(monkeypatch, pid)
    j = client.post("/api/v1/cast/join", json={"code": f"{code[:3]} {code[3:]}", "name": "Alex"})
    assert j.status_code == 200, j.text
    j = j.json()
    assert j["screen"] == "Meeting room"
    assert client.post("/api/v1/cast/join", json={"code": code}).status_code == 409  # one guest at a time

    sid, gt = j["session"], j["token"]
    assert client.post(f"/api/v1/cast/s/{sid}/signal", json={"token": "wrong", "msg": {"type": "offer", "sdp": "x"}}).status_code == 404
    assert client.post(f"/api/v1/cast/s/{sid}/signal", json={"token": gt, "msg": {"type": "evil"}}).status_code == 422
    assert client.post(f"/api/v1/cast/s/{sid}/signal", json={"token": gt, "msg": {"type": "offer", "sdp": "v=0"}}).status_code == 200
    assert sent[-1] == (pid, {"type": "cast_signal", "session": sid, "msg": {"type": "offer", "sdp": "v=0"}})

    assert client.post(f"/api/v1/device/cast/{sid}/signal", json={"msg": {"type": "answer", "sdp": "v=0 a"}}, headers=dev(tok)).status_code == 200
    p = client.get(f"/api/v1/cast/s/{sid}/poll", params={"token": gt, "since": 0}).json()
    assert not p["ended"] and p["messages"][0]["type"] == "answer" and p["messages"][0]["seq"] == 1
    assert client.get(f"/api/v1/cast/s/{sid}/poll", params={"token": gt, "since": 1}).json()["messages"] == []

    login_as(client, ADMIN["username"], ADMIN["password"])
    status = client.get(f"/api/v1/players/{pid}/cast").json()
    assert status["guest"]["name"] == "Alex"
    # staff turn it off: the guest is told and the screen stops
    client.post(f"/api/v1/players/{pid}/cast", json={"enabled": False})
    assert any(m.get("type") == "cast_end" for _, m in sent)
    assert client.get(f"/api/v1/cast/s/{sid}/poll", params={"token": gt}).json()["ended"]
    assert client.get("/api/v1/device/manifest", headers=dev(tok)).json()["player"]["cast"] is None


def test_cast_expiry_and_permissions(client, admin, monkeypatch):
    pid, tok = pair_player(admin, "Lobby")
    admin.post(f"/api/v1/players/{pid}/cast", json={"enabled": True, "minutes": 5})
    from signmaster.db import SessionLocal
    from signmaster.models import Player
    from signmaster.api.cast import clear_finished
    with SessionLocal() as db:
        p = db.get(Player, pid)
        p.cast = {**p.cast, "until": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()}
        db.commit()
        assert clear_finished(db) == 1
        assert db.get(Player, pid).cast is None

    make_user(admin, "viewer2", "viewer")
    login_as(client, "viewer2", "Passw0rdLong")
    assert client.post(f"/api/v1/players/{pid}/cast", json={"enabled": True}).status_code == 403


def test_cast_options_keep_end_time_and_device_qr(client, admin):
    pid, tok = pair_player(admin, "Meeting room")
    on = admin.post(f"/api/v1/players/{pid}/cast", json={"enabled": True, "minutes": 30}).json()
    # changing an option while on keeps the code and the end time
    again = admin.post(f"/api/v1/players/{pid}/cast", json={"enabled": True, "minutes": 0, "keep_until": True, "show_code": True}).json()
    assert again["until"] == on["until"] and again["code"] == on["code"] and again["show_code"]
    # a new code replaces the old one
    fresh = admin.post(f"/api/v1/players/{pid}/cast", json={"enabled": True, "keep_until": True, "new_code": True, "show_code": True}).json()
    assert fresh["code"] != on["code"] and fresh["until"] == on["until"]
    man = client.get("/api/v1/device/manifest", headers=dev(tok)).json()["player"]["cast"]
    assert man["enabled"] and man["code"] == fresh["code"]
    # the player can draw its QR code with its own device key, not without one
    r = client.get("/api/v1/device/qr.svg", params={"data": "https://x/cast?code=1"}, headers=dev(tok))
    assert r.status_code == 200 and r.text.startswith("<svg")
    assert client.get("/api/v1/device/qr.svg", params={"data": "x"}).status_code in (401, 403)
