"""Runtime configuration.

All settings can be supplied via environment variables prefixed with
``SIGNMASTER_`` or via a ``signmaster.env`` file in the data directory.
"""
from __future__ import annotations

import os
import shutil
import sys
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    env = os.environ.get("SIGNMASTER_DATA_DIR")
    if env:
        return Path(env)
    if sys.platform == "win32":
        return Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "SIGNMASTER"
    if os.path.isdir("/var/lib/signmaster") and os.access("/var/lib/signmaster", os.W_OK):
        return Path("/var/lib/signmaster")
    return Path.cwd() / "data"


def _env_file() -> str | None:
    p = _default_data_dir() / "signmaster.env"
    return str(p) if p.exists() else None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SIGNMASTER_", extra="ignore")

    data_dir: Path = Field(default_factory=_default_data_dir)
    database_url: str | None = None
    media_dir: Path | None = None
    backup_dir: Path | None = None

    host: str = "0.0.0.0"
    port: int = 8080
    tls_cert: Path | None = None
    tls_key: Path | None = None

    timezone: str = "Australia/Brisbane"
    holiday_region: str = "AU-QLD"

    session_hours: int = 12
    secure_cookies: bool = False
    login_max_attempts: int = 5
    login_window_seconds: int = 300
    lockout_minutes: int = 15

    pairing_code_ttl_minutes: int = 15
    pairing_max_claim_attempts: int = 10

    heartbeat_interval: int = 30
    offline_after_seconds: int = 90

    discovery_enabled: bool = True
    discovery_port: int = 8089

    # Cloud / offsite hosting (see docs/install/nas.md).
    # public_url: the address screens and people use from anywhere, e.g. https://signs.example.com.
    # When it is set the server is in cloud mode and shows this address for pairing and packages.
    # Session cookies are marked secure on any request that arrived over HTTPS (directly or through
    # a trusted proxy), so the same server still works over plain HTTP on the local network.
    public_url: str | None = None
    # Reverse proxies or tunnels whose X-Forwarded-For / X-Forwarded-Proto headers are trusted, as IPs
    # or CIDR ranges ("*" trusts any). Leave empty when nothing sits in front of the server.
    trusted_proxies: list[str] = []

    # Variable message signs (see docs/VMS.md). Off until a sign driver is adopted.
    vms_enabled: bool = False

    max_upload_mb: int = 8192
    ffmpeg_path: str | None = None
    ffprobe_path: str | None = None

    auto_backup_hours: int = 24
    backup_retention: int = 14

    cors_origins: list[str] = []
    mqtt_url: str | None = None  # e.g. mqtt://broker:1883/signmaster
    enable_background: bool = True

    # Automatic updates (see updates.py). update_check=false stops all contact with the release feed.
    update_check: bool = True
    update_url: str = "https://api.github.com/repos/catalyst-91/SignMaster/releases/latest"

    web_dist: Path | None = None
    player_dist: Path | None = None

    # ---- derived helpers -------------------------------------------------
    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'signmaster.db').as_posix()}"

    @property
    def public_base(self) -> str | None:
        """public_url without a trailing slash, or None when not in cloud mode."""
        return self.public_url.rstrip("/") if self.public_url else None

    @property
    def cloud_mode(self) -> bool:
        return bool(self.public_url)

    @property
    def media_path(self) -> Path:
        return self.media_dir or (self.data_dir / "media")

    @property
    def backup_path(self) -> Path:
        return self.backup_dir or (self.data_dir / "backups")

    @property
    def static_root(self) -> Path:
        return Path(__file__).parent / "static"

    @property
    def web_path(self) -> Path:
        return self.web_dist or (self.static_root / "web")

    @property
    def player_path(self) -> Path:
        return self.player_dist or (self.static_root / "player")

    def tool(self, name: str) -> str | None:
        explicit = {"ffmpeg": self.ffmpeg_path, "ffprobe": self.ffprobe_path}.get(name)
        if explicit:
            return explicit
        bundled = self.data_dir.parent / "bin" / (name + (".exe" if sys.platform == "win32" else ""))
        if bundled.exists():
            return str(bundled)
        here = Path(sys.executable).parent / (name + (".exe" if sys.platform == "win32" else ""))
        if here.exists():
            return str(here)
        return shutil.which(name)

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.media_path, self.backup_path, self.data_dir / "logs",
                  self.data_dir / "tmp", self.data_dir / "screenshots"):
            p.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    s = Settings(_env_file=_env_file())  # type: ignore[call-arg]
    return s


def reset_settings() -> None:
    get_settings.cache_clear()
