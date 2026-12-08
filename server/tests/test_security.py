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
