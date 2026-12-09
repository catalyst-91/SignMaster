import pytest

from conftest import ADMIN, login_as, make_user, upload_png
from signmaster.backup import BackupError, apply_pending_restore, verify_backup
from signmaster.config import get_settings



def _head():
    from alembic.script import ScriptDirectory
    from signmaster.db import alembic_config
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def test_backup_verify_and_download(admin):
    upload_png(admin)
    b = admin.post("/api/v1/backups", json={"include_media": True}).json()
    assert b["includes_media"] and not b["encrypted"]
    v = admin.post(f"/api/v1/backups/{b['id']}/verify", json={}).json()
    assert v["ok"] and v["users"] == 1 and v["schema_revision"] == _head()
    assert admin.get(f"/api/v1/backups/{b['id']}/download").status_code == 200


def test_encrypted_backup_requires_correct_password(admin):
    b = admin.post("/api/v1/backups", json={"password": "BackupPass123"}).json()
    assert b["encrypted"]
    assert admin.post(f"/api/v1/backups/{b['id']}/verify", json={}).status_code == 422
    assert admin.post(f"/api/v1/backups/{b['id']}/verify", json={"password": "wrongpass1"}).status_code == 422
    assert admin.post(f"/api/v1/backups/{b['id']}/verify", json={"password": "BackupPass123"}).json()["ok"]


def test_tampered_backup_detected(admin):
    b = admin.post("/api/v1/backups", json={"password": "BackupPass123"}).json()
    path = get_settings().backup_path / b["filename"]
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0xFF
    path.write_bytes(bytes(data))
    with pytest.raises(BackupError):
        verify_backup(path, "BackupPass123")


def test_restore_roundtrip(admin):
    b = admin.post("/api/v1/backups", json={}).json()
    make_user(admin, "after_backup", "viewer")  # will disappear after restore
    r = admin.post("/api/v1/backups/restore", data={"backup_id": str(b["id"])})
    assert r.status_code == 200 and r.json()["staged"]
    from signmaster.db import reset_engine
    reset_engine()
    assert apply_pending_restore()
    reset_engine()
    login_as(admin, "admin", ADMIN["password"])
    names = [u["username"] for u in admin.get("/api/v1/users").json()]
    assert names == ["admin"]
    assert list(get_settings().backup_path.glob("pre-restore-*.db"))  # safety copy kept


def test_config_export(admin):
    data = admin.get("/api/v1/export/config").json()
    assert {"settings", "schedules", "players", "playlists"} <= set(data)
