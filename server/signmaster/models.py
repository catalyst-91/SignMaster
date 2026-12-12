"""SQLAlchemy ORM models.

Schema changes MUST be accompanied by an Alembic migration in
``signmaster/migrations/versions``. Types are chosen to work on both SQLite
(default) and PostgreSQL.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    Index,
)
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _running_version() -> str:
    from . import __version__
    return __version__


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


class EncryptedConfigJSON(TypeDecorator):
    """JSON whose credential fields (secretbox.SECRET_KEYS) are encrypted in the database."""

    impl = JSON
    cache_ok = True

    def process_bind_param(self, value, dialect):
        from . import secretbox
        return secretbox.encrypt_config(value)

    def process_result_value(self, value, dialect):
        from . import secretbox
        return secretbox.decrypt_config(value)


class EncryptedString(TypeDecorator):
    """String encrypted in the database. Reads as empty if the key no longer matches."""

    impl = String(512)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        from . import secretbox
        return secretbox.encrypt(value) if value else value

    def process_result_value(self, value, dialect):
        from . import secretbox
        try:
            return secretbox.decrypt(value)
        except secretbox.SecretKeyError:
            return ""


class TZDateTime(TypeDecorator):
    """DateTime that always round-trips as timezone-aware UTC (SQLite drops tz info)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            if dialect.name == "sqlite":
                value = value.astimezone(timezone.utc).replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if isinstance(value, datetime):
            value = value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        return value


# --------------------------------------------------------------------------
# Organisation / sites / users
# --------------------------------------------------------------------------
class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class Site(Base):
    __tablename__ = "sites"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), default=1)
    name: Mapped[str] = mapped_column(String(200))
    timezone: Mapped[str] = mapped_column(String(64), default="Australia/Brisbane")
    address: Mapped[str | None] = mapped_column(String(500), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    # wayfinding: {"destinations": [{"name", "x", "y", "floor", "icon"}], "floors": [...], "units": "m"}
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id"), default=1)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(200), default="")
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="viewer")
    all_sites: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    # an emailed temporary password stops working after this; cleared once they choose their own
    temp_password_expires_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    # parts of SIGNMASTER turned off for this person: USER_SWITCHES keys and optional feature names
    turned_off: Mapped[list | None] = mapped_column(JSON, nullable=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    mfa_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)  # encrypted TOTP secret
    mfa_pending: Mapped[str | None] = mapped_column(String(255), nullable=True)  # secret awaiting confirmation
    mfa_recovery: Mapped[list | None] = mapped_column(JSON, nullable=True)  # sha256 of unused recovery codes
    mfa_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)  # replay protection
    sso_subject: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    # last version this person saw What's new for; new accounts start at the running version
    seen_version: Mapped[str | None] = mapped_column(String(40), nullable=True, default=lambda: _running_version())
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)

    site_access: Mapped[list["UserSiteAccess"]] = relationship(cascade="all, delete-orphan")


class UserSiteAccess(Base):
    __tablename__ = "user_site_access"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True)


class UserIdentity(Base):
    """A single sign-on account (Microsoft, Google, Apple...) linked to a user. A user can have several."""
    __tablename__ = "user_identities"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    subject: Mapped[str] = mapped_column(String(300), unique=True)  # "<issuer>|<sub>"
    provider: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class Passkey(Base):
    """A WebAuthn credential (passkey) for signing in without a password."""
    __tablename__ = "passkeys"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    credential_id: Mapped[str] = mapped_column(String(400), unique=True)  # base64url
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(Integer, default=0)
    transports: Mapped[list | None] = mapped_column(JSON, nullable=True)
    name: Mapped[str] = mapped_column(String(80), default="Passkey")
    rp_id: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class UserSession(Base):
    __tablename__ = "user_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime())
    last_seen_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)

    user: Mapped[User] = relationship()


class PasswordReset(Base):
    __tablename__ = "password_resets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime())
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(20), default="editor")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


# --------------------------------------------------------------------------
# Players
# --------------------------------------------------------------------------
class PlayerGroup(Base):
    __tablename__ = "player_groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class SyncGroup(Base):
    __tablename__ = "sync_groups"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    epoch_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class PlayerGroupMember(Base):
    __tablename__ = "player_group_members"
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("player_groups.id", ondelete="CASCADE"), primary_key=True)


