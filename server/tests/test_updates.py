"""Automatic updates: release check, verified downloads, server install paths and player updates."""
import hashlib
import io
import json
import subprocess
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from signmaster import __version__, updates
from conftest import dev, pair_player

GH = "https://github.com/catalyst-91/SignMaster/releases/download/v99.0.0/"
PLAYER_EXE = b"MZ fake windows player installer"
SERVER_EXE = b"MZ fake windows server installer"


def _release(files: dict[str, bytes], tag="v99.0.0", extra_assets=()):
    assets = [{"name": n, "browser_download_url": GH + n} for n in files]
    assets.append({"name": "SHA256SUMS.txt", "browser_download_url": GH + "SHA256SUMS.txt"})
    assets.extend(extra_assets)
    return {"tag_name": tag, "body": "What changed", "html_url": "https://github.com/x/releases/v99.0.0",
            "published_at": "2026-12-01T00:00:00Z", "assets": assets}


@pytest.fixture
def feed(monkeypatch):
    """A fake release feed: set state['files'] (name -> bytes); state['bad'] corrupts downloads."""
    state = {"files": {"SignmasterPlayer-Setup.exe": PLAYER_EXE, "SIGNMASTER-Server-Setup.exe": SERVER_EXE},
             "status": 200, "bad": set(), "calls": []}

    def handle(req: httpx.Request):
        state["calls"].append(str(req.url))
        if req.url.host == "api.github.com":
            if state["status"] != 200:
                return httpx.Response(state["status"], json={"message": "Not Found"})
            return httpx.Response(200, json=_release(state["files"], extra_assets=state.get("extra", ())))
        name = req.url.path.rsplit("/", 1)[-1]
        if name == "SHA256SUMS.txt":
            body = "".join(f"{hashlib.sha256(b).hexdigest()}  {n}\n" for n, b in state["files"].items())
            return httpx.Response(200, text=body)
        if name in state["files"]:
            data = state["files"][name]
            return httpx.Response(200, content=data + (b"tampered" if name in state["bad"] else b""))
        return httpx.Response(404)

    monkeypatch.setattr(updates, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handle), follow_redirects=True))
    return state


def test_versions_compare_numerically_and_prereleases_sort_first():
    assert updates.is_newer("0.10.0", "0.9.9")
    assert updates.is_newer("v1.0.0", "1.0.0-rc2")
    assert not updates.is_newer("1.0.0", "1.0.0")
    assert not updates.is_newer(None, "1.0.0") and not updates.is_newer("", "1.0.0")
    assert updates.parse_version("garbage") == (0, 0, 0, 0)


def test_check_finds_a_newer_release_and_ignores_files_on_other_hosts(client, feed):
    feed["extra"] = [{"name": "evil.exe", "browser_download_url": "http://evil.example/evil.exe"}]
    st = updates.check(force=True)
    assert st["available"] and st["latest"] == "99.0.0" and st["current"] == __version__
    assert "evil.exe" not in st["assets"] and "SignmasterPlayer-Setup.exe" in st["assets"]
    # cached: a second check within 12 hours makes no request
    n = len(feed["calls"])
    updates.check()
    assert len(feed["calls"]) == n


def test_no_release_yet_and_network_errors_are_reported_not_raised(client, feed, monkeypatch):
    feed["status"] = 404
    st = updates.check(force=True)
    assert not st["available"] and st["note"] == "No release has been published yet."

    def broken():
        def handle(req):
            raise httpx.ConnectError("offline")
        return httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(updates, "_client", broken)
    st = updates.check(force=True)
    assert st["error"].startswith("Update check failed")


def test_downloads_are_verified_against_sha256sums(client, feed):
    updates.check(force=True)
    path, sha = updates.download("SignmasterPlayer-Setup.exe")
    assert path.read_bytes() == PLAYER_EXE and sha == hashlib.sha256(PLAYER_EXE).hexdigest()
    feed["bad"].add("SIGNMASTER-Server-Setup.exe")
    with pytest.raises(RuntimeError, match="checksum"):
        updates.download("SIGNMASTER-Server-Setup.exe")
    assert not list(updates.updates_dir().rglob("SIGNMASTER-Server-Setup.exe*"))


