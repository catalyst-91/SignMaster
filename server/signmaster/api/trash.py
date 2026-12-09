"""Recently deleted: list, restore and remove for good."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import trash
from ..audit import audit
from ..db import get_db
from ..deps import Actor, require
from ..manifest import content_changed

router = APIRouter(tags=["trash"])
PERM = {"media": "media.write", "layout": "content.write", "playlist": "content.write"}


def _get(db: Session, actor: Actor, kind: str, item_id: int):
    model = trash.MODELS.get(kind)
    if model is None:
        raise HTTPException(404, "Unknown kind")
    if not actor.can(PERM[kind]):
        raise HTTPException(403, "You can't change this")
    obj = db.get(model, item_id)
    if obj is None or obj.deleted_at is None:
        raise HTTPException(404, "That isn't in Recently deleted")
    return obj


@router.get("/trash")
def list_trash(actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    rows = trash.listing(db)
    return {"keep_days": trash.KEEP_DAYS, "items": rows,
            "can_restore": {k: actor.can(p) for k, p in PERM.items()}, "can_purge": actor.can("system.manage")}


@router.post("/trash/{kind}/{item_id}/restore")
def restore(kind: str, item_id: int, actor: Actor = Depends(require("content.read")), db: Session = Depends(get_db)):
    obj = _get(db, actor, kind, item_id)
    trash.restore(obj)
    audit(db, actor, f"{kind}.restore", kind, item_id, {"name": obj.name})
    db.commit()
    content_changed(db)
    return {"ok": True, "name": obj.name}


@router.delete("/trash/{kind}/{item_id}")
def remove_for_good(kind: str, item_id: int, actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    obj = _get(db, actor, kind, item_id)
    name = obj.name
    paths = trash.purge(db, obj)
    audit(db, actor, f"{kind}.purge", kind, item_id, {"name": name})
    db.commit()
    trash.unlink(paths)
    content_changed(db)
    return {"ok": True}


@router.delete("/trash")
def empty(actor: Actor = Depends(require("system.manage")), db: Session = Depends(get_db)):
    paths, n = [], 0
    for kind in ("playlist", "layout", "media"):
        model = trash.MODELS[kind]
        for o in db.scalars(select(model).where(model.deleted_at.is_not(None))).all():
            paths += trash.purge(db, o)
            n += 1
    audit(db, actor, "trash.empty", "trash", None, {"count": n})
    db.commit()
    trash.unlink(paths)
    content_changed(db)
    return {"ok": True, "removed": n}