class Player(Base):
    __tablename__ = "players"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    platform: Mapped[str] = mapped_column(String(40), default="browser")
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    os_version: Mapped[str | None] = mapped_column(String(200), nullable=True)
    app_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    device_uid: Mapped[str | None] = mapped_column(String(200), nullable=True, index=True)
    serial: Mapped[str | None] = mapped_column(String(200), nullable=True)
    credential_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True, index=True)
    credential_issued_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)

    # configuration (independent per player)
    orientation: Mapped[str] = mapped_column(String(20), default="landscape")
    resolution_override: Mapped[str | None] = mapped_column(String(20), nullable=True)
    timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    default_playlist_id: Mapped[int | None] = mapped_column(ForeignKey("playlists.id", ondelete="SET NULL"), nullable=True)
    sync_group_id: Mapped[int | None] = mapped_column(ForeignKey("sync_groups.id", ondelete="SET NULL"), nullable=True)
    manual_display_state: Mapped[str | None] = mapped_column(String(20), nullable=True)
    manual_display_until: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    volume: Mapped[int] = mapped_column(Integer, default=100)
    maintenance: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_test_player: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags: Mapped[list[Any]] = mapped_column(JSON, default=list)
    wall: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # video wall tile config
    # "show this now": {"type", "id", "name", "until": iso, "by", "started": iso}
    takeover: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # screen sharing from a guest's browser: {"enabled", "code", "until", "show_code", "by"}
    cast: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # fallback content, screensaver, wayfinding position/heading, touch settings
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    # reported status
    capabilities: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    last_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    active_manifest_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    screenshot_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    screenshot_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)

    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, onupdate=utcnow)


class PairingRequest(Base):
    __tablename__ = "pairing_requests"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    code_hash: Mapped[str] = mapped_column(String(64), index=True)
    poll_secret_hash: Mapped[str] = mapped_column(String(64))
    platform: Mapped[str] = mapped_column(String(40), default="browser")
    device_uid: Mapped[str | None] = mapped_column(String(200), nullable=True)
    info: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|approved|consumed|expired|rejected
    player_id: Mapped[str | None] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), nullable=True)
    issued_credential: Mapped[str | None] = mapped_column(String(128), nullable=True)  # wiped after delivery
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime())


class DeviceCommand(Base):
    __tablename__ = "device_commands"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    command: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|sent|acked|failed
    result: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    acked_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class PlayerLog(Base):
    __tablename__ = "player_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(10), default="info")
    message: Mapped[str] = mapped_column(Text)
    context: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)


# --------------------------------------------------------------------------
# Media library
# --------------------------------------------------------------------------
class MediaFolder(Base):
    __tablename__ = "media_folders"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("media_folders.id", ondelete="CASCADE"), nullable=True)


class MediaAsset(Base):
    __tablename__ = "media_assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    deleted_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)  # in Recently deleted
    deleted_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    name: Mapped[str] = mapped_column(String(300))
    folder_id: Mapped[int | None] = mapped_column(ForeignKey("media_folders.id", ondelete="SET NULL"), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))  # image|video|audio|html|pdf|other
    mime: Mapped[str] = mapped_column(String(100))
    original_name: Mapped[str] = mapped_column(String(300))
    path: Mapped[str] = mapped_column(String(500))  # relative to media dir
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    codecs: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    meta: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    tags: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="processing")  # processing|ready|error
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    approval_status: Mapped[str] = mapped_column(String(20), default="approved")
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    thumbnail_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, onupdate=utcnow)

    variants: Mapped[list["MediaVariant"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class MediaVariant(Base):
    __tablename__ = "media_variants"
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("media_assets.id", ondelete="CASCADE"), index=True)
    profile: Mapped[str] = mapped_column(String(40))  # playback|thumbnail|uhd|fhd
    path: Mapped[str] = mapped_column(String(500))
    mime: Mapped[str] = mapped_column(String(100))
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class MediaVersion(Base):
    __tablename__ = "media_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("media_assets.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    path: Mapped[str] = mapped_column(String(500))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(Integer)
    original_name: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


# --------------------------------------------------------------------------
# Content: playlists, layouts, data sources
# --------------------------------------------------------------------------
class Playlist(Base):
    __tablename__ = "playlists"
    id: Mapped[int] = mapped_column(primary_key=True)
    deleted_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)  # in Recently deleted
    deleted_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    shuffle: Mapped[bool] = mapped_column(Boolean, default=False)
    approval_status: Mapped[str] = mapped_column(String(20), default="approved")
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, onupdate=utcnow)

    items: Mapped[list["PlaylistItem"]] = relationship(
        cascade="all, delete-orphan", order_by="PlaylistItem.position", lazy="selectin"
    )