def test_release_without_checksums_is_refused(client, monkeypatch):
    rel = {"tag_name": "v99.0.0", "assets": [{"name": "SignmasterPlayer-Setup.exe", "browser_download_url": GH + "SignmasterPlayer-Setup.exe"}]}
    monkeypatch.setattr(updates, "_client", lambda: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=rel))))
    updates.check(force=True)
    with pytest.raises(RuntimeError, match="SHA256SUMS"):
        updates.download("SignmasterPlayer-Setup.exe")


def test_player_files_are_chosen_by_updater_and_architecture():
    assets = {n: GH + n for n in ("SignmasterPlayer-Setup.exe", "signmaster-player.apk",
                                  "signmaster-player-linux-x86_64.AppImage", "signmaster-player-linux-arm64.AppImage",
                                  "SignmasterPlayer-mac-arm64.zip", "SignmasterPlayer-mac-x64.zip")}
    assert updates.player_asset({"updater": "nsis"}, assets) == "SignmasterPlayer-Setup.exe"
    assert updates.player_asset({"updater": "apk"}, assets) == "signmaster-player.apk"
    assert updates.player_asset({"updater": "appimage", "arch": "x64"}, assets) == "signmaster-player-linux-x86_64.AppImage"
    assert updates.player_asset({"updater": "appimage", "arch": "arm64"}, assets) == "signmaster-player-linux-arm64.AppImage"
    assert updates.player_asset({"updater": "macapp", "arch": "arm64"}, assets) == "SignmasterPlayer-mac-arm64.zip"
    assert updates.player_asset({"updater": "macapp", "arch": "x64"}, assets) == "SignmasterPlayer-mac-x64.zip"
    assert updates.player_asset({}, assets) is None and updates.player_asset({"updater": "nsis"}, {}) is None


def test_window_wraps_past_midnight():
    p = {"window_start": 22, "window_end": 3}
    at = lambda h: datetime(2026, 12, 8, h, 30, tzinfo=timezone.utc)
    assert updates.in_window(p, "UTC", at(23)) and updates.in_window(p, "UTC", at(1))
    assert not updates.in_window(p, "UTC", at(12))
    assert updates.in_window({"window_start": 2, "window_end": 5}, "UTC", at(3))
    assert updates.in_window({"window_start": 0, "window_end": 0}, "UTC", at(15))  # equal = any time


def _electron_heartbeat(admin, tok, version="0.1.0"):
    return admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={
        "capabilities": {"native_wrapper": "electron", "updater": "nsis", "shell_version": version, "arch": "x64"}}).json()


def test_heartbeat_sends_update_to_a_player_that_is_behind(admin, feed, monkeypatch):
    monkeypatch.setattr(updates, "prefetch", lambda name: None)
    admin.put("/api/v1/settings", json={"values": {"updates": {"server": "notify", "players": "auto",
                                                               "window_start": 0, "window_end": 0}}})
    updates.check(force=True)
    pid, tok = pair_player(admin, "Lobby", platform="windows")
    _electron_heartbeat(admin, tok)  # stores the capabilities; the update is queued on this heartbeat
    hb = _electron_heartbeat(admin, tok)
    cmds = [c for c in hb["commands"] if c["command"] == "update_app"]
    assert len(cmds) == 1, hb["commands"]
    p = cmds[0]["payload"]
    assert p["version"] == "99.0.0" and p["url"] == "/api/v1/device/update-files/99.0.0/SignmasterPlayer-Setup.exe"
    assert p["sha256"] == hashlib.sha256(PLAYER_EXE).hexdigest()
    # the player downloads it from this server, not the internet
    r = admin.get(p["url"])
    assert r.status_code == 200 and r.content == PLAYER_EXE
    assert admin.get("/api/v1/device/update-files/1.0.0/SignmasterPlayer-Setup.exe").status_code == 404
    assert admin.get("/api/v1/device/update-files/99.0.0/SHA256SUMS.txt").status_code == 404
    # acknowledged as failed: not resent straight away
    admin.post(f"/api/v1/device/commands/{cmds[0]['id']}/ack", headers=dev(tok), json={"status": "failed", "result": {}})
    assert not [c for c in _electron_heartbeat(admin, tok)["commands"] if c["command"] == "update_app"]
    # an up-to-date player gets nothing
    _, tok2 = pair_player(admin, "Current", platform="windows")
    _electron_heartbeat(admin, tok2, "99.0.0")
    assert not [c for c in _electron_heartbeat(admin, tok2, "99.0.0")["commands"] if c["command"] == "update_app"]


