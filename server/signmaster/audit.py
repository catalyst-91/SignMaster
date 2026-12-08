from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .models import AuditLog


def audit(db: Session, actor: Any, action: str, target_type: str | None = None,
          target_id: Any = None, detail: dict | None = None, ip: str | None = None) -> None:
    """Append an audit record. ``actor`` is an Actor, a player id string or None (system)."""
    actor_type, actor_id, actor_name = "system", None, "system"
    if actor is not None and hasattr(actor, "kind"):
        actor_type, actor_id, actor_name = actor.kind, str(actor.id), actor.name
        ip = ip or getattr(actor, "ip", None)
    elif isinstance(actor, str):
        actor_type, actor_id, actor_name = "device", actor, actor
    db.add(AuditLog(actor_type=actor_type, actor_id=actor_id, actor_name=actor_name, action=action,
                    target_type=target_type, target_id=None if target_id is None else str(target_id),
                    detail=detail or {}, ip=ip))