class PlaylistItem(Base):
    __tablename__ = "playlist_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    playlist_id: Mapped[int] = mapped_column(ForeignKey("playlists.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    item_type: Mapped[str] = mapped_column(String(20))  # media|layout
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=True)
    layout_id: Mapped[int | None] = mapped_column(ForeignKey("layouts.id", ondelete="CASCADE"), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    transition: Mapped[str] = mapped_column(String(20), default="fade")
    fit: Mapped[str] = mapped_column(String(20), default="contain")


class Layout(Base):
    __tablename__ = "layouts"
    id: Mapped[int] = mapped_column(primary_key=True)
    deleted_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)  # in Recently deleted
    deleted_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    name: Mapped[str] = mapped_column(String(200))
    width: Mapped[int] = mapped_column(Integer, default=1920)
    height: Mapped[int] = mapped_column(Integer, default=1080)
    document: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    duration_ms: Mapped[int] = mapped_column(Integer, default=15000)
    is_template: Mapped[bool] = mapped_column(Boolean, default=False)
    template_category: Mapped[str | None] = mapped_column(String(60), nullable=True)
    approval_status: Mapped[str] = mapped_column(String(20), default="approved")
    expires_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)  # players stop showing it then
    version: Mapped[int] = mapped_column(Integer, default=1)
    thumbnail: Mapped[str | None] = mapped_column(Text, nullable=True)  # data URI (small)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, onupdate=utcnow)


class DataSource(Base):
    __tablename__ = "data_sources"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30))  # rss|weather|json_url|google_sheet|push|powerbi
    config: Mapped[dict[str, Any]] = mapped_column(EncryptedConfigJSON(), default=dict)
    refresh_seconds: Mapped[int] = mapped_column(Integer, default=900)
    cached_data: Mapped[Any] = mapped_column(JSON, nullable=True)
    cached_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    push_key_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


# --------------------------------------------------------------------------
# Scheduling
# --------------------------------------------------------------------------
class Condition(Base):
    """Something that can be true or false, used to switch schedules on and off: the weather, a
    value in a data source, a switch flipped by a link or button, or a sensor reading."""
    __tablename__ = "conditions"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))  # weather|data|switch|sensor
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    state: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # None until first known
    value: Mapped[str | None] = mapped_column(String(300), nullable=True)  # what was last seen, for people
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    hook_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    on_until: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    reading_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    changed_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    history: Mapped[list[Any]] = mapped_column(JSON, default=list)  # last 20 changes
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    color: Mapped[str] = mapped_column(String(20), default="#4f8cff")
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class Schedule(Base):
    __tablename__ = "schedules"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(20))  # playlist|layout|media|blackout|display_off
    playlist_id: Mapped[int | None] = mapped_column(ForeignKey("playlists.id", ondelete="CASCADE"), nullable=True)
    layout_id: Mapped[int | None] = mapped_column(ForeignKey("layouts.id", ondelete="CASCADE"), nullable=True)
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=True)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    start_time: Mapped[str | None] = mapped_column(String(5), nullable=True)  # HH:MM
    end_time: Mapped[str | None] = mapped_column(String(5), nullable=True)
    days_of_week: Mapped[str] = mapped_column(String(7), default="0123456")  # Mon=0
    exclude_holidays: Mapped[bool] = mapped_column(Boolean, default=False)
    holidays_only: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[int] = mapped_column(Integer, default=10)
    is_emergency: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), nullable=True)
    color: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # Play only while this condition is true (or false, with condition_negate). See conditions.py.
    condition_id: Mapped[int | None] = mapped_column(ForeignKey("conditions.id", ondelete="RESTRICT"), nullable=True)
    condition_negate: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, onupdate=utcnow)

    targets: Mapped[list["ScheduleTarget"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class ScheduleTarget(Base):
    __tablename__ = "schedule_targets"
    id: Mapped[int] = mapped_column(primary_key=True)
    schedule_id: Mapped[int] = mapped_column(ForeignKey("schedules.id", ondelete="CASCADE"), index=True)
    player_id: Mapped[str | None] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), nullable=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("player_groups.id", ondelete="CASCADE"), nullable=True)


