"""Writing help in the Studio. The Anthropic client is replaced with a fake: no network calls."""
from __future__ import annotations

import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from conftest import login_as, make_user
from signmaster import ai

KEY = "sk-ant-api03-" + "x" * 40


class FakeClient:
    def __init__(self, reply=None, stop="end_turn", error=None, key_ok=True):
        self.calls: list[dict] = []
        self.reply, self.stop, self.error, self.key_ok = reply, stop, error, key_ok
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))
        self.models = SimpleNamespace(retrieve=self._retrieve)

    def _create(self, **kw):
        self.calls.append(kw)
        if self.error:
            raise self.error
        text = json.dumps(self.reply if self.reply is not None else {"options": ["One", "Two", "Three", "Four"]})
        return SimpleNamespace(stop_reason=self.stop, content=[SimpleNamespace(type="thinking", thinking=""),
                                                               SimpleNamespace(type="text", text=text)])

    def _retrieve(self, model):
        if not self.key_ok:
            raise anthropic.AuthenticationError("bad key", response=_resp(401), body=None)
        return SimpleNamespace(id=model)


def _resp(code):
    return httpx2.Response(code, request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))


@pytest.fixture
def fake(monkeypatch):
    holder = {"client": FakeClient()}
    monkeypatch.setattr(ai, "_make_client", lambda key: holder["client"])
    return holder


def _turn_on(admin):
    r = admin.put("/api/v1/ai/config", json={"enabled": True, "api_key": KEY})
    assert r.status_code == 200, r.text
    return r.json()


def test_off_until_an_admin_adds_a_key(admin, fake):
    assert admin.get("/api/v1/ai/status").json() == {"enabled": False}
    r = admin.post("/api/v1/ai/write", json={"mode": "write", "brief": "Soup of the day"})
    assert r.status_code == 409 and "Settings" in r.json()["detail"]
    assert admin.put("/api/v1/ai/config", json={"enabled": True}).status_code == 422

    fake["client"] = FakeClient(key_ok=False)
    r = admin.put("/api/v1/ai/config", json={"enabled": True, "api_key": KEY})
    assert r.status_code == 422 and "refused" in r.json()["detail"]
    assert admin.put("/api/v1/ai/config", json={"enabled": True, "api_key": "hello"}).status_code == 422

    fake["client"] = FakeClient()
    out = _turn_on(admin)
    assert out["enabled"] and out["has_key"] and out["api_key"] == ai.MASK and KEY not in json.dumps(out)
    assert out["key_hint"] == "…xxxx"
    # Stored encrypted, never in plain text.
    from signmaster.db import SessionLocal
    from signmaster.store import get_setting
    with SessionLocal() as db:
        assert get_setting(db, "ai")["api_key"].startswith("enc:v1:")
    # Saving the masked value keeps the key.
    assert admin.put("/api/v1/ai/config", json={"enabled": True, "api_key": ai.MASK}).json()["has_key"]
    assert admin.get("/api/v1/ai/status").json() == {"enabled": True}
    off = admin.put("/api/v1/ai/config", json={"clear_key": True, "enabled": False}).json()
    assert not off["enabled"] and not off["has_key"]


def test_write_sends_a_grounded_request_and_returns_three_options(admin, fake):
    _turn_on(admin)
    r = admin.post("/api/v1/ai/write", json={
        "mode": "write", "brief": "Lunch special soup and roll $9.50", "layout_name": "Cafe menu",
        "box": {"w": 800, "h": 200, "font_size": 80}, "other_text": ["Open 7am to 3pm", ""]})
    assert r.status_code == 200, r.text
    assert r.json()["options"] == ["One", "Two", "Three"]
    kw = fake["client"].calls[-1]
    assert kw["model"] == "claude-opus-5-5" and kw["fallbacks"] == "default"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert "thinking" not in kw and "temperature" not in kw
    prompt = kw["messages"][0]["content"]
    assert "$9.50" in prompt and "Cafe menu" in prompt and "Open 7am to 3pm" in prompt
    assert "2 lines of about 18 characters" in prompt


def test_rewrite_modes_and_checks(admin, fake):
    _turn_on(admin)
    w = lambda **b: admin.post("/api/v1/ai/write", json=b)
    assert w(mode="shorter").status_code == 422  # no text yet
    assert w(mode="write").status_code == 422  # no brief
    assert w(mode="translate", text="Welcome").status_code == 422  # no language
    assert w(mode="dance", text="Welcome").status_code == 422
    assert w(mode="translate", text="Welcome", language="Spanish").status_code == 200
    assert "Spanish" in fake["client"].calls[-1]["messages"][0]["content"]
    assert w(mode="fix", text="Wellcome", kind="ticker").status_code == 200
    assert "one line" in fake["client"].calls[-1]["messages"][0]["content"]

    fake["client"] = FakeClient(stop="refusal", reply={"options": []})
    r = w(mode="friendlier", text="No entry")
    assert r.status_code == 422 and "declined" in r.json()["detail"]
    fake["client"] = FakeClient(error=anthropic.RateLimitError("slow down", response=_resp(429), body=None))
    assert w(mode="bolder", text="Sale").status_code == 503
    fake["client"] = FakeClient(error=anthropic.AuthenticationError("bad", response=_resp(401), body=None))
    r = w(mode="bolder", text="Sale")
    assert r.status_code == 502 and "API key" in r.json()["detail"]


def test_permissions_and_rate_limit(client, admin, fake):
    _turn_on(admin)
    make_user(client, "viewer1", "viewer")
    make_user(client, "editor1", "editor")
    login_as(client, "viewer1", "Passw0rdLong")
    v = client
    assert v.get("/api/v1/ai/status").json() == {"enabled": True}
    assert v.post("/api/v1/ai/write", json={"mode": "fix", "text": "Hi"}).status_code == 403
    assert v.get("/api/v1/ai/config").status_code == 403
    login_as(client, "editor1", "Passw0rdLong")
    e = client
    assert e.put("/api/v1/ai/config", json={"enabled": False}).status_code == 403
    codes = [e.post("/api/v1/ai/write", json={"mode": "fix", "text": "Hi"}).status_code for _ in range(21)]
    assert codes[:20] == [200] * 20 and codes[20] == 429