def test_player_updates_respect_off_and_the_window(admin, feed, monkeypatch):
    monkeypatch.setattr(updates, "prefetch", lambda name: None)
    updates.check(force=True)
    _, tok = pair_player(admin, "Lobby", platform="windows")
    admin.put("/api/v1/settings", json={"values": {"updates": {"players": "off", "window_start": 0, "window_end": 0}}})
    _electron_heartbeat(admin, tok)
    assert not [c for c in _electron_heartbeat(admin, tok)["commands"] if c["command"] == "update_app"]
    hour = datetime.now(timezone.utc).hour
    admin.put("/api/v1/settings", json={"values": {"default_timezone": "UTC", "updates": {
        "players": "auto", "window_start": (hour + 2) % 24, "window_end": (hour + 3) % 24}}})
    assert not [c for c in _electron_heartbeat(admin, tok)["commands"] if c["command"] == "update_app"]
    # "Update players now" ignores the window
    r = admin.post("/api/v1/system/updates/players").json()
    assert r["queued"] == 1
    assert [c for c in _electron_heartbeat(admin, tok)["commands"] if c["command"] == "update_app"]


def test_heartbeat_reports_the_served_player_version(admin):
    _, tok = pair_player(admin, "Browser")
    from signmaster.config import get_settings
    vf = get_settings().player_path / "version.json"
    if not vf.exists():
        pytest.skip("player not built")
    want = json.loads(vf.read_text())["version"]
    assert admin.post("/api/v1/device/heartbeat", headers=dev(tok), json={}).json()["player_version"] == want


def test_updates_api_explains_manual_installs(admin, feed, monkeypatch):
    monkeypatch.setenv("SIGNMASTER_INSTALL_KIND", "docker")
    st = admin.post("/api/v1/system/updates/check").json()
    assert st["available"] and st["latest"] == "99.0.0" and st["install_kind"] == "docker"
    assert not st["can_self_install"] and "docker compose pull" in st["manual_command"]
    r = admin.post("/api/v1/system/updates/install").json()
    assert r["started"] is False and "docker compose pull" in r["message"]


