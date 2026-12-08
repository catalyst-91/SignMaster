"""Command line interface: ``signmaster <command>``.

Commands: run, migrate, downgrade, create-admin, reset-password, backup, verify-backup,
restore, export-config, version, doctor.
"""
from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def _setup_logging(level: str = "INFO") -> None:
    from .config import get_settings

    s = get_settings()
    s.ensure_dirs()
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(level)
    fh = RotatingFileHandler(s.data_dir / "logs" / "server.log", maxBytes=10 * 1024 * 1024, backupCount=5,
                             encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if sys.stderr:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)


def cmd_run(args: argparse.Namespace) -> int:
    import uvicorn

    from .config import get_settings
    from .main import create_app

    _setup_logging(args.log_level.upper())
    s = get_settings()
    # Command-line overrides win, and the rest of the app (discovery replies, logs) sees them too.
    if args.port:
        s.port = args.port
    if args.host:
        s.host = args.host
    kwargs = {}
    if s.tls_cert and s.tls_key:
        kwargs = {"ssl_certfile": str(s.tls_cert), "ssl_keyfile": str(s.tls_key)}
    # Behind a tunnel or reverse proxy (NAS / cloud installs) trust its forwarded headers, so audit logs,
    # rate limits and secure cookies see the real client address and scheme. Off unless configured.
    if s.trusted_proxies:
        kwargs.update(proxy_headers=True, forwarded_allow_ips=",".join(s.trusted_proxies))
    else:
        kwargs["proxy_headers"] = False
    uvicorn.run(create_app(), host=s.host, port=s.port, log_config=None, ws_ping_interval=20, **kwargs)
    return 0


def cmd_migrate(args: argparse.Namespace) -> int:
    from .config import get_settings
    from .db import current_revision, migrate

    get_settings().ensure_dirs()
    migrate(args.revision)
    print(f"Database at revision {current_revision()}")
    return 0


def cmd_downgrade(args: argparse.Namespace) -> int:
    from .db import current_revision, downgrade

    downgrade(args.revision)
    print(f"Database at revision {current_revision()}")
    return 0


def _read_password(prompt: str, value: str | None) -> str:
    if value:
        return value
    pw = getpass.getpass(prompt)
    if pw != getpass.getpass("Confirm: "):
        raise SystemExit("Passwords do not match")
    return pw


def cmd_create_admin(args: argparse.Namespace) -> int:
    from sqlalchemy import select

    from .config import get_settings
    from .db import migrate, session_scope
    from .models import Organization, Site, User
    from .security import hash_password, validate_password_strength

    get_settings().ensure_dirs()
    migrate()
    pw = _read_password("Password: ", args.password)
    if err := validate_password_strength(pw):
        raise SystemExit(err)
    with session_scope() as db:
        if db.scalar(select(User).where(User.username == args.username)):
            raise SystemExit("User already exists")
        if db.get(Organization, 1) is None:
            db.add(Organization(id=1, name="SIGNMASTER"))
        if not db.scalar(select(Site).limit(1)):
            db.add(Site(name="Main Site", timezone=get_settings().timezone))
        db.add(User(username=args.username, display_name=args.username, password_hash=hash_password(pw), role="admin"))
    print(f"Administrator '{args.username}' created")
    return 0


