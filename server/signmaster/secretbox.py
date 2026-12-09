"""Encryption at rest for integration credentials and webhook secrets.

Values are encrypted with AES-256-GCM and stored as ``enc:v1:<base64(nonce || ciphertext)>``.
The key comes from ``SIGNMASTER_SECRET_KEY`` (32 bytes, base64) when set, otherwise from
``<data_dir>/secret.key``, which is created on first use with owner-only permissions.

The key never lives in the database, so a copy of the database alone doesn't reveal credentials.
Backups include the key file so they can be restored on another machine: encrypt backups with a
password to protect it.

Values written before encryption existed are plain strings; they are read as they are and
encrypted the next time they are saved (migration 0004 encrypts them all at once).
"""
from __future__ import annotations

import base64
import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

log = logging.getLogger("signmaster.secretbox")

PREFIX = "enc:v1:"
KEY_FILE = "secret.key"
# Data source config keys holding credentials. Never returned to the dashboard after saving.
SECRET_KEYS = frozenset({"client_secret", "access_token", "bearer_token", "api_key", "password", "token",
                         "refresh_token", "webhook_url", "auth_token"})
_AAD = b"signmaster-secret-v1"


class SecretKeyError(RuntimeError):
    """The stored value can't be decrypted with the current key."""


def key_path() -> Path:
    from .config import get_settings
    return get_settings().data_dir / KEY_FILE


def _load_key(p: Path) -> bytes:
    env = os.environ.get("SIGNMASTER_SECRET_KEY", "").strip()
    if env:
        key = base64.b64decode(env)
        if len(key) != 32:
            raise SecretKeyError("SIGNMASTER_SECRET_KEY must be 32 bytes, base64-encoded")
        return key
    if p.exists():
        key = base64.b64decode(p.read_text().strip())
        if len(key) != 32:
            raise SecretKeyError(f"{p} does not hold a 32-byte key")
        return key
    p.parent.mkdir(parents=True, exist_ok=True)
    key = AESGCM.generate_key(bit_length=256)
    # Owner-only permissions; O_EXCL stops two processes writing different keys.
    try:
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _load_key(p)
    with os.fdopen(fd, "w") as f:
        f.write(base64.b64encode(key).decode() + "\n")
    log.info("Created encryption key for stored credentials at %s", p)
    return key


@lru_cache(maxsize=8)
def _aes_for(path: str, env: str) -> AESGCM:
    return AESGCM(_load_key(Path(path)))


def _aes() -> AESGCM:
    # Keyed on the key's location and the environment value, so a changed data folder or key
    # setting is picked up without a restart.
    return _aes_for(str(key_path()), os.environ.get("SIGNMASTER_SECRET_KEY", ""))


def reset_cache() -> None:
    """Forget loaded keys (after a restore replaces the key file)."""
    _aes_for.cache_clear()


def is_encrypted(value: Any) -> bool:
    return isinstance(value, str) and value.startswith(PREFIX)


def encrypt(value: str) -> str:
    if value is None or value == "" or is_encrypted(value):
        return value
    nonce = os.urandom(12)
    ct = _aes().encrypt(nonce, str(value).encode(), _AAD)
    return PREFIX + base64.b64encode(nonce + ct).decode()


def decrypt(value: Any) -> Any:
    if not is_encrypted(value):
        return value  # plain value from before encryption, or not a string
    raw = base64.b64decode(value[len(PREFIX):])
    try:
        return _aes().decrypt(raw[:12], raw[12:], _AAD).decode()
    except Exception as exc:  # wrong key or tampered value
        raise SecretKeyError("Stored credential can't be decrypted with this server's key") from exc


def encrypt_config(cfg: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(cfg, dict):
        return cfg
    return {k: (encrypt(v) if k in SECRET_KEYS and isinstance(v, str) else v) for k, v in cfg.items()}


def decrypt_config(cfg: dict[str, Any] | None) -> dict[str, Any] | None:
    """Decrypt secret fields. A field that can't be decrypted (key lost or replaced) reads as empty,
    so the integration reports a missing credential instead of the whole server failing."""
    if not isinstance(cfg, dict):
        return cfg
    out = {}
    for k, v in cfg.items():
        if k in SECRET_KEYS and is_encrypted(v):
            try:
                v = decrypt(v)
            except SecretKeyError:
                log.warning("Credential %r can't be decrypted; re-enter it in Integrations", k)
                v = None
        out[k] = v
    return out