class Holiday(Base):
    __tablename__ = "holidays"
    __table_args__ = (UniqueConstraint("date", "region"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(200))
    region: Mapped[str] = mapped_column(String(20), default="AU-QLD")


# --------------------------------------------------------------------------
# Deployments / telemetry
# --------------------------------------------------------------------------
class Deployment(Base):
    __tablename__ = "deployments"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    version: Mapped[str] = mapped_column(String(64))
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="published")  # published|active|failed|superseded|staged
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    rollout_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    activated_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class Rollout(Base):
    __tablename__ = "rollouts"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    status: Mapped[str] = mapped_column(String(20), default="testing")  # testing|promoted|cancelled|complete
    test_player_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    remaining_player_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class PlaybackEvent(Base):
    __tablename__ = "playback_events"
    __table_args__ = (Index("ix_playback_player_time", "player_id", "started_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"))
    event_uid: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    content_type: Mapped[str] = mapped_column(String(20))
    media_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    layout_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    playlist_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    schedule_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    started_at: Mapped[datetime] = mapped_column(TZDateTime())
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    completed: Mapped[bool] = mapped_column(Boolean, default=True)
    evidence: Mapped[str] = mapped_column(String(20), default="confirmed")  # confirmed (player-reported)
    received_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, index=True)
    actor_type: Mapped[str] = mapped_column(String(20), default="user")
    actor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Webhook(Base):
    __tablename__ = "webhooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(1000))
    events: Mapped[list[Any]] = mapped_column(JSON, default=list)
    secret: Mapped[str] = mapped_column(EncryptedString())
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_delivery_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class ScreenWall(Base):
    """Several screens showing one big layout between them, like a fast-food menu wall. Saving a
    wall sets up each member player's tile, orientation and sync group (see api/walls.py)."""
    __tablename__ = "screen_walls"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    rows: Mapped[int] = mapped_column(Integer, default=1)
    cols: Mapped[int] = mapped_column(Integer, default=3)
    orientation: Mapped[str] = mapped_column(String(20), default="portrait")
    screen_w: Mapped[int] = mapped_column(Integer, default=1080)  # each screen, as mounted
    screen_h: Mapped[int] = mapped_column(Integer, default=1920)
    bezel_h_px: Mapped[int] = mapped_column(Integer, default=0)
    bezel_v_px: Mapped[int] = mapped_column(Integer, default=0)
    tiles: Mapped[list[Any]] = mapped_column(JSON, default=list)  # [{"row", "col", "player_id"}]
    group_id: Mapped[int | None] = mapped_column(ForeignKey("player_groups.id", ondelete="SET NULL"), nullable=True)
    sync_group_id: Mapped[int | None] = mapped_column(ForeignKey("sync_groups.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class NotifyChannel(Base):
    """Where alerts go: an email list, a Teams or Slack channel, or SMS numbers (see notify.py)."""
    __tablename__ = "notify_channels"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))  # email|teams|slack|sms
    config: Mapped[dict[str, Any]] = mapped_column(EncryptedConfigJSON, default=dict)
    events: Mapped[list[Any]] = mapped_column(JSON, default=list)
    site_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)  # empty = all sites
    offline_minutes: Mapped[int] = mapped_column(Integer, default=10)
    daily_hour: Mapped[int] = mapped_column(Integer, default=8)  # local hour for the daily summary
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_sent_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class NotifyLog(Base):
    __tablename__ = "notify_log"
    __table_args__ = (UniqueConstraint("channel_id", "key", name="uq_notify_log_channel_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("notify_channels.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(40))
    key: Mapped[str | None] = mapped_column(String(200), nullable=True)  # de-duplicates timed notices
    title: Mapped[str] = mapped_column(String(300), default="")
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=True)