def cmd_reset_password(args: argparse.Namespace) -> int:
    from sqlalchemy import delete, select

    from .db import session_scope
    from .models import User, UserSession
    from .security import hash_password, validate_password_strength

    pw = _read_password("New password: ", args.password)
    if err := validate_password_strength(pw):
        raise SystemExit(err)
    with session_scope() as db:
        u = db.scalar(select(User).where(User.username == args.username))
        if not u:
            raise SystemExit("No such user")
        u.password_hash = hash_password(pw)
        u.locked_until, u.failed_logins, u.is_active = None, 0, True
        db.execute(delete(UserSession).where(UserSession.user_id == u.id))
    print("Password reset; all sessions for this user were revoked")
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    from .backup import create_backup
    from .db import migrate, session_scope

    migrate()
    with session_scope() as db:
        rec = create_backup(db, include_media=args.media, password=args.password, kind=args.kind)
        print(json.dumps({"filename": rec.filename, "size": rec.size, "sha256": rec.sha256}))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    from .backup import verify_backup

    print(json.dumps(verify_backup(Path(args.file), args.password), indent=2))
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    """Restore while the service is STOPPED (used by the restore wizard / migration guide)."""
    from .backup import apply_pending_restore, stage_restore
    from .config import get_settings
    from .db import migrate, reset_engine

    get_settings().ensure_dirs()
    stage_restore(Path(args.file), args.password)
    reset_engine()
    apply_pending_restore()
    migrate()  # bring restored database up to the current schema
    print("Restore complete. Start the SIGNMASTER service.")
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    from .backup import export_config
    from .db import session_scope

    with session_scope() as db:
        Path(args.output).write_text(json.dumps(export_config(db), default=str, indent=2))
    print(f"Wrote {args.output}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from . import __version__
    from .config import get_settings

    s = get_settings()
    report = {"version": __version__, "data_dir": str(s.data_dir), "database": s.db_url.split("://")[0],
              "ffmpeg": s.tool("ffmpeg"), "ffprobe": s.tool("ffprobe"), "port": s.port,
              "data_dir_writable": s.data_dir.exists() and __import__("os").access(s.data_dir, __import__("os").W_OK)}
    print(json.dumps(report, indent=2))
    return 0 if report["ffmpeg"] and report["ffprobe"] else 1


def cmd_self_update(args) -> int:
    import json as _json
    from . import updates
    if not args.apply:
        st = updates.check(force=True)
        print(_json.dumps({k: st.get(k) for k in ("current", "latest", "available", "error", "note")}, indent=2))
        return 0
    if updates.install_kind() != "linux-service":
        print("--apply is for Ubuntu installs made by install-ubuntu.sh. Use the dashboard (Windows) or "
              "pull a new image (Docker).")
        return 2
    if os.geteuid() != 0:
        print("Run as root (the signmaster-update service does this for you).")
        return 2
    r = updates.linux_apply()
    print(_json.dumps(r, indent=2))
    return 0 if r.get("ok") else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="signmaster", description="SIGNMASTER digital signage server")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the server")
    r.add_argument("--host")
    r.add_argument("--port", type=int)
    r.add_argument("--log-level", default="info")
    r.set_defaults(fn=cmd_run)
    m = sub.add_parser("migrate")
    m.add_argument("revision", nargs="?", default="head")
    m.set_defaults(fn=cmd_migrate)
    d = sub.add_parser("downgrade")
    d.add_argument("revision")
    d.set_defaults(fn=cmd_downgrade)
    a = sub.add_parser("create-admin")
    a.add_argument("username")
    a.add_argument("--password")
    a.set_defaults(fn=cmd_create_admin)
    rp = sub.add_parser("reset-password")
    rp.add_argument("username")
    rp.add_argument("--password")
    rp.set_defaults(fn=cmd_reset_password)
    b = sub.add_parser("backup")
    b.add_argument("--media", action="store_true")
    b.add_argument("--password")
    b.add_argument("--kind", default="manual")
    b.set_defaults(fn=cmd_backup)
    v = sub.add_parser("verify-backup")
    v.add_argument("file")
    v.add_argument("--password")
    v.set_defaults(fn=cmd_verify)
    rs = sub.add_parser("restore")
    rs.add_argument("file")
    rs.add_argument("--password")
    rs.set_defaults(fn=cmd_restore)
    e = sub.add_parser("export-config")
    e.add_argument("output")
    e.set_defaults(fn=cmd_export)
    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)
    up = sub.add_parser("self-update", help="check for a new release; with --apply install it (Ubuntu, as root)")
    up.add_argument("--apply", action="store_true")
    up.set_defaults(fn=cmd_self_update)
    sub.add_parser("version").set_defaults(fn=lambda a: print(__import__("signmaster").__version__) or 0)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
