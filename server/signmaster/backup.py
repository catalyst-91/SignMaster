"""Backup, verification and restore.

Backup file format (``.smbak``) is a ZIP archive containing::

    backup.json             metadata + sha256 of every file
    db/signmaster.db        consistent SQLite snapshot (online backup API)
    export/settings.json    human-readable configuration/schedule export
    keys/secret.key         key for the encrypted credentials in the database (when stored in a file)
    media/...               (optional) media library

Encrypted backups wrap the ZIP in a chunked AES-256-GCM container::

    b"SMBAKENC1" | salt(16) | nonce_prefix(8) | { len(4) | ciphertext+tag }...

with the key derived from the password by scrypt (n=2**15, r=8, p=1). Each chunk
uses nonce = prefix || counter(4) and associated data marking the final chunk,
which prevents truncation and reordering.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import struct
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import __version__
from .config import get_settings
from .models import BackupRecord, DataSource, Layout, Player, PlayerGroup, Playlist, Schedule, Setting, Site

MAGIC = b"SMBAKENC1"
CHUNK = 4 * 1024 * 1024


class BackupError(Exception):
    pass


def _derive(password: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode())


def encrypt_stream(src: BinaryIO, dst: BinaryIO, password: str) -> None:
    salt, prefix = os.urandom(16), os.urandom(8)
    aes = AESGCM(_derive(password, salt))
    dst.write(MAGIC + salt + prefix)
    counter = 0
    chunk = src.read(CHUNK)
    while True:
        nxt = src.read(CHUNK)
        final = not nxt
        ct = aes.encrypt(prefix + struct.pack(">I", counter), chunk, b"final" if final else b"more")
        dst.write(struct.pack(">I", len(ct)) + ct)
        counter += 1
        if final:
            break
        chunk = nxt


def decrypt_stream(src: BinaryIO, dst: BinaryIO, password: str) -> None:
    if src.read(len(MAGIC)) != MAGIC:
        raise BackupError("Not an encrypted SIGNMASTER backup")
    salt, prefix = src.read(16), src.read(8)
    aes = AESGCM(_derive(password, salt))
    counter = 0
    while True:
        hdr = src.read(4)
        if len(hdr) < 4:
            raise BackupError("Backup is truncated")
        (n,) = struct.unpack(">I", hdr)
        ct = src.read(n)
        nonce = prefix + struct.pack(">I", counter)
        try:
            pt = aes.decrypt(nonce, ct, b"more")
            final = False
        except Exception:
            try:
                pt = aes.decrypt(nonce, ct, b"final")
                final = True
            except Exception as exc:
                raise BackupError("Wrong password or corrupted backup") from exc
        dst.write(pt)
        counter += 1
        if final:
            if src.read(1):
                raise BackupError("Unexpected data after final chunk")
            return


def is_encrypted(path: Path) -> bool:
    with open(path, "rb") as f:
        return f.read(len(MAGIC)) == MAGIC


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def sqlite_db_path() -> Path:
    url = get_settings().db_url
    if not url.startswith("sqlite:///"):
        raise BackupError("Built-in database backup supports SQLite. For PostgreSQL use pg_dump (see docs/BACKUP_RECOVERY.md).")
    return Path(url[len("sqlite:///"):])


def snapshot_sqlite(dest: Path) -> None:
    src = sqlite3.connect(str(sqlite_db_path()))
    dst = sqlite3.connect(str(dest))
    with dst:
        src.backup(dst)
    dst.close()
    src.close()


def export_config(db: Session) -> dict[str, Any]:
    def rows(model, cols):
        return [{c: getattr(r, c) for c in cols} for r in db.scalars(select(model))]

    return {
        "exported_at": datetime.now(timezone.utc).isoformat(), "version": __version__,
        "settings": {s.key: s.value for s in db.scalars(select(Setting))},
        "sites": rows(Site, ["id", "name", "timezone", "address"]),
        "groups": rows(PlayerGroup, ["id", "name", "site_id", "description"]),
        "players": rows(Player, ["id", "name", "site_id", "platform", "orientation", "resolution_override",
                                 "timezone", "default_playlist_id", "sync_group_id", "maintenance", "tags"]),
        "playlists": [{"id": p.id, "name": p.name, "items": [
            {"type": i.item_type, "media_id": i.media_id, "layout_id": i.layout_id, "duration_ms": i.duration_ms}
            for i in p.items]} for p in db.scalars(select(Playlist))],
        "layouts": rows(Layout, ["id", "name", "width", "height", "document", "duration_ms", "is_template"]),
        "schedules": [{"id": s.id, "name": s.name, "content_type": s.content_type, "playlist_id": s.playlist_id,
                       "layout_id": s.layout_id, "media_id": s.media_id, "start_date": s.start_date,
                       "end_date": s.end_date, "start_time": s.start_time, "end_time": s.end_time,
                       "days": s.days_of_week, "priority": s.priority, "is_emergency": s.is_emergency,
                       "targets": [{"player_id": t.player_id, "group_id": t.group_id} for t in s.targets]}
                      for s in db.scalars(select(Schedule))],
        "datasources": rows(DataSource, ["id", "name", "kind", "refresh_seconds"]),
    }


def create_backup(db: Session, *, include_media: bool = False, password: str | None = None,
                  kind: str = "manual", note: str | None = None) -> BackupRecord:
    s = get_settings()
    s.backup_path.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    name = f"signmaster-{stamp}-{kind}{'-media' if include_media else ''}.smbak"
    final = s.backup_path / name
    i = 1
    while final.exists():
        final = s.backup_path / name.replace(".smbak", f"-{i}.smbak")
        i += 1
    with tempfile.TemporaryDirectory(dir=s.data_dir / "tmp") as td:
        tdp = Path(td)
        snap = tdp / "signmaster.db"
        snapshot_sqlite(snap)
        export = tdp / "settings.json"
        export.write_text(json.dumps(export_config(db), default=str, indent=2))
        files = {"db/signmaster.db": snap, "export/settings.json": export}
        # The key for stored credentials, so the backup restores on another machine. Not present
        # when the key comes from SIGNMASTER_SECRET_KEY: keep that value safe separately.
        from . import secretbox
        if secretbox.key_path().exists():
            files["keys/secret.key"] = secretbox.key_path()
        if include_media and s.media_path.exists():
            for p in s.media_path.rglob("*"):
                if p.is_file() and not p.name.endswith(".part.mp4"):
                    files["media/" + p.relative_to(s.media_path).as_posix()] = p
        meta = {"format": 1, "app_version": __version__, "created_at": datetime.now(timezone.utc).isoformat(),
                "includes_media": include_media, "files": {k: _sha256(v) for k, v in files.items()}}
        from .db import current_revision
        try:
            meta["schema_revision"] = current_revision()
        except Exception:
            meta["schema_revision"] = None
        zpath = tdp / "backup.zip"
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            z.writestr("backup.json", json.dumps(meta, indent=2))
            for arc, p in files.items():
                ctype = zipfile.ZIP_STORED if arc.startswith("media/") else zipfile.ZIP_DEFLATED
                z.write(p, arc, compress_type=ctype)
        if password:
            with open(zpath, "rb") as src, open(final, "wb") as dst:
                encrypt_stream(src, dst, password)
        else:
            shutil.move(str(zpath), final)
    rec = BackupRecord(filename=final.name, size=final.stat().st_size, sha256=_sha256(final),
                       encrypted=bool(password), includes_media=include_media, kind=kind, note=note)
    db.add(rec)
    db.commit()
    return rec


def _open_zip(path: Path, password: str | None, workdir: Path) -> Path:
    if is_encrypted(path):
        if not password:
            raise BackupError("Backup is encrypted; a password is required")
        out = workdir / "decrypted.zip"
        with open(path, "rb") as src, open(out, "wb") as dst:
            decrypt_stream(src, dst, password)
        return out
    return path


def verify_backup(path: Path, password: str | None = None) -> dict[str, Any]:
    """Check archive integrity, per-file checksums and SQLite integrity. Raises BackupError."""
    s = get_settings()
    with tempfile.TemporaryDirectory(dir=s.data_dir / "tmp") as td:
        zpath = _open_zip(path, password, Path(td))
        try:
            z = zipfile.ZipFile(zpath)
        except zipfile.BadZipFile as exc:
            raise BackupError("Backup archive is corrupted") from exc
        with z:
            meta = json.loads(z.read("backup.json"))
            for arc, expected in meta["files"].items():
                h = hashlib.sha256()
                with z.open(arc) as f:
                    for b in iter(lambda: f.read(1024 * 1024), b""):
                        h.update(b)
                if h.hexdigest() != expected:
                    raise BackupError(f"Checksum mismatch for {arc}")
            dbfile = Path(td) / "verify.db"
            with z.open("db/signmaster.db") as f, open(dbfile, "wb") as out:
                shutil.copyfileobj(f, out)
            con = sqlite3.connect(str(dbfile))
            try:
                res = con.execute("PRAGMA integrity_check").fetchone()[0]
                users = con.execute("SELECT count(*) FROM users").fetchone()[0]
            finally:
                con.close()
            if res != "ok":
                raise BackupError(f"Database integrity check failed: {res}")
    return {"ok": True, "app_version": meta.get("app_version"), "created_at": meta.get("created_at"),
            "schema_revision": meta.get("schema_revision"), "includes_media": meta.get("includes_media"),
            "files": len(meta["files"]), "users": users}


def stage_restore(path: Path, password: str | None = None) -> Path:
    """Verify and extract a backup into ``<data>/restore-pending``; applied at next server start."""
    verify_backup(path, password)
    s = get_settings()
    pending = s.data_dir / "restore-pending"
    if pending.exists():
        shutil.rmtree(pending)
    pending.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=s.data_dir / "tmp") as td:
        zpath = _open_zip(path, password, Path(td))
        with zipfile.ZipFile(zpath) as z:
            for member in z.namelist():
                target = (pending / member).resolve()
                if not str(target).startswith(str(pending.resolve())):
                    raise BackupError("Unsafe path in archive")
            z.extractall(pending)
    return pending


def apply_pending_restore() -> bool:
    """Apply a staged restore. Must run before the database engine is opened."""
    s = get_settings()
    pending = s.data_dir / "restore-pending"
    if not (pending / "db" / "signmaster.db").exists():
        return False
    dbp = sqlite_db_path()
    safety = s.backup_path / f"pre-restore-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.db"
    s.backup_path.mkdir(parents=True, exist_ok=True)
    if dbp.exists():
        shutil.copy2(dbp, safety)
    for suffix in ("-wal", "-shm"):
        Path(str(dbp) + suffix).unlink(missing_ok=True)
    shutil.copy2(pending / "db" / "signmaster.db", dbp)
    key_src = pending / "keys" / "secret.key"
    if key_src.exists():
        # Credentials in the restored database are encrypted with the backup's key.
        from . import secretbox
        kp = secretbox.key_path()
        if kp.exists() and kp.read_bytes() != key_src.read_bytes():
            shutil.copy2(kp, s.backup_path / f"secret.key.pre-restore-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(key_src, kp)
        os.chmod(kp, 0o600)
        secretbox.reset_cache()
    media_src = pending / "media"
    if media_src.exists():
        for p in media_src.rglob("*"):
            if p.is_file():
                dest = s.media_path / p.relative_to(media_src)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, dest)
    shutil.rmtree(pending)
    return True


def prune_backups(db: Session, keep: int) -> int:
    autos = list(db.scalars(select(BackupRecord).where(BackupRecord.kind == "auto").order_by(BackupRecord.id.desc())))
    removed = 0
    for rec in autos[keep:]:
        (get_settings().backup_path / rec.filename).unlink(missing_ok=True)
        db.delete(rec)
        removed += 1
    db.commit()
    return removed
