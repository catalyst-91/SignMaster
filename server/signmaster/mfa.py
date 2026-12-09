"""Two-factor sign-in: RFC 6238 time-based one-time passwords, recovery codes and the short-lived
challenge that sits between a correct password and a finished sign-in."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import threading
import time
from dataclasses import dataclass
from urllib.parse import quote, urlencode

PERIOD = 30
DIGITS = 6
WINDOW = 1  # accept one step either side for clock drift
RECOVERY_COUNT = 10
CHALLENGE_TTL = 300
CHALLENGE_ATTEMPTS = 5


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    s = secret.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def hotp(secret: str, counter: int, digits: int = DIGITS) -> str:
    mac = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    code = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % (10 ** digits)
    return str(code).zfill(digits)


def totp(secret: str, at: float | None = None) -> str:
    return hotp(secret, int((time.time() if at is None else at) // PERIOD))


def verify_totp(secret: str, code: str, last_step: int | None = None, at: float | None = None) -> int | None:
    """Return the matched time step, or None. A step at or before ``last_step`` is refused so a
    code can't be replayed."""
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(code) != DIGITS:
        return None
    now = int((time.time() if at is None else at) // PERIOD)
    for step in range(now - WINDOW, now + WINDOW + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(hotp(secret, step), code):
            return step
    return None


def otpauth_uri(secret: str, account: str, issuer: str) -> str:
    label = quote(f"{issuer}:{account}")
    return f"otpauth://totp/{label}?" + urlencode({"secret": secret, "issuer": issuer, "period": PERIOD,
                                                   "digits": DIGITS, "algorithm": "SHA1"})


def qr_svg(data: str) -> str:
    import io

    import segno
    buf = io.BytesIO()
    segno.make(data, error="m").save(buf, kind="svg", scale=5, border=2, dark="#000", light="#fff",
                                      xmldecl=False, svgns=True)
    return buf.getvalue().decode()


def _norm_recovery(code: str) -> str:
    return "".join(ch for ch in (code or "").lower() if ch.isalnum())


def recovery_hash(code: str) -> str:
    return hashlib.sha256(_norm_recovery(code).encode()).hexdigest()


def new_recovery_codes() -> tuple[list[str], list[str]]:
    """Plain codes (shown once) and their hashes (stored)."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    codes = []
    for _ in range(RECOVERY_COUNT):
        raw = "".join(secrets.choice(alphabet) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes, [recovery_hash(c) for c in codes]


def use_recovery_code(hashes: list[str] | None, code: str) -> list[str] | None:
    """Return the remaining hashes if ``code`` matched one, else None."""
    h = recovery_hash(code)
    if not hashes or len(_norm_recovery(code)) != 10:
        return None
    for i, stored in enumerate(hashes):
        if hmac.compare_digest(stored, h):
            return hashes[:i] + hashes[i + 1:]
    return None


@dataclass
class _Challenge:
    user_id: int
    expires: float
    attempts: int = 0


class ChallengeStore:
    """In-memory store of password-verified sign-ins waiting for a second factor."""

    def __init__(self) -> None:
        self._items: dict[str, _Challenge] = {}
        self._lock = threading.Lock()

    def create(self, user_id: int) -> str:
        token = "smm_" + secrets.token_urlsafe(24)
        now = time.monotonic()
        with self._lock:
            self._items = {k: v for k, v in self._items.items() if v.expires > now}
            self._items[token] = _Challenge(user_id, now + CHALLENGE_TTL)
        return token

    def attempt(self, token: str) -> int | None:
        """Count an attempt; return the user id while the challenge is still usable."""
        with self._lock:
            ch = self._items.get(token or "")
            if ch is None or ch.expires < time.monotonic() or ch.attempts >= CHALLENGE_ATTEMPTS:
                self._items.pop(token or "", None)
                return None
            ch.attempts += 1
            return ch.user_id

    def finish(self, token: str) -> None:
        with self._lock:
            self._items.pop(token, None)

    def reset(self) -> None:
        with self._lock:
            self._items.clear()


challenges = ChallengeStore()
