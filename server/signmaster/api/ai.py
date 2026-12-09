"""Writing help in the Studio (Claude, through the admin's Anthropic API key)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import ai
from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..ratelimit import limiter

router = APIRouter(prefix="/ai", tags=["ai"])


class AIConfigIn(BaseModel):
    enabled: bool | None = None
    api_key: str | None = Field(default=None, max_length=400)
    clear_key: bool = False


class Box(BaseModel):
    w: float
    h: float
    font_size: float | None = None


class WriteIn(BaseModel):
    mode: str
    text: str = Field(default="", max_length=ai.MAX_TEXT)
    brief: str = Field(default="", max_length=ai.MAX_BRIEF)
    language: str = Field(default="", max_length=40)
    kind: str = "text"
    box: Box | None = None
    layout_name: str = Field(default="", max_length=200)
    other_text: list[str] = Field(default_factory=list, max_length=40)


def _fail(exc: ai.AIError):
    raise HTTPException(exc.status, str(exc))


@router.get("/status")
def status(actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    return {"enabled": ai.load_config(db)["enabled"]}


@router.get("/config")
def get_config(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    return ai.public_config(ai.load_config(db))


@router.put("/config")
def put_config(body: AIConfigIn, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    values: dict[str, Any] = body.model_dump(exclude_none=True)
    new_key = (body.api_key or "").strip()
    try:
        if new_key and new_key != ai.MASK:
            ai.check_key(new_key)
        out = ai.save_config(db, values)
    except ai.AIError as exc:
        _fail(exc)
    audit(db, actor, "settings.ai", "settings", None,
          {"enabled": out["enabled"], "key_changed": bool(new_key and new_key != ai.MASK) or body.clear_key})
    db.commit()
    return out


@router.post("/write")
def write(body: WriteIn, actor: Actor = Depends(require("content.write")), db: Session = Depends(get_db)):
    if not limiter.hit(f"ai:{actor.name}", 20, 60) or not limiter.hit(f"ai:{actor.name}:hour", 200, 3600):
        raise HTTPException(429, "That's a lot of requests. Wait a minute and try again.")
    try:
        options = ai.suggest(db, body.mode, body.text, body.brief, language=body.language,
                             box=body.box.model_dump() if body.box else None, layout_name=body.layout_name,
                             other_text=body.other_text, kind="ticker" if body.kind == "ticker" else "text")
    except ai.AIError as exc:
        _fail(exc)
    return {"options": options}
