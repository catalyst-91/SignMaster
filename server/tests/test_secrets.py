import json
import sqlite3
import zipfile

from signmaster import secretbox


def raw_db(tmp_path):
    return sqlite3.connect(str(tmp_path / "signmaster.db"))


def _db_file(client):
    from signmaster.backup import sqlite_db_path
    return sqlite_db_path()


def test_roundtrip_and_tamper_detection(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    from signmaster.config import reset_settings
    reset_settings()
    enc = secretbox.encrypt("s3cret-token")
    assert enc.startswith("enc:v1:") and "s3cret" not in enc
    assert secretbox.encrypt("s3cret-token") != enc          # random nonce
    assert secretbox.decrypt(enc) == "s3cret-token"
    assert secretbox.encrypt(enc) == enc                      # never double-encrypted
    assert secretbox.decrypt("plain-old-value") == "plain-old-value"
    key = tmp_path / "secret.key"
    assert key.exists() and oct(key.stat().st_mode & 0o777) == "0o600"
    tampered = enc[:-4] + ("AAAA" if not enc.endswith("AAAA") else "BBBB")
    try:
        secretbox.decrypt(tampered)
        raise AssertionError("tampered value decrypted")
    except secretbox.SecretKeyError:
        pass
    reset_settings()


def test_datasource_credentials_are_encrypted_in_the_database(admin):
    r = admin.post("/api/v1/datasources", json={"name": "Sales", "kind": "salesforce", "config": {
        "my_domain": "example", "client_id": "cid", "client_secret": "TopSecret123",
        "soql": "SELECT Name FROM Account"}})
    assert r.status_code in (200, 201), r.text
    ds = r.json()
    # The dashboard never sees the secret back.
    assert ds["config"]["client_secret"] != "TopSecret123"
    # The database holds ciphertext, not the secret.
    con = sqlite3.connect(str(_db_file(admin)))
    raw = json.loads(con.execute("SELECT config FROM data_sources WHERE id = ?", (ds["id"],)).fetchone()[0])
    con.close()
    assert raw["client_secret"].startswith("enc:v1:") and "TopSecret123" not in json.dumps(raw)
    assert raw["client_id"] == "cid"                          # non-secret fields stay readable
    # The server itself still reads the real value.
    from signmaster.db import session_scope
    from signmaster.models import DataSource
    with session_scope() as db:
        assert db.get(DataSource, ds["id"]).config["client_secret"] == "TopSecret123"
    # Saving with the masked value keeps the stored secret.
    upd = admin.put(f"/api/v1/datasources/{ds['id']}", json={"name": "Sales", "kind": "salesforce",
                                                             "config": ds["config"], "refresh_seconds": 900})
    assert upd.status_code == 200, upd.text
    with session_scope() as db:
        assert db.get(DataSource, ds["id"]).config["client_secret"] == "TopSecret123"


def test_webhook_secret_encrypted_and_lost_key_reads_empty(admin, tmp_path):
    h = admin.post("/api/v1/webhooks", json={"name": "Ops", "url": "https://example.invalid/hook", "events": ["*"]})
    assert h.status_code == 201, h.text
    con = sqlite3.connect(str(_db_file(admin)))
    raw = con.execute("SELECT secret FROM webhooks").fetchone()[0]
    con.close()
    assert raw.startswith("enc:v1:")
    from signmaster.db import session_scope
    from signmaster.models import Webhook
    with session_scope() as db:
        real = db.query(Webhook).one().secret
    assert len(real) == 48 and not real.startswith("enc:")
    # Replace the key: stored secrets can no longer be read, and read as empty instead of crashing.
    key = secretbox.key_path()
    key.unlink()
    secretbox.reset_cache()
    with session_scope() as db:
        assert db.query(Webhook).one().secret == ""
    assert admin.get("/api/v1/webhooks").status_code == 200


def test_backup_carries_the_key_and_restore_reinstates_it(admin):
    admin.post("/api/v1/datasources", json={"name": "X", "kind": "x", "config": {"username": "acme", "bearer_token": "BT-1"}})
    b = admin.post("/api/v1/backups", json={}).json()
    from signmaster.config import get_settings
    path = get_settings().backup_path / b["filename"]
    with zipfile.ZipFile(path) as z:
        assert z.read("keys/secret.key") == secretbox.key_path().read_bytes()
    original = secretbox.key_path().read_bytes()
    # Lose the key, then restore: the backup's key comes back and the credential is readable again.
    from signmaster.backup import apply_pending_restore, stage_restore
    from signmaster.db import reset_engine, session_scope
    from signmaster.models import DataSource
    stage_restore(path)
    secretbox.key_path().write_text("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=\n")
    secretbox.reset_cache()
    reset_engine()
    assert apply_pending_restore()
    assert secretbox.key_path().read_bytes() == original
    with session_scope() as db:
        assert db.query(DataSource).one().config["bearer_token"] == "BT-1"


def test_migration_encrypts_existing_plaintext(tmp_path, monkeypatch):
    monkeypatch.setenv("SIGNMASTER_DATA_DIR", str(tmp_path))
    from signmaster.config import reset_settings, get_settings
    from signmaster.db import downgrade, migrate, reset_engine
    reset_settings()
    reset_engine()
    get_settings().ensure_dirs()
    migrate()
    downgrade("0003")
    con = raw_db(tmp_path)
    con.execute("INSERT INTO data_sources (name, kind, config, refresh_seconds, created_at) "
                "VALUES ('old', 'x', ?, 900, '2026-01-01 00:00:00')", (json.dumps({"username": "a", "bearer_token": "legacy"}),))
    con.commit()
    con.close()
    migrate()
    con = raw_db(tmp_path)
    raw = json.loads(con.execute("SELECT config FROM data_sources").fetchone()[0])
    con.close()
    assert raw["bearer_token"].startswith("enc:v1:") and raw["username"] == "a"
    assert secretbox.decrypt(raw["bearer_token"]) == "legacy"
    downgrade("0003")
    con = raw_db(tmp_path)
    assert json.loads(con.execute("SELECT config FROM data_sources").fetchone()[0])["bearer_token"] == "legacy"
    con.close()
    reset_engine()
    reset_settings()
