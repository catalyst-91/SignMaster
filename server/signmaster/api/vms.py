"""Variable message sign API. Mounted only when SIGNMASTER_VMS_ENABLED=true (see docs/VMS.md)."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..deps import Actor, require
from ..vms import PROFILES, MultiError, VmsMessage, available_drivers, check_fit, from_multi, to_multi

router = APIRouter(tags=["vms"])


class PageIn(BaseModel):
    lines: list[str] = Field(default_factory=list, max_length=16)
    justify: Literal["left", "centre", "right"] = "centre"
    on_seconds: float = Field(3.0, ge=0, le=25.5)
    off_seconds: float = Field(0.0, ge=0, le=25.5)
    flash: bool = False


class MessageIn(BaseModel):
    pages: list[PageIn] = Field(default_factory=list, max_length=16)
    priority: int = 128
    duration_minutes: int | None = None
    beacons: bool = False


class PreviewIn(BaseModel):
    profile: str = "trailer-3x8"
    message: MessageIn | None = None
    multi: str | None = None   # alternatively, MULTI markup to check


@router.get("/vms/profiles")
def profiles(actor: Actor = Depends(require("content.read"))) -> list[dict[str, Any]]:
    return [p.to_dict() for p in PROFILES.values()]


@router.get("/vms/drivers")
def drivers(actor: Actor = Depends(require("content.read"))) -> list[dict[str, str]]:
    return available_drivers()


@router.post("/vms/preview")
def preview(body: PreviewIn, actor: Actor = Depends(require("content.read"))) -> dict[str, Any]:
    """Check a message against a sign profile and return its MULTI markup. Touches no hardware."""
    profile = PROFILES.get(body.profile)
    if not profile:
        raise HTTPException(404, f"Unknown sign profile {body.profile!r}")
    if body.message is not None:
        msg = VmsMessage.from_dict(body.message.model_dump())
    elif body.multi is not None:
        try:
            msg = from_multi(body.multi)
        except MultiError as e:
            raise HTTPException(422, str(e)) from None
    else:
        raise HTTPException(422, "Send a message or MULTI markup")
    problems = check_fit(msg, profile)
    return {"profile": profile.to_dict(), "multi": to_multi(msg), "message": msg.to_dict(),
            "fits": not problems,
            "problems": [{"page": p.page, "line": p.line, "message": p.message} for p in problems]}
