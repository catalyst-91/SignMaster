"""QR codes that count scans: a short link (/q/<code>) that adds one to today's count and sends the
person on. Only a number per day is stored, never addresses, devices or cookies."""
from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..deps import Actor, client_ip, require
from ..models import QrLink, QrScanDay
from ..ratelimit import limiter
from ..store import get_setting
from .common import get_or_404, iso

router = APIRouter(tags=["qr links"])
public = APIRouter(include_in_schema=False)
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alikes, for people who type the link


def _today(db: Session) -> date:
    try:
        tz = ZoneInfo(get_setting(db, "default_timezone") or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")
    return datetime.now(tz).date()


def _base(db: Session, request: Request) -> str:
    return (get_setting(db, "public_url") or "").strip().rstrip("/") or str(request.base_url).rstrip("/")


class LinkIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    target_url: str = Field(min_length=8, max_length=2000)
    active: bool = True

    @field_validator("target_url")
    @classmethod
    def _http(cls, v: str) -> str:
        v = v.strip()
        if not (v.startswith("https://") or v.startswith("http://")) or " " in v:
            raise ValueError("Enter a full web address starting with https://")
        return v


def _ser(db: Session, link: QrLink, request: Request, today: date) -> dict[str, Any]:
    rows = dict(db.execute(select(QrScanDay.day, QrScanDay.count).where(QrScanDay.link_id == link.id)).all())
    since = lambda d: sum(c for day, c in rows.items() if day > today - timedelta(days=d))  # noqa: E731
    return {"id": link.id, "code": link.code, "name": link.name, "target_url": link.target_url, "active": link.active,
            "short_url": f"{_base(db, request)}/q/{link.code}", "created_by": link.created_by, "created_at": iso(link.created_at),
            "scans": {"today": rows.get(today, 0), "week": since(7), "month": since(30), "all": sum(rows.values())}}


@router.get("/qr-links")
def list_links(request: Request, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    today = _today(db)
    return [_ser(db, x, request, today) for x in db.scalars(select(QrLink).order_by(QrLink.created_at.desc()))]


@router.post("/qr-links", status_code=201)
def create_link(body: LinkIn, request: Request, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(7))
        if not db.scalar(select(QrLink.id).where(QrLink.code == code)):
            break
    link = QrLink(code=code, name=body.name.strip(), target_url=body.target_url, active=body.active, created_by=actor.name)
    db.add(link)
    db.flush()
    audit(db, actor, "qr_link.create", "qr_link", link.id, {"name": link.name, "target": link.target_url})
    db.commit()
    return _ser(db, link, request, _today(db))


@router.put("/qr-links/{link_id}")
def update_link(link_id: int, body: LinkIn, request: Request, actor: Actor = Depends(require("content.write")),
                db: Session = Depends(get_db)):
    link = get_or_404(db, QrLink, link_id, "QR link")
    link.name, link.target_url, link.active = body.name.strip(), body.target_url, body.active
    audit(db, actor, "qr_link.update", "qr_link", link.id, {"name": link.name, "target": link.target_url, "active": link.active})
    db.commit()
    return _ser(db, link, request, _today(db))


@router.delete("/qr-links/{link_id}")
def delete_link(link_id: int, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    link = get_or_404(db, QrLink, link_id, "QR link")
    audit(db, actor, "qr_link.delete", "qr_link", link.id, {"name": link.name})
    db.delete(link)
    db.commit()
    return {"ok": True}


@router.get("/qr-links/{link_id}/scans")
def scans(link_id: int, days: int = Query(30, ge=1, le=366), actor: Actor = Depends(require("content.read")),
          db: Session = Depends(get_db)):
    get_or_404(db, QrLink, link_id, "QR link")
    today = _today(db)
    start = today - timedelta(days=days - 1)
    rows = dict(db.execute(select(QrScanDay.day, QrScanDay.count)
                           .where(QrScanDay.link_id == link_id, QrScanDay.day >= start)).all())
    return {"days": [{"day": (start + timedelta(days=i)).isoformat(), "count": rows.get(start + timedelta(days=i), 0)}
                     for i in range(days)]}


PAGE = """<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{title}</title><style>body{{font:17px/1.5 system-ui,sans-serif;margin:0;display:grid;place-items:center;min-height:100vh;
background:#f5f4fb;color:#24204a}}main{{max-width:28rem;padding:2rem;text-align:center}}</style></head>
<body><main><h1>{title}</h1><p>{text}</p></main></body></html>"""


@public.get("/q/{code}")
def scan(code: str, request: Request, db: Session = Depends(get_db)):
    link = db.scalar(select(QrLink).where(QrLink.code == code.lower()[:16]))
    if link is None or not link.active:
        return HTMLResponse(PAGE.format(title="This code isn't in use any more",
                                        text="The QR code you scanned has been turned off. Ask staff for the latest one."), status_code=404)
    # A phone re-opening the link within a few seconds is counted once.
    if limiter.hit(f"qr:{link.id}:{client_ip(request)}", 1, 10):
        day = _today(db)
        row = db.get(QrScanDay, (link.id, day))
        if row is None:
            db.add(QrScanDay(link_id=link.id, day=day, count=1))
        else:
            row.count += 1
        db.commit()
    return RedirectResponse(link.target_url, status_code=302, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


