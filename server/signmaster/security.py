"""Password hashing, tokens, pairing codes and role permissions."""
from __future__ import annotations

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

# Argon2id with OWASP-recommended parameters (m=19 MiB, t=2, p=1 minimum; we use 64 MiB, t=3).
_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16)

# Pairing alphabet: no 0/O/1/I/L to avoid misreading on screens. 31 symbols -> ~39.6 bits for 8 chars.
PAIRING_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
PAIRING_CODE_LENGTH = 8


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(stored_hash)
    except InvalidHashError:
        return True


def validate_password_strength(password: str) -> str | None:
    if len(password) < 10:
        return "Password must be at least 10 characters."
    if password.lower() == password or password.upper() == password or not any(c.isdigit() for c in password):
        return "Password must contain upper-case, lower-case and numeric characters."
    return None


def new_token(prefix: str = "", nbytes: int = 32) -> str:
    return prefix + secrets.token_urlsafe(nbytes)


def token_hash(token: str) -> str:
    """Fast hash for high-entropy random tokens (not passwords)."""
    return hashlib.sha256(token.encode()).hexdigest()


def constant_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def new_pairing_code() -> str:
    return "".join(secrets.choice(PAIRING_ALPHABET) for _ in range(PAIRING_CODE_LENGTH))


def normalize_pairing_code(code: str) -> str:
    c = "".join(ch for ch in code.upper() if ch.isalnum())
    return c.replace("O", "0").replace("I", "1").replace("L", "1")


def pairing_code_hash(code: str) -> str:
    return token_hash("pair:" + normalize_pairing_code(code))


# --------------------------------------------------------------------------
# Roles and permissions
# --------------------------------------------------------------------------
ALL_PERMISSIONS = {
    "players.read", "players.manage", "players.pair", "display.control",
    "media.read", "media.write", "content.read", "content.write", "content.approve",
    "schedules.read", "schedules.write", "deploy.publish",
    "reports.read", "monitoring.read",
    "users.manage", "system.manage", "integrations.manage",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": set(ALL_PERMISSIONS),
    "editor": {
        "players.read", "display.control", "media.read", "media.write", "content.read", "content.write",
        "schedules.read", "schedules.write", "deploy.publish", "reports.read", "monitoring.read",
    },
    "viewer": {"players.read", "media.read", "content.read", "schedules.read", "reports.read", "monitoring.read"},
}

ROLES = tuple(ROLE_PERMISSIONS)


def role_has(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())
