from signmaster.security import (
    PAIRING_ALPHABET, hash_password, needs_rehash, new_pairing_code, normalize_pairing_code, pairing_code_hash,
    role_has, validate_password_strength, verify_password,
)


def test_argon2id_hash_and_verify():
    h = hash_password("CorrectHorse9Battery")
    assert h.startswith("$argon2id$")
    assert verify_password(h, "CorrectHorse9Battery")
    assert not verify_password(h, "wrong")
    assert not verify_password("not-a-hash", "x")
    assert not needs_rehash(h)


def test_pairing_codes_are_8_chars_from_unambiguous_alphabet():
    codes = {new_pairing_code() for _ in range(2000)}
    assert len(codes) == 2000  # no collisions in a small sample
    for c in codes:
        assert len(c) == 8 and set(c) <= set(PAIRING_ALPHABET)
    assert not set("01OIL") & set(PAIRING_ALPHABET)


def test_pairing_code_normalisation():
    assert normalize_pairing_code("ab cd-23 45") == "ABCD2345"
    assert pairing_code_hash("abcd2345") == pairing_code_hash("ABCD-2345")


def test_password_policy():
    assert validate_password_strength("short1A")
    assert validate_password_strength("alllowercase123")
    assert validate_password_strength("NoDigitsHereAtAll")
    assert validate_password_strength("GoodPassw0rd") is None


def test_roles():
    assert role_has("admin", "users.manage")
    assert role_has("editor", "content.write") and not role_has("editor", "users.manage")
    assert not role_has("viewer", "media.write") and role_has("viewer", "media.read")


def _req(peer, xff=None):
    from starlette.requests import Request
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "client": (peer, 1234), "headers": headers})


def test_client_ip_ignores_forwarded_header_by_default(tmp_path, monkeypatch):
    from signmaster.config import reset_settings
    from signmaster.deps import client_ip
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SIGNMASTER_TRUSTED_PROXIES", raising=False)
    reset_settings()
    assert client_ip(_req("172.18.0.3", "203.0.113.9")) == "172.18.0.3"


def test_client_ip_from_trusted_proxy(tmp_path, monkeypatch):
    from signmaster.config import reset_settings
    from signmaster.deps import client_ip
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SIGNMASTER_TRUSTED_PROXIES", "172.16.0.0/12, 10.0.0.5")
    reset_settings()
    try:
        assert client_ip(_req("172.18.0.3", "203.0.113.9")) == "203.0.113.9"
        # A spoofed left-hand entry is ignored: the rightmost untrusted hop is the client.
        assert client_ip(_req("172.18.0.3", "1.2.3.4, 203.0.113.9, 10.0.0.5")) == "203.0.113.9"
        # Untrusted peers can't set their own address.
        assert client_ip(_req("198.51.100.7", "1.2.3.4")) == "198.51.100.7"
        # Garbage in the header falls back to the peer.
        assert client_ip(_req("172.18.0.3", "not-an-ip")) == "172.18.0.3"
        assert client_ip(_req("172.18.0.3")) == "172.18.0.3"
    finally:
        reset_settings()
