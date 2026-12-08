"""Variable message sign groundwork and cloud / NAS hosting settings."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from signmaster.vms import (PROFILES, MultiError, VirtualDriver, VmsDriver, VmsMessage, VmsPage, available_drivers,
                            check_fit, create_driver, from_multi, register_driver, to_multi)

from conftest import ADMIN


# ---------------------------------------------------------------- MULTI
def test_multi_round_trip():
    msg = VmsMessage(pages=[
        VmsPage(["ROAD", "CLOSED"], justify="centre", on_seconds=2.5),
        VmsPage(["USE", "[GATE 3]"], justify="left", on_seconds=3, off_seconds=0.5, flash=True),
    ])
    text = to_multi(msg)
    assert text == "[pt25o0][jl3]ROAD[nl]CLOSED[np][pt30o5][jl2][fl]USE[nl][[GATE 3]][/fl]"
    back = from_multi(text)
    assert [p.lines for p in back.pages] == [["ROAD", "CLOSED"], ["USE", "[GATE 3]"]]
    assert back.pages[1].justify == "left" and back.pages[1].flash and back.pages[1].off_seconds == 0.5
    assert back.pages[0].on_seconds == 2.5


def test_multi_rejects_unknown_tags_and_stray_brackets():
    with pytest.raises(MultiError):
        from_multi("[g1,0,0]HELLO")
    with pytest.raises(MultiError):
        from_multi("OPEN ]")


# ---------------------------------------------------------------- fit checks
def test_fit_on_trailer():
    p = PROFILES["trailer-3x8"]
    assert check_fit(VmsMessage([VmsPage(["EVENT", "PARKING", "LEFT"])]), p) == []
    problems = check_fit(VmsMessage([VmsPage(["FESTIVAL PARKING", "A", "B", "C"])]), p)
    texts = " ".join(x.message for x in problems)
    assert "4 lines" in texts and "16 characters" in texts
    assert check_fit(VmsMessage([VmsPage(["CAFÉ"])]), p)  # ASCII only on character matrix
    assert check_fit(VmsMessage([]), p)


# ---------------------------------------------------------------- drivers
def test_virtual_driver_and_registry():
    d = create_driver("virtual", {"profile": "venue-2x16"})
    assert d.status().showing_multi is None
    d.show(VmsMessage([VmsPage(["CAR PARK FULL"])]))
    assert d.status().showing_multi == "[pt30o0][jl3]CAR PARK FULL"
    with pytest.raises(ValueError):
        d.show(VmsMessage([VmsPage(["THIS LINE IS FAR TOO LONG"])]))
    d.blank()
    assert d.status().showing_multi is None
    with pytest.raises(ValueError):
        create_driver("nope")

    @register_driver
    class Dummy(VirtualDriver):
        kind = "dummy-test"
        label = "Dummy"
    assert {"kind": "dummy-test", "label": "Dummy"} in available_drivers()
    assert isinstance(create_driver("dummy-test"), VmsDriver)


# ---------------------------------------------------------------- API gating
def _fresh_client(tmp_path, monkeypatch, **env):
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SIGNMASTER_ENABLE_BACKGROUND", "false")
    monkeypatch.setenv("SIGNMASTER_AUTO_BACKUP_HOURS", "0")
    for k, v in env.items():
        monkeypatch.setenv(f"SIGNMASTER_{k.upper()}", v)
    from signmaster.config import reset_settings
    from signmaster.db import reset_engine
    from signmaster.main import create_app
    from signmaster.ratelimit import limiter
    reset_settings(); reset_engine(); limiter.reset()
    return TestClient(create_app(False))


def test_vms_api_off_by_default(admin):
    assert admin.get("/api/v1/vms/profiles").status_code == 404
    st = admin.get("/api/v1/system/status").json()
    assert st["vms_enabled"] is False and st["cloud_mode"] is False and st["public_url"] is None


def test_vms_api_when_enabled(tmp_path, monkeypatch):
    with _fresh_client(tmp_path, monkeypatch, vms_enabled="true") as c:
        assert c.post("/api/v1/auth/setup", json={**ADMIN, "server_name": "T", "site_name": "HQ"}).status_code == 200
        assert any(p["id"] == "trailer-3x8" for p in c.get("/api/v1/vms/profiles").json())
        assert {"kind": "virtual", "label": "Virtual sign (no hardware)"} in c.get("/api/v1/vms/drivers").json()
        r = c.post("/api/v1/vms/preview", json={"profile": "trailer-3x8",
                                                "message": {"pages": [{"lines": ["SLOW", "DOWN"]}]}})
        assert r.status_code == 200 and r.json()["fits"] and r.json()["multi"] == "[pt30o0][jl3]SLOW[nl]DOWN"
        r = c.post("/api/v1/vms/preview", json={"profile": "trailer-3x8", "multi": "[jl3]TOO MANY CHARS"})
        assert r.status_code == 200 and not r.json()["fits"]
        assert c.post("/api/v1/vms/preview", json={"profile": "trailer-3x8", "multi": "[zz]"}).status_code == 422
        assert c.post("/api/v1/vms/preview", json={"profile": "nope", "multi": "A"}).status_code == 404
        c.cookies.clear()
        assert c.get("/api/v1/vms/profiles").status_code == 401


# ---------------------------------------------------------------- cloud mode
def test_cloud_mode_status_and_secure_cookie(tmp_path, monkeypatch):
    with _fresh_client(tmp_path, monkeypatch, public_url="https://signs.example.com/",
                       discovery_enabled="false") as c:
        r = c.post("/api/v1/auth/setup", json={**ADMIN, "server_name": "T", "site_name": "HQ"})
        assert r.status_code == 200
        st = c.get("/api/v1/system/status").json()
        assert st["public_url"] == "https://signs.example.com" and st["cloud_mode"] and st["discovery"] is False
    # Same server reached over HTTPS (as through a tunnel): the session cookie is marked Secure.
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    from signmaster.config import reset_settings
    from signmaster.db import reset_engine
    from signmaster.main import create_app
    from signmaster.ratelimit import limiter
    reset_settings(); reset_engine(); limiter.reset()
    with TestClient(create_app(False), base_url="https://signs.example.com") as c:
        r = c.post("/api/v1/auth/login", json=ADMIN)
        assert r.status_code == 200
        assert "secure" in r.headers["set-cookie"].lower()
    reset_settings(); reset_engine()


def test_plain_http_cookie_not_secure(admin):
    admin.cookies.clear()
    r = admin.post("/api/v1/auth/login", json=ADMIN)
    assert r.status_code == 200 and "secure" not in r.headers["set-cookie"].lower()
