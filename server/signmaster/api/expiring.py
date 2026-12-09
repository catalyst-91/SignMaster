"""What's about to stop showing, what just stopped, and what's waiting for approval."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from .. import expiry
from ..db import get_db
from ..deps import Actor, require

router = APIRouter(tags=["content"])


@router.get("/content/expiring")
def expiring(days: int = Query(default=14, ge=1, le=90), actor: Actor = Depends(require("content.read")),
             db: Session = Depends(get_db)):
    return expiry.report(db, ahead_days=days)
