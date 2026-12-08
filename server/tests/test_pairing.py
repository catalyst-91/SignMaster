from datetime import datetime, timedelta, timezone

from conftest import dev, pair_player


def test_full_pairing_flow(admin):
    r = admin.post("/api/v1/pairing/request", json={"platform": "browser", "device_uid": "abc"})
    req = r.json()
    assert len(req["code"]) == 8
    pending = admin.get("/api/v1/pairing").json()
    assert len(pending) == 1 and "code" not in pending[0]  # code never exposed to dashboard
    poll = admin.get(f"/api/v1/pairing/{req['pairing_id']}", headers={"X-Pairing-Secret": req["poll_secret"]}).json()
    assert poll["status"] == "pending"
    p = admin.post("/api/v1/pairing/claim", json={"code": req["code"].lower(), "name": "Reception"}).json()
    assert p["name"] == "Reception" and p["paired"]
    poll = admin.get(f"/api/v1/pairing/{req['pairing_id']}", headers={"X-Pairing-Secret": req["poll_secret"]}).json()
    assert poll["status"] == "approved" and poll["device_token"].startswith("smd_")
    # credential delivered exactly once
    again = admin.get(f"/api/v1/pairing/{req['pairing_id']}", headers={"X-Pairing-Secret": req["poll_secret"]}).json()
    assert again["status"] == "consumed" and "device_token" not in again
    # code is single use
    assert admin.post("/api/v1/pairing/claim", json={"code": req["code"], "name": "x"}).status_code == 404
    assert admin.get("/api/v1/device/manifest", headers=dev(poll["device_token"])).status_code == 200


def test_wrong_poll_secret(admin):
    req = admin.post("/api/v1/pairing/request", json={"platform": "browser"}).json()
    assert admin.get(f"/api/v1/pairing/{req['pairing_id']}", headers={"X-Pairing-Secret": "nope"}).status_code == 404


def test_expired_code_rejected(admin):
    from signmaster.db import session_scope
    from signmaster.models import PairingRequest

    req = admin.post("/api/v1/pairing/request", json={"platform": "browser"}).json()
    with session_scope() as db:
        db.get(PairingRequest, req["pairing_id"]).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert admin.post("/api/v1/pairing/claim", json={"code": req["code"], "name": "x"}).status_code == 404


def test_claim_rate_limited(admin):
    codes = [admin.post("/api/v1/pairing/claim", json={"code": "ZZZZZZZZ", "name": "x"}).status_code for _ in range(12)]
    assert codes[0] == 404 and 429 in codes


def test_new_request_invalidates_old_code_for_same_device(admin):
    a = admin.post("/api/v1/pairing/request", json={"platform": "browser", "device_uid": "dev1"}).json()
    admin.post("/api/v1/pairing/request", json={"platform": "browser", "device_uid": "dev1"})
    assert admin.post("/api/v1/pairing/claim", json={"code": a["code"], "name": "x"}).status_code == 404


def test_revoke_and_reenrol(admin):
    pid, tok = pair_player(admin, "Cafe")
    admin.patch(f"/api/v1/players/{pid}", json={"orientation": "portrait"})
    assert admin.post(f"/api/v1/players/{pid}/revoke").status_code == 200
    assert admin.get("/api/v1/device/manifest", headers=dev(tok)).status_code == 401
    req = admin.post("/api/v1/pairing/request", json={"platform": "simulator", "device_uid": "Cafe"}).json()
    p = admin.post("/api/v1/pairing/claim", json={"code": req["code"], "name": "ignored", "replace_player_id": pid}).json()
    assert p["id"] == pid and p["orientation"] == "portrait" and not p["revoked"]
    tok2 = admin.get(f"/api/v1/pairing/{req['pairing_id']}", headers={"X-Pairing-Secret": req["poll_secret"]}).json()["device_token"]
    assert admin.get("/api/v1/device/manifest", headers=dev(tok2)).status_code == 200
    assert admin.get("/api/v1/device/manifest", headers=dev(tok)).status_code == 401


def test_bulk_provisioning_profile(admin):
    prof = admin.post("/api/v1/provisioning", json={
        "name": "Stores", "max_uses": 2, "config": {"orientation": "portrait"},
        "devices_csv": "serial,name\nSN-1,Store One\nSN-2,Store Two"}).json()
    key = prof["enrollment_key"]
    r = admin.post("/api/v1/pairing/request", json={"platform": "brightsign", "serial": "SN-2", "enrollment_key": key}).json()
    assert r["auto_approved"]
    poll = admin.get(f"/api/v1/pairing/{r['pairing_id']}", headers={"X-Pairing-Secret": r["poll_secret"]}).json()
    assert poll["status"] == "approved" and poll["name"] == "Store Two"
    players = admin.get("/api/v1/players").json()
    assert players[0]["orientation"] == "portrait"
    admin.post("/api/v1/pairing/request", json={"platform": "brightsign", "serial": "X", "enrollment_key": key})
    r3 = admin.post("/api/v1/pairing/request", json={"platform": "brightsign", "serial": "Y", "enrollment_key": key})
    assert r3.status_code == 403  # max_uses exhausted
    assert admin.post("/api/v1/pairing/request", json={"platform": "brightsign", "enrollment_key": "bogus"}).status_code == 403
