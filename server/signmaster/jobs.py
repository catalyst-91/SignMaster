"""Background job queue (DB-backed, single worker thread) and periodic maintenance."""
from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import session_scope
from .events import hub
from .models import Alert, BackupRecord, DataSource, Holiday, Job, MediaAsset, PairingRequest, Player, PlayerLog

log = logging.getLogger("signmaster.jobs")

HANDLERS: dict[str, Callable[[Session, dict[str, Any]], None]] = {}


def handler(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn
    return deco


def enqueue(db: Session, kind: str, payload: dict[str, Any]) -> Job:
    job = Job(kind=kind, payload=payload)
    db.add(job)
    db.flush()
    return job


@handler("process_media")
def _process_media(db: Session, payload: dict[str, Any]) -> None:
    from .manifest import content_changed
    from .media_processing import process_asset

    asset = db.get(MediaAsset, payload["asset_id"])
    if asset is None:
        return
    process_asset(db, asset)
    db.commit()
    hub.notify_dashboards({"type": "media_updated", "id": asset.id, "status": asset.status})
    content_changed(db)


@handler("refresh_datasource")
def _refresh_ds(db: Session, payload: dict[str, Any]) -> None:
    from .datasources import refresh

    ds = db.get(DataSource, payload["id"])
    if ds:
        refresh(db, ds, force=True)


def run_pending_jobs(max_jobs: int = 100) -> int:
    """Process queued jobs synchronously (also used by tests). Returns processed count."""
    done = 0
    while done < max_jobs:
        with session_scope() as db:
            job = db.scalar(select(Job).where(Job.status == "queued").order_by(Job.id).limit(1))
            if job is None:
                break
            job.status, job.started_at, job.attempts = "running", datetime.now(timezone.utc), job.attempts + 1
            job_id, kind, payload = job.id, job.kind, dict(job.payload)
        try:
            with session_scope() as db:
                HANDLERS[kind](db, payload)
            status, err = "done", None
        except Exception as exc:  # pragma: no cover - defensive
            log.exception("job %s failed", job_id)
            status, err = "failed", str(exc)[:1000]
        with session_scope() as db:
            j = db.get(Job, job_id)
            if j:
                j.status, j.error, j.finished_at = status, err, datetime.now(timezone.utc)
        done += 1
    return done


# --------------------------------------------------------------------------
# Periodic maintenance
# --------------------------------------------------------------------------
def seed_holidays(db: Session, region: str, years: list[int]) -> int:
    import holidays as hol

    country, _, subdiv = region.partition("-")
    try:
        cal = hol.country_holidays(country, subdiv=subdiv or None, years=years)
    except Exception as exc:
        log.warning("holiday calendar unavailable for %s: %s", region, exc)
        return 0
    existing = set(db.scalars(select(Holiday.date).where(Holiday.region == region)))
    n = 0
    for d, name in sorted(cal.items()):
        if d not in existing:
            db.add(Holiday(date=d, name=name, region=region))
            n += 1
    db.commit()
    return n


def check_offline_players(db: Session) -> list[str]:
    s = get_settings()
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=s.offline_after_seconds)
    went_offline = []
    for p in db.scalars(select(Player).where(Player.revoked_at.is_(None), Player.last_heartbeat_at.is_not(None))):
        st = dict(p.status or {})
        online = p.last_heartbeat_at >= cutoff
        if st.get("online", True) and not online:
            st["online"] = False
            p.status = st
            went_offline.append(p.id)
            db.add(Alert(severity="warning", kind="player_offline", player_id=p.id,
                         message=f"Player '{p.name}' has stopped reporting (last heartbeat {p.last_heartbeat_at:%Y-%m-%d %H:%M} UTC)"))
            hub.emit("player.offline", {"player_id": p.id, "name": p.name})
    db.commit()
    return went_offline


def clear_finished_takeovers(db) -> int:
    """Players drop "show this now" content by themselves when it ends, even offline; this tidies the
    record and publishes a manifest without it."""
    from .manifest import publish_player
    now = datetime.now(timezone.utc)
    n = 0
    for p in db.scalars(select(Player).where(Player.takeover.is_not(None))).all():
        t = p.takeover or {}
        if not t.get("until") or datetime.fromisoformat(t["until"]) <= now:
            p.takeover = None
            publish_player(db, p, note="show now ended")
            n += 1
    if n:
        db.commit()
    return n


def periodic_tick(state: dict[str, float]) -> None:
    from .backup import create_backup, prune_backups
    from .datasources import refresh
    from .store import get_setting

    s = get_settings()
    now = time.time()
    with session_scope() as db:
        check_offline_players(db)
        db.execute(delete(PairingRequest).where(PairingRequest.expires_at < datetime.now(timezone.utc) - timedelta(hours=1)))
        if now - state.get("datasources", 0) > 30:
            state["datasources"] = now
            for ds in db.scalars(select(DataSource)).all():
                refresh(db, ds)
        try:
            from .api.cast import clear_finished as clear_finished_casts
            clear_finished_casts(db)
        except Exception:
            log.exception("screen sharing cleanup failed")
            db.rollback()
        try:
            clear_finished_takeovers(db)
        except Exception:
            log.exception("show-now cleanup failed")
            db.rollback()
        try:
            from . import conditions
            conditions.tick(db)
        except Exception:
            log.exception("conditions failed")
            db.rollback()
        if now - state.get("daily", 0) > 3600 * 6:
            state["daily"] = now
            region = get_setting(db, "holiday_region") or s.holiday_region
            y = date.today().year
            seed_holidays(db, region, [y, y + 1])
            db.execute(delete(PlayerLog).where(PlayerLog.created_at < datetime.now(timezone.utc) - timedelta(days=30)))
            try:
                from . import trash
                trash.purge_expired(db)
            except Exception:
                log.exception("Recently deleted clean-up failed")
                db.rollback()
        try:
            from . import roadmap
            roadmap.hot_swap_tick(db)
            if now - state.get("roadmap_hourly", 0) > 3600:
                state["roadmap_hourly"] = now
                roadmap.hourly(db)
        except Exception:
            log.exception("reliability and analytics jobs failed")
            db.rollback()
        try:
            from . import notify
            notify.tick(db)
        except Exception:
            log.exception("notifications failed")
            db.rollback()
        if now - state.get("updates", 0) > 60:
            state["updates"] = now
            try:
                from . import updates
                updates.tick(db)
            except Exception:
                log.exception("update check failed")
        if s.auto_backup_hours > 0:
            last = db.scalar(select(BackupRecord).where(BackupRecord.kind == "auto").order_by(BackupRecord.id.desc()).limit(1))
            if last is None or datetime.now(timezone.utc) - last.created_at > timedelta(hours=s.auto_backup_hours):
                try:
                    rec = create_backup(db, kind="auto")
                    prune_backups(db, s.backup_retention)
                    hub.emit("backup.completed", {"filename": rec.filename, "size": rec.size})
                except Exception:
                    log.exception("automatic backup failed")


class Worker:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.state: dict[str, float] = {}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="signmaster-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        last_tick = 0.0
        while not self._stop.is_set():
            try:
                run_pending_jobs(10)
                if time.time() - last_tick > 15:
                    last_tick = time.time()
                    periodic_tick(self.state)
            except Exception:  # pragma: no cover
                log.exception("worker loop error")
            self._stop.wait(1.0)


worker = Worker()