class BackupRecord(Base):
    __tablename__ = "backups"
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(300), unique=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64))
    encrypted: Mapped[bool] = mapped_column(Boolean, default=False)
    includes_media: Mapped[bool] = mapped_column(Boolean, default=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    verified_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    kind: Mapped[str] = mapped_column(String(20), default="manual")  # manual|auto|pre-restore|pre-upgrade
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    severity: Mapped[str] = mapped_column(String(10), default="warning")
    kind: Mapped[str] = mapped_column(String(40))
    player_id: Mapped[str | None] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), nullable=True)
    message: Mapped[str] = mapped_column(Text)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class EmergencyBroadcast(Base):
    """Instant on-screen message pushed over the top of whatever is playing.

    Targets: ``scope`` all|sites|groups|players with matching id lists. Delivered by WebSocket push
    and every heartbeat, independent of auto-publish/approval, so it reaches players immediately."""

    __tablename__ = "emergency_broadcasts"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text, default="")
    level: Mapped[str] = mapped_column(String(20), default="warning")  # info|warning|critical|evacuation
    scope: Mapped[str] = mapped_column(String(20), default="all")
    target_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    style: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # fullscreen|banner, flash, sound
    starts_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    ends_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    cleared_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class ProvisioningProfile(Base):
    """Bulk onboarding: players presenting a valid enrollment key are auto-approved and configured.

    ``devices`` optionally pre-registers named devices (from CSV) matched by serial/device uid."""

    __tablename__ = "provisioning_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    key_prefix: Mapped[str] = mapped_column(String(16))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    group_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    devices: Mapped[list[Any]] = mapped_column(JSON, default=list)
    max_uses: Mapped[int] = mapped_column(Integer, default=0)  # 0 = unlimited
    uses: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    expires_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class PreviewLink(Base):
    """A private link that plays one layout without signing in, so someone can check it before it goes up.
    Only a hash of the link's secret is kept."""
    __tablename__ = "preview_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    layout_id: Mapped[int] = mapped_column(ForeignKey("layouts.id", ondelete="CASCADE"), index=True)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)  # who it's for
    created_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(TZDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    views: Mapped[int] = mapped_column(Integer, default=0)
    last_viewed_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    # [{"verdict": "approve"|"changes", "name": str, "comment": str, "at": iso}]
    feedback: Mapped[list[Any]] = mapped_column(JSON, default=list)


class QrLink(Base):
    """A short link for a QR code that counts scans before sending people on to the real address.
    Only a count per day is kept: no addresses, devices or cookies."""
    __tablename__ = "qr_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    target_url: Mapped[str] = mapped_column(String(2000))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class QrScanDay(Base):
    __tablename__ = "qr_scan_days"
    link_id: Mapped[int] = mapped_column(ForeignKey("qr_links.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


# --------------------------------------------------------------------------
# Venue Event Mode (optional; see venue.py). Data is kept when the mode is turned off.
# --------------------------------------------------------------------------
class VenueLevel(Base):
    __tablename__ = "venue_levels"
    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(80))
    order: Mapped[int] = mapped_column(Integer, default=0)  # 0 = ground, negative = basement
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class VenueRoom(Base):
    __tablename__ = "venue_rooms"
    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    level_id: Mapped[int | None] = mapped_column(ForeignKey("venue_levels.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    x: Mapped[float | None] = mapped_column(Float, nullable=True)  # site plan metres, north-up
    y: Mapped[float | None] = mapped_column(Float, nullable=True)
    background_id: Mapped[int | None] = mapped_column(ForeignKey("venue_backgrounds.id", ondelete="SET NULL"), nullable=True)
    closed: Mapped[bool] = mapped_column(Boolean, default=False)  # live closure: routes avoid it
    deleted_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class VenueLocation(Base):
    """Where a wayfinding screen stands. Sets its level, its facing and its route table."""
    __tablename__ = "venue_locations"
    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    level_id: Mapped[int | None] = mapped_column(ForeignKey("venue_levels.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    x: Mapped[float | None] = mapped_column(Float, nullable=True)
    y: Mapped[float | None] = mapped_column(Float, nullable=True)
    facing_deg: Mapped[float | None] = mapped_column(Float, nullable=True)  # compass direction the screen faces
    lift_arrow: Mapped[str | None] = mapped_column(String(12), nullable=True)  # way to the nearest lift
    stairs_arrow: Mapped[str | None] = mapped_column(String(12), nullable=True)
    accessible_only: Mapped[bool] = mapped_column(Boolean, default=False)  # always prefer lifts
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class VenueRoute(Base):
    __tablename__ = "venue_routes"
    __table_args__ = (UniqueConstraint("location_id", "room_id", name="uq_venue_route"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    location_id: Mapped[int] = mapped_column(ForeignKey("venue_locations.id", ondelete="CASCADE"), index=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("venue_rooms.id", ondelete="CASCADE"), index=True)
    arrow: Mapped[str] = mapped_column(String(12))  # up|down|left|right|up_left|up_right|down_left|down_right
    via: Mapped[str] = mapped_column(String(8), default="same")  # same|lift|stairs
    target_level_id: Mapped[int | None] = mapped_column(ForeignKey("venue_levels.id", ondelete="SET NULL"), nullable=True)
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)


class VenueBackground(Base):
    __tablename__ = "venue_backgrounds"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10))  # media|color|gradient
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True)
    value: Mapped[str | None] = mapped_column(String(300), nullable=True)  # colour or CSS gradient
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class VenueBooking(Base):
    __tablename__ = "venue_bookings"
    id: Mapped[int] = mapped_column(primary_key=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    client_name: Mapped[str] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)  # optional event name
    logo_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True)
    day: Mapped[date] = mapped_column(Date, index=True)          # local date in the site's time zone
    start_time: Mapped[str] = mapped_column(String(5))          # HH:MM local
    end_time: Mapped[str] = mapped_column(String(5))            # at or before start = next day
    show_before_min: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = venue default
    hide_after_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    background_id: Mapped[int | None] = mapped_column(ForeignKey("venue_backgrounds.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="scheduled")  # draft|scheduled|cancelled (active/ended derived)
    source: Mapped[str | None] = mapped_column(String(40), nullable=True)  # manual|csv|ics|api, for later integrations
    external_id: Mapped[str | None] = mapped_column(String(300), nullable=True, index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow, onupdate=utcnow)

    rooms: Mapped[list["VenueBookingRoom"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class VenueBookingRoom(Base):
    __tablename__ = "venue_booking_rooms"
    booking_id: Mapped[int] = mapped_column(ForeignKey("venue_bookings.id", ondelete="CASCADE"), primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("venue_rooms.id", ondelete="CASCADE"), primary_key=True)


class VenueDisplayLink(Base):
    """A revocable secret address for a room door or wayfinding page, for use as a web page or a
    web zone in another signage system. Only a hash of the token is kept."""
    __tablename__ = "venue_display_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(12))  # door|wayfinding
    target_id: Mapped[int] = mapped_column(Integer)  # room id or location id
    name: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class ServerProfile(Base):
    """A pair of server addresses players use: primary, and secondary to fail over to. Profiles are
    assigned to a site (venue) or chosen per player, and are sent to players in their manifest, so a
    move to new hosting (another building, or a cloud provider) is a profile change, not a rebuild.
    Both addresses must reach the same SIGNMASTER data (a standby restored from backup, a replica,
    or the same server under another name), because player credentials live in that data."""
    __tablename__ = "server_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    primary_url: Mapped[str] = mapped_column(String(500))
    secondary_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    environment: Mapped[str] = mapped_column(String(20), default="local")  # local|cloud|staging
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class ProofBlock(Base):
    """One sealed day of playback records (proof.py): Merkle root of the day's plays, chained to the
    previous day's block so any later change shows."""
    __tablename__ = "proof_blocks"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, unique=True, index=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
    root: Mapped[str] = mapped_column(String(64))
    prev_hash: Mapped[str] = mapped_column(String(64))
    block_hash: Mapped[str] = mapped_column(String(64))
    sealed_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class AdReservation(Base):
    """A booked share of airtime for an advertiser on chosen players between two dates."""
    __tablename__ = "ad_reservations"
    id: Mapped[int] = mapped_column(primary_key=True)
    advertiser: Mapped[str] = mapped_column(String(200))
    share: Mapped[float] = mapped_column(Float)  # % of loop airtime
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    player_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="confirmed")  # held|confirmed|cancelled
    content_keys: Mapped[list[Any]] = mapped_column(JSON, default=list)  # "media:5", "layout:2"
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class Poll(Base):
    """A question shown on screens; people answer on their phone through a QR code."""
    __tablename__ = "polls"
    id: Mapped[int] = mapped_column(primary_key=True)
    question: Mapped[str] = mapped_column(String(300))
    options: Mapped[list[Any]] = mapped_column(JSON, default=list)
    token: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    open: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class PollVote(Base):
    __tablename__ = "poll_votes"
    __table_args__ = (UniqueConstraint("poll_id", "voter", name="uq_poll_voter"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    poll_id: Mapped[int] = mapped_column(ForeignKey("polls.id", ondelete="CASCADE"), index=True)
    option: Mapped[int] = mapped_column(Integer)
    voter: Mapped[str] = mapped_column(String(64))  # salted hash of a browser cookie: one vote each, nobody identified
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class AudienceSample(Base):
    """Anonymous audience counts from a player's sensor, per time bucket. Counts only: no images,
    faces or device identifiers are ever stored."""
    __tablename__ = "audience_samples"
    __table_args__ = (Index("ix_audience_player_time", "player_id", "bucket"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[str] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"))
    bucket: Mapped[datetime] = mapped_column(TZDateTime())  # start of the 15-minute bucket (UTC)
    people: Mapped[int] = mapped_column(Integer, default=0)
    near: Mapped[int] = mapped_column(Integer, default=0)
    dwell_s: Mapped[float] = mapped_column(Float, default=0)
    source: Mapped[str] = mapped_column(String(40), default="sensor")  # sensor|simulated


class ContentRequest(Base):
    """The request and approval inbox: staff ask for a change ("update the lunch menu"), and the public
    send photos to a moderated photo wall. Nothing reaches a screen until someone approves it."""
    __tablename__ = "content_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), default="request")  # request|submission
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    submitted_by: Mapped[str] = mapped_column(String(200))  # a username, or "public: <name given>"
    status: Mapped[str] = mapped_column(String(20), default="new")  # new|approved|rejected|done
    decided_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class Queue(Base):
    """A virtual queue: people take a number on their phone (tap-to-queue) and staff call the next one.
    Its numbers are mirrored into a push data source, so any layout can show "Now serving"."""
    __tablename__ = "queues"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    prefix: Mapped[str] = mapped_column(String(4), default="")
    token: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    next_number: Mapped[int] = mapped_column(Integer, default=1)
    serving: Mapped[int | None] = mapped_column(Integer, nullable=True)
    datasource_id: Mapped[int | None] = mapped_column(ForeignKey("data_sources.id", ondelete="SET NULL"), nullable=True)
    open: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)


class QueueTicket(Base):
    __tablename__ = "queue_tickets"
    id: Mapped[int] = mapped_column(primary_key=True)
    queue_id: Mapped[int] = mapped_column(ForeignKey("queues.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="waiting")  # waiting|called|done|no_show|left
    browser: Mapped[str] = mapped_column(String(64), index=True)  # random cookie value, no identity
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    called_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)


class StaffCall(Base):
    """Someone at a screen pressed "call staff" (a touch button, a voice command or the phone page)."""
    __tablename__ = "staff_calls"
    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[str | None] = mapped_column(ForeignKey("players.id", ondelete="SET NULL"), nullable=True)
    site_id: Mapped[int | None] = mapped_column(ForeignKey("sites.id", ondelete="SET NULL"), nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="touch")  # touch|voice|phone
    note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
    done_at: Mapped[datetime | None] = mapped_column(TZDateTime(), nullable=True)
    done_by: Mapped[str | None] = mapped_column(String(200), nullable=True)


class ConfigVersion(Base):
    """One saved version of a playlist, schedule, layout, player's settings or the server settings,
    kept while configuration history is on, so it can be compared and restored."""
    __tablename__ = "config_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(20), index=True)  # playlist|schedule|layout|player|settings
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200), default="")
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    actor: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(TZDateTime(), default=utcnow)