def test_windows_install_backs_up_then_runs_the_verified_installer_from_a_scheduled_task(admin, feed, monkeypatch):
    monkeypatch.setenv("SIGNMASTER_INSTALL_KIND", "windows")
    updates.check(force=True)
    ran = []
    monkeypatch.setattr(updates.subprocess, "run", lambda cmd, **kw: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    from signmaster.db import session_scope
    with session_scope() as db:
        r = updates.install_server(db, run=lambda cmd, **kw: ran.append(cmd) or subprocess.CompletedProcess(cmd, 0))
    assert r["started"] and r["version"] == "99.0.0" and r["backup"].endswith(".smbak")
    create, start = ran
    assert create[:2] == ["schtasks", "/Create"] and "/RU" in create and create[create.index("/RU") + 1] == "SYSTEM"
    tr = create[create.index("/TR") + 1]
    assert "SIGNMASTER-Server-Setup.exe" in tr and "/VERYSILENT" in tr
    assert start == ["schtasks", "/Run", "/TN", "SIGNMASTER Update"]
    assert updates.load_state()["install"]["status"] == "started"
    st = admin.get("/api/v1/system/updates").json()
    assert st["install"]["version"] == "99.0.0"
    assert any(b["kind"] == "pre-update" for b in admin.get("/api/v1/backups").json())


def test_linux_service_install_only_drops_a_request_for_the_root_updater(admin, feed, monkeypatch):
    monkeypatch.setenv("SIGNMASTER_INSTALL_KIND", "linux-service")
    updates.check(force=True)
    r = admin.post("/api/v1/system/updates/install").json()
    assert r["started"]
    req = updates.updates_dir() / "install-request"
    assert json.loads(req.read_text())["version"] == "99.0.0"


def test_failed_install_is_recorded_at_next_start(client, feed):
    updates.check(force=True)
    updates.save_state(install={"version": "99.0.0", "status": "started"})
    (updates.updates_dir() / "last-result.json").write_text(json.dumps({"ok": False, "error": "did not start"}))
    updates.record_install_outcome()
    inst = updates.load_state()["install"]
    assert inst["status"] == "failed" and inst["error"] == "did not start"


def test_automatic_install_tries_each_version_once(client, feed, monkeypatch):
    monkeypatch.setenv("SIGNMASTER_INSTALL_KIND", "linux-service")
    from signmaster.db import session_scope
    from signmaster.store import set_setting
    with session_scope() as db:
        set_setting(db, "updates", {"server": "auto", "players": "auto", "window_start": 0, "window_end": 0})
        db.commit()
        updates.tick(db)
        req = updates.updates_dir() / "install-request"
        assert req.exists()
        req.unlink()
        updates.tick(db)  # already started for this version
        assert not req.exists()


# ---- the root updater (Ubuntu) ---------------------------------------------------------------
def _server_tarball() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, data in {"signmaster/server/requirements.txt": b"fastapi\n", "signmaster/server/pyproject.toml": b""}.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _linux_setup(tmp_path, feed):
    feed["files"] = {"signmaster-server-linux.tar.gz": _server_tarball()}
    root = tmp_path / "opt"
    old = root / "venv"
    (old / "bin").mkdir(parents=True)
    (old / "bin" / "python").write_text("old")
    from signmaster.config import get_settings
    import sqlite3
    db_file = get_settings().data_dir / "signmaster.db"
    with sqlite3.connect(db_file) as c:
        c.execute("CREATE TABLE IF NOT EXISTS marker (v TEXT)")
        c.execute("INSERT INTO marker VALUES ('before')")
    return root, db_file


def _fake_run(calls, migrate_rc=0):
    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[1:3] == ["-m", "venv"]:
            (Path(cmd[3]) / "bin").mkdir(parents=True, exist_ok=True)
        rc = migrate_rc if "migrate" in cmd else 0
        return subprocess.CompletedProcess(cmd, rc)
    return run


def test_linux_updater_switches_to_the_new_version_when_it_answers(client, feed, tmp_path):
    root, _ = _linux_setup(tmp_path, feed)
    calls = []
    r = updates.linux_apply(root, run=_fake_run(calls), health=lambda port: "99.0.0", wait_s=1, user="root")
    assert r["ok"], r
    link = root / "venv"
    assert link.is_symlink() and link.resolve() == (root / "venvs" / "99.0.0").resolve()
    assert (root / "venvs" / f"previous-{__version__}" / "bin" / "python").read_text() == "old"
    assert ["systemctl", "stop", "signmaster"] in calls and ["systemctl", "start", "signmaster"] in calls
    assert any("migrate" in c for c in calls)
    assert json.loads((updates.updates_dir() / "last-result.json").read_text())["ok"]


def test_linux_updater_rolls_back_code_and_database_when_the_new_version_fails(client, feed, tmp_path):
    root, db_file = _linux_setup(tmp_path, feed)
    import sqlite3

    def run(cmd, **kw):
        res = _fake_run([], migrate_rc=0)(cmd, **kw)
        if "migrate" in cmd:  # the "migration" changes the database before the new version fails
            with sqlite3.connect(db_file) as c:
                c.execute("UPDATE marker SET v='migrated'")
        return res
    r = updates.linux_apply(root, run=run, health=lambda port: None, wait_s=0, user="root")
    assert not r["ok"] and "rolled back" in r["error"]
    assert (root / "venv").resolve() == (root / "venvs" / f"previous-{__version__}").resolve()
    with sqlite3.connect(db_file) as c:
        assert c.execute("SELECT v FROM marker").fetchone()[0] == "before"


def test_linux_updater_refuses_a_tampered_download(client, feed, tmp_path):
    root, _ = _linux_setup(tmp_path, feed)
    feed["bad"].add("signmaster-server-linux.tar.gz")
    calls = []
    r = updates.linux_apply(root, run=_fake_run(calls), health=lambda port: "99.0.0", wait_s=1, user="root")
    assert not r["ok"] and "checksum" in r["error"] and not calls
    assert not (root / "venv").is_symlink()
