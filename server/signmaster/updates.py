"""Automatic updates for the server and the players.

The server asks the release feed (GitHub Releases by default, ``SIGNMASTER_UPDATE_URL``) for the
latest version twice a day. Every file it downloads is checked against the release's
``SHA256SUMS.txt`` before use, and only from HTTPS hosts on an allow list.

Server installs:
  * Windows (installer): the new installer runs silently from a one-off scheduled task, so the
    service it stops is not its parent. Settings, data and the port are kept.
  * Ubuntu (install-ubuntu.sh): the service, which cannot write to /opt, drops a request file;
    the root ``signmaster-update`` systemd unit builds the new version in its own virtualenv,
    switches over, migrates, and checks /healthz. If the new version does not come up it switches
    back and restores the database snapshot taken just before.
  * Docker and source checkouts: the dashboard says an update exists and shows the command.

Players: packaged Windows and Linux (AppImage) players and the sideloaded Android APK update
themselves when the server sends ``update_app`` with a URL on this server and the file's SHA-256.
The server caches release files under ``<data>/updates/<version>/`` so players need no internet.
Browser players load from the server and reload when its player version changes.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx

from . import __version__
from .config import get_settings

log = logging.getLogger("signmaster.updates")

CHECK_EVERY = 12 * 3600
RETRY_PLAYER_AFTER = timedelta(hours=6)
SUMS_NAME = "SHA256SUMS.txt"
ALLOWED_HOSTS = {"github.com", "api.github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com", "codeload.github.com"}

SERVER_ASSETS = {"windows": "SIGNMASTER-Server-Setup.exe", "linux-service": "signmaster-server-linux.tar.gz"}
ARCH_ALIASES = {"x64": ("x64", "x86_64", "amd64"), "arm64": ("arm64", "aarch64")}

DEFAULT_PREFS: dict[str, Any] = {"check": True, "server": "auto", "players": "auto", "window_start": 2, "window_end": 5}

_lock = threading.Lock()
_download_lock = threading.Lock()
_state: dict[str, Any] | None = None


# ---- versions ---------------------------------------------------------------------------------
def parse_version(v: str | None) -> tuple[int, int, int, int]:
    """``v1.2.3`` -> (1, 2, 3, 1); a pre-release such as ``1.2.3-rc1`` sorts before 1.2.3."""
    m = re.match(r"^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(.*)$", v or "")
    if not m:
        return (0, 0, 0, 0)
    major, minor, patch, rest = m.groups()
    return (int(major), int(minor or 0), int(patch or 0), 0 if rest.strip(" .-+") else 1)


def is_newer(candidate: str | None, current: str | None) -> bool:
    return bool(candidate) and parse_version(candidate) > parse_version(current)


# ---- where are we running --------------------------------------------------------------------
def install_kind() -> str:
    """windows | linux-service | macos-service | docker | source."""
    forced = os.environ.get("SIGNMASTER_INSTALL_KIND")
    if forced:
        return forced
    if Path("/.dockerenv").exists() or os.environ.get("SIGNMASTER_IN_DOCKER"):
        return "docker"
    if getattr(sys, "frozen", False) and sys.platform == "win32":
        return "windows"
    prefix = Path(sys.prefix).resolve()  # /opt/signmaster/venv or /opt/signmaster/venvs/<version>
    for d in (prefix.parent, prefix.parent.parent):
        marker = d / "install-kind"
        if marker.exists() and marker.read_text().strip() == "linux-service":
            return "linux-service"
    return "source"


def can_self_install(kind: str | None = None) -> bool:
    return (kind or install_kind()) in SERVER_ASSETS


def manual_instructions(kind: str | None = None) -> str:
    kind = kind or install_kind()
    if kind == "docker":
        return "docker compose pull && docker compose up -d"
    if kind == "macos-service":
        return "download signmaster-server-macos.tar.gz from the release, extract it, and run ./packaging/macos/install-macos.sh in that folder"
    if kind == "source":
        return "git pull, then rebuild (see docs/install) and restart the server"
    return ""


# ---- state ------------------------------------------------------------------------------------
def updates_dir() -> Path:
    p = get_settings().data_dir / "updates"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _state_file() -> Path:
    return updates_dir() / "state.json"


def load_state() -> dict[str, Any]:
    global _state
    with _lock:
        if _state is None:
            try:
                _state = json.loads(_state_file().read_text())
            except Exception:
                _state = {}
        return dict(_state)


def save_state(**changes: Any) -> dict[str, Any]:
    global _state
    with _lock:
        cur = dict(_state or {})
        cur.update(changes)
        _state = cur
        tmp = _state_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(cur, indent=2, default=str))
        os.replace(tmp, _state_file())
        return dict(cur)


def reset_state() -> None:
    global _state
    with _lock:
        _state = None


def prefs(db) -> dict[str, Any]:
    from .store import get_setting
    return {**DEFAULT_PREFS, **(get_setting(db, "updates") or {})}


def in_window(p: dict[str, Any], tz: str, now: datetime | None = None) -> bool:
    try:
        zone = ZoneInfo(tz)
    except Exception:
        zone = timezone.utc
    hour = (now or datetime.now(timezone.utc)).astimezone(zone).hour
    start, end = int(p.get("window_start", 2)) % 24, int(p.get("window_end", 5)) % 24
    if start == end:
        return True
    return start <= hour < end if start < end else (hour >= start or hour < end)


# ---- network ----------------------------------------------------------------------------------
def _allowed(url: str) -> bool:
    u = urlparse(url)
    hosts = ALLOWED_HOSTS | {urlparse(get_settings().update_url).hostname or ""}
    return u.scheme == "https" and (u.hostname or "") in hosts


def _client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(30.0, read=120.0), follow_redirects=True,
                        headers={"User-Agent": f"signmaster-updater/{__version__}", "Accept": "application/vnd.github+json"})


def check(force: bool = False) -> dict[str, Any]:
    """Ask the release feed for the latest version. Never raises; errors land in the state."""
    s = get_settings()
    st = load_state()
    now = datetime.now(timezone.utc)
    if not s.update_check:
        return save_state(current=__version__, error="Update checks are turned off (SIGNMASTER_UPDATE_CHECK=false).",
                          available=False, checked_at=now.isoformat())
    last = st.get("checked_at")
    if not force and last and st.get("current") == __version__:
        try:
            if (now - datetime.fromisoformat(last)).total_seconds() < CHECK_EVERY:
                return st
        except ValueError:
            pass
    try:
        with _client() as c:
            r = c.get(s.update_url)
        if r.status_code == 404:
            return save_state(current=__version__, latest=None, available=False, assets={}, error=None,
                              checked_at=now.isoformat(), note="No release has been published yet.")
        r.raise_for_status()
        rel = r.json()
        latest = str(rel.get("tag_name") or rel.get("name") or "").lstrip("v")
        assets = {a["name"]: a["browser_download_url"] for a in rel.get("assets", [])
                  if a.get("name") and _allowed(a.get("browser_download_url", ""))}
        return save_state(current=__version__, latest=latest, available=is_newer(latest, __version__),
                          notes=(rel.get("body") or "")[:4000], html_url=rel.get("html_url"),
                          published_at=rel.get("published_at"), assets=assets, error=None,
                          checked_at=now.isoformat(), note=None)
    except Exception as e:  # network down, rate limited, bad JSON
        log.warning("update check failed: %s", e)
        return save_state(current=__version__, error=f"Update check failed: {e}"[:300], checked_at=now.isoformat())


def _sums(st: dict[str, Any]) -> dict[str, str]:
    url = (st.get("assets") or {}).get(SUMS_NAME)
    if not url:
        raise RuntimeError(f"The release has no {SUMS_NAME}; refusing to install unverified files.")
    with _client() as c:
        r = c.get(url)
    r.raise_for_status()
    out = {}
    for line in r.text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
            out[parts[1].lstrip("*")] = parts[0].lower()
    return out


def expected_sha(name: str, st: dict[str, Any] | None = None) -> str:
    """The published SHA-256 of a release file (SHA256SUMS.txt is fetched once per release)."""
    st = st or load_state()
    sums = st.get("sums") if st.get("sums_version") == st.get("latest") else None
    if not sums:
        sums = _sums(st)
        save_state(sums=sums, sums_version=st.get("latest"))
    if name not in sums:
        raise RuntimeError(f"{name} is not listed in {SUMS_NAME}.")
    return sums[name]


def prefetch(name: str) -> None:
    """Download a release file into the cache in the background (players then fetch it quickly)."""
    def work() -> None:
        try:
            download(name)
        except Exception as e:
            log.warning("prefetch of %s failed: %s", name, e)
    threading.Thread(target=work, name=f"prefetch-{name}", daemon=True).start()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(name: str, st: dict[str, Any] | None = None) -> tuple[Path, str]:
    """Fetch one release file into the cache and verify it. Returns (path, sha256)."""
    st = st or load_state()
    version = st.get("latest")
    url = (st.get("assets") or {}).get(name)
    if not version or not url:
        raise RuntimeError(f"{name} is not part of the latest release.")
    if not _allowed(url) or "/" in name or "\\" in name or name.startswith("."):
        raise RuntimeError(f"Refusing to download {name} from {url}.")
    dest_dir = updates_dir() / re.sub(r"[^0-9A-Za-z._-]", "_", version)
    dest = dest_dir / name
    with _download_lock:
        known = st.get("sha256", {}).get(name)
        if dest.exists() and known and sha256_file(dest) == known:
            return dest, known
        expected = expected_sha(name, st)
        dest_dir.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(name + ".part")
        h = hashlib.sha256()
        with _client() as c, c.stream("GET", url) as r:
            r.raise_for_status()
            if not _allowed(str(r.url)):
                raise RuntimeError(f"Download redirected to an unexpected host: {r.url.host}")
            with open(part, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    h.update(chunk)
                    f.write(chunk)
        if h.hexdigest() != expected:
            part.unlink(missing_ok=True)
            raise RuntimeError(f"{name} failed its checksum; the download was discarded.")
        os.replace(part, dest)
        save_state(sha256={**(load_state().get("sha256") or {}), name: expected})
        return dest, expected


def prune_cache(keep: str | None) -> None:
    for p in updates_dir().iterdir():
        if p.is_dir() and p.name != keep:
            shutil.rmtree(p, ignore_errors=True)


# ---- server install ---------------------------------------------------------------------------
def install_server(db, *, reason: str = "manual",
                   run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> dict[str, Any]:
    """Start installing the latest server release. Returns a status dict for the dashboard."""
    kind = install_kind()
    st = load_state()
    if not st.get("available"):
        return {"started": False, "message": "This server is up to date."}
    if not can_self_install(kind):
        return {"started": False, "message": f"This {kind} install updates with: {manual_instructions(kind)}"}
    version = st["latest"]
    from .backup import create_backup
    rec = create_backup(db, kind="pre-update", note=f"Before updating to {version}")
    now = datetime.now(timezone.utc).isoformat()
    if kind == "windows":
        path, _ = download(SERVER_ASSETS[kind], st)
        logf = updates_dir() / f"install-{version}.log"
        cmd = f'"{path}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG="{logf}"'
        run(["schtasks", "/Create", "/TN", "SIGNMASTER Update", "/SC", "ONCE", "/ST", "00:00", "/RU", "SYSTEM",
             "/RL", "HIGHEST", "/F", "/TR", cmd], check=True, capture_output=True)
        run(["schtasks", "/Run", "/TN", "SIGNMASTER Update"], check=True, capture_output=True)
    else:  # linux-service: the root updater unit does the work
        (updates_dir() / "install-request").write_text(json.dumps({"version": version, "requested_at": now}))
    save_state(install={"version": version, "status": "started", "started_at": now, "reason": reason,
                        "backup": rec.filename})
    log.warning("installing SIGNMASTER %s (%s)", version, reason)
    return {"started": True, "version": version, "backup": rec.filename,
            "message": f"Installing {version}. The server restarts in a minute or two."}


def record_install_outcome() -> None:
    """At start-up: mark a started install as finished (or failed) by comparing versions."""
    st = load_state()
    inst = st.get("install") or {}
    if inst.get("status") != "started":
        return
    result_file = updates_dir() / "last-result.json"
    detail = None
    if result_file.exists():
        try:
            detail = json.loads(result_file.read_text())
        except Exception:
            detail = None
    ok = parse_version(__version__) >= parse_version(inst.get("version"))
    inst.update(status="installed" if ok else "failed", finished_at=datetime.now(timezone.utc).isoformat())
    if not ok and detail and detail.get("error"):
        inst["error"] = detail["error"]
    save_state(install=inst, current=__version__, available=is_newer(st.get("latest"), __version__))


# ---- players ----------------------------------------------------------------------------------
def player_asset(caps: dict[str, Any], assets: dict[str, str]) -> str | None:
    updater = (caps or {}).get("updater")
    if updater == "nsis":
        name = "SignmasterPlayer-Setup.exe"
    elif updater == "apk":
        name = "signmaster-player.apk"
    elif updater == "macapp":
        name = "SignmasterPlayer-mac-arm64.zip" if str(caps.get("arch") or "") == "arm64" else "SignmasterPlayer-mac-x64.zip"
    elif updater == "appimage":
        arch = str(caps.get("arch") or "x64")
        names = next((v for v in ARCH_ALIASES.values() if arch in v), (arch,))
        name = next((n for n in assets if n.lower().endswith(".appimage")
                     and any(re.search(rf"[-_.]{a}[-_.]", n.lower()) for a in names)), "")
    else:
        return None
    return name if name in assets else None


def player_update(player, st: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """The update_app payload for a player that is behind, or None."""
    st = st or load_state()
    latest = st.get("latest")
    caps = player.capabilities or {}
    if not latest or not is_newer(latest, caps.get("shell_version")):
        return None
    name = player_asset(caps, st.get("assets") or {})
    if not name:
        return None
    return {"version": latest, "file": name, "url": f"/api/v1/device/update-files/{latest}/{name}"}


def queue_player_update(db, player, payload: dict[str, Any], *, force: bool = False) -> bool:
    from sqlalchemy import select
    from .models import DeviceCommand
    recent = db.scalar(select(DeviceCommand).where(DeviceCommand.player_id == player.id,
                                                   DeviceCommand.command == "update_app")
                       .order_by(DeviceCommand.id.desc()).limit(1))
    if recent is not None:
        same = (recent.payload or {}).get("version") == payload["version"]
        if recent.status in ("pending", "sent") and same:
            return False
        created = recent.created_at if recent.created_at.tzinfo else recent.created_at.replace(tzinfo=timezone.utc)
        if same and not force and datetime.now(timezone.utc) - created < RETRY_PLAYER_AFTER:
            return False
    try:  # the player gets the checksum with the command and verifies before installing
        sha = expected_sha(payload["file"])
    except Exception as e:
        log.warning("cannot prepare %s for players: %s", payload["file"], e)
        return False
    if not (updates_dir() / payload["version"] / payload["file"]).exists():
        prefetch(payload["file"])
    db.add(DeviceCommand(player_id=player.id, command="update_app", payload={**payload, "sha256": sha}))
    return True


def maybe_update_player(db, player) -> bool:
    """Called on heartbeat: queue an update for this player when allowed right now."""
    st = load_state()
    if not st.get("latest"):
        return False
    payload = player_update(player, st)
    if not payload:
        return False
    p = prefs(db)
    from .store import get_setting
    if p.get("players") != "auto" or not in_window(p, get_setting(db, "default_timezone") or get_settings().timezone):
        return False
    return queue_player_update(db, player, payload)


def player_summary(db) -> dict[str, Any]:
    from sqlalchemy import select
    from .models import Player
    st = load_state()
    out = {"self_updating": 0, "behind": 0, "manual": 0}
    for pl in db.scalars(select(Player).where(Player.revoked_at.is_(None))):
        caps = pl.capabilities or {}
        if caps.get("updater"):
            out["self_updating"] += 1
            if player_update(pl, st):
                out["behind"] += 1
        elif caps.get("native_wrapper") and is_newer(st.get("latest"), caps.get("shell_version") or pl.app_version):
            out["manual"] += 1
    return out


# ---- the periodic job -------------------------------------------------------------------------
def tick(db) -> None:
    """From the background worker (every 15 s; does real work at most every 12 h or in the window)."""
    p = prefs(db)
    if not p.get("check", True):
        return
    st = check()
    if not st.get("available"):
        return
    inst = st.get("install") or {}
    if inst.get("version") == st.get("latest") and inst.get("status") in ("started", "failed"):
        return  # one automatic attempt per version; a failed one waits for a person
    from .store import get_setting
    tz = get_setting(db, "default_timezone") or get_settings().timezone
    if p.get("server") == "auto" and can_self_install() and in_window(p, tz):
        try:
            install_server(db, reason="automatic")
        except Exception as e:
            log.exception("automatic update failed")
            save_state(install={"version": st.get("latest"), "status": "failed", "error": str(e)[:300],
                                "finished_at": datetime.now(timezone.utc).isoformat()})


# ---- the root updater for Ubuntu installs -------------------------------------------------------
def _health_version(port: int) -> str | None:
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=3)
        return r.json().get("version") if r.status_code == 200 else None
    except Exception:
        return None


def linux_apply(root: Path = Path("/opt/signmaster"), *, run: Callable[..., Any] = subprocess.run,
                health: Callable[[int], str | None] = _health_version, wait_s: int = 90,
                user: str = "signmaster") -> dict[str, Any]:
    """Run as root by signmaster-update.service. Fetches the latest release itself (the request file
    written by the unprivileged service is only a trigger), installs it next to the running version
    and switches over, rolling back if the new version does not answer /healthz."""
    s = get_settings()
    req = updates_dir() / "install-request"
    req.unlink(missing_ok=True)
    result_file = updates_dir() / "last-result.json"

    def finish(**r: Any) -> dict[str, Any]:
        r["finished_at"] = datetime.now(timezone.utc).isoformat()
        result_file.write_text(json.dumps(r, indent=2))
        if os.geteuid() == 0:  # hand everything written as root back to the service user
            for p in [updates_dir(), *updates_dir().rglob("*")]:
                try:
                    shutil.chown(p, user, user)
                except (OSError, LookupError):
                    pass
        return r

    st = check(force=True)
    if not st.get("available"):
        return finish(ok=True, message="Already up to date", version=__version__)
    version = st["latest"]
    try:
        tarball, _ = download(SERVER_ASSETS["linux-service"], st)
    except Exception as e:
        return finish(ok=False, version=version, error=str(e))
    venvs = root / "venvs"
    venvs.mkdir(parents=True, exist_ok=True)
    link = root / "venv"
    rel = root / "releases" / version
    shutil.rmtree(rel, ignore_errors=True)
    rel.mkdir(parents=True)
    with tarfile.open(tarball) as t:
        for m in t.getmembers():  # no absolute paths, parent escapes or links out of the folder
            if m.name.startswith(("/", "\\")) or ".." in Path(m.name).parts or m.issym() or m.islnk() or m.isdev():
                return finish(ok=False, version=version, error=f"Unsafe path in the release archive: {m.name}")
        if hasattr(tarfile, "data_filter"):
            t.extractall(rel, filter="data")
        else:
            t.extractall(rel)
    src = rel / "signmaster"
    new = venvs / version
    shutil.rmtree(new, ignore_errors=True)
    try:
        run(["python3", "-m", "venv", str(new)], check=True)
        run([str(new / "bin" / "pip"), "install", "-q", "-r", str(src / "server" / "requirements.txt")], check=True)
        run([str(new / "bin" / "pip"), "install", "-q", str(src / "server")], check=True)
    except Exception as e:
        shutil.rmtree(new, ignore_errors=True)
        return finish(ok=False, version=version, error=f"Building {version} failed: {e}")

    # The previous version: a symlink target, or (first update) the original real directory.
    if link.is_symlink():
        previous = link.resolve()
    elif link.exists():
        previous = venvs / f"previous-{__version__}"
        shutil.rmtree(previous, ignore_errors=True)
        os.rename(link, previous)
    else:
        previous = None
    db_file = s.data_dir / "signmaster.db"
    snapshot = updates_dir() / f"pre-{version}.db"
    if not s.database_url and db_file.exists():
        with sqlite3.connect(db_file) as a, sqlite3.connect(snapshot) as b:
            a.backup(b)

    def point(target: Path) -> None:
        tmp = root / "venv.switch"
        tmp.unlink(missing_ok=True)
        tmp.symlink_to(target)
        os.replace(tmp, link)

    run(["systemctl", "stop", "signmaster"], check=False)
    point(new)
    for unit in ("signmaster.service", "signmaster-update.service", "signmaster-update.path"):
        f = src / "packaging" / "linux" / unit
        if f.exists():
            shutil.copy(f, Path("/etc/systemd/system") / unit)
    run(["systemctl", "daemon-reload"], check=False)
    env = {**os.environ, "SIGNMASTER_DATA_DIR": str(s.data_dir)}
    migrated = run(["runuser", "-u", user, "--", str(link / "bin" / "python"), "-m", "signmaster", "migrate"],
                   check=False, env=env)
    run(["systemctl", "start", "signmaster"], check=False)
    ok = getattr(migrated, "returncode", 0) == 0
    if ok:
        deadline = time.time() + wait_s
        while health(s.port) != version:
            if time.time() > deadline:
                ok = False
                break
            time.sleep(3)
    if ok:
        for old in venvs.iterdir():  # keep the new and the previous version only
            if old not in (new, previous) and old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
        for old in (root / "releases").iterdir():
            if old.name != version:
                shutil.rmtree(old, ignore_errors=True)
        snapshot.unlink(missing_ok=True)
        return finish(ok=True, version=version, message=f"Updated to {version}")
    # Roll back: previous code, previous database.
    run(["systemctl", "stop", "signmaster"], check=False)
    if previous is not None:
        point(previous)
    if snapshot.exists():
        shutil.copy(snapshot, db_file)
        shutil.chown(db_file, user, user) if os.geteuid() == 0 else None
    run(["systemctl", "start", "signmaster"], check=False)
    return finish(ok=False, version=version, error=f"{version} did not start; rolled back to {__version__}.")
