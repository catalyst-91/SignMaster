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
# A site admin runs their own sites: everything an editor does, plus approving content, setting up
# screens and managing the people at those sites. Server settings and integrations stay with admins.
ROLE_PERMISSIONS["site_admin"] = ROLE_PERMISSIONS["editor"] | {
    "content.approve", "players.manage", "players.pair", "users.manage"}
# A super admin has everything at every site and is the only one who adds, changes or removes
# admins and other super admins. An admin has everything too, but only at the sites they are given.
ROLE_PERMISSIONS["super_admin"] = set(ALL_PERMISSIONS)
ROLE_PERMISSIONS = {k: ROLE_PERMISSIONS[k] for k in ("super_admin", "admin", "site_admin", "editor", "viewer")}
ADMIN_ROLES = frozenset({"super_admin", "admin"})

ROLES = tuple(ROLE_PERMISSIONS)

# Parts of SIGNMASTER that can be turned off for one person, whatever their role allows.
# key -> (label, permissions it takes away)
USER_SWITCHES: dict[str, tuple[str, frozenset[str]]] = {
    "uploads": ("Upload and change media", frozenset({"media.write"})),
    "designs": ("Create and edit designs and playlists", frozenset({"content.write"})),
    "schedules": ("Change schedules", frozenset({"schedules.write"})),
    "show_now": ("Show now, emergency messages and screen commands", frozenset({"display.control"})),
    "publish": ("Publish to screens", frozenset({"deploy.publish"})),
    "approve": ("Approve content", frozenset({"content.approve"})),
    "screens": ("Add, set up and restart screens", frozenset({"players.manage", "players.pair"})),
    "people": ("Manage people", frozenset({"users.manage"})),
    "reports": ("Reports", frozenset({"reports.read"})),
}


def denied_permissions(turned_off: list[str] | None) -> set[str]:
    out: set[str] = set()
    for key in turned_off or []:
        if key in USER_SWITCHES:
            out |= USER_SWITCHES[key][1]
    return out


def effective_permissions(role: str, turned_off: list[str] | None = None) -> set[str]:
    return ROLE_PERMISSIONS.get(role, set()) - denied_permissions(turned_off)


def role_has(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())
