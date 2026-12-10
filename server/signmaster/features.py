"""Optional features, switched on and off by an admin under Settings > Advanced.

Every optional feature is off until an admin turns it on. When a feature is off its menus, routes
and player content are hidden, but its data is kept, so turning it back on restores everything.
Flags are stored in the settings table under ``_features`` as ``{name: bool}``.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .store import get_setting, set_setting

KEY = "_features"

# name -> (title, one-line explanation, group)
FLAGS: dict[str, tuple[str, str, str]] = {
    "venue_mode": ("Venue Event Mode",
                   "Room door screens and wayfinding screens driven by room bookings, for conference centres, "
                   "hotels, universities and corporate buildings.", "Venues"),
    "ad_rules": ("Advertiser rules",
                 "Keep competing advertisers apart, give sponsors their promised share of airtime, sponsorship "
                 "takeovers and bookable slots.", "Scheduling"),
    "optimiser": ("Learn from results",
                  "Learn when each location is busiest and shift airtime toward content that earns more scans, "
                  "sales or dwell time, within the limits you set.", "Scheduling"),
    "audience": ("Audience sensors",
                 "Counts of people passing, dwell time and distance from camera or presence sensors, processed on "
                 "the player. No faces or images are stored or sent.", "Interaction"),
    "interactive": ("Interactive extras",
                    "Phone handoff, polls, tap-to-queue, call staff, live photo wall and voice or gesture control.",
                    "Interaction"),
    "venue_systems": ("Lighting, sound and building links",
                      "Send cues to DMX/Art-Net lighting and sound, and react to building systems such as lifts, "
                      "access control and HVAC.", "Interaction"),
    "reliability": ("Extra reliability",
                    "Burn-in protection, staggered start after a power cut, a safe screen when a player loses its "
                    "server for too long, automatic rollback of a version that keeps failing, hot-swap spare "
                    "screens, grouped outage alerts and a QR code for whoever is fixing a screen.", "Reliability"),
    "insights": ("Analytics and proof of play",
                 "Daily sealed proof-of-play records you can verify, unusual-change alerts, what-if on airtime and "
                 "return on investment.", "Analytics"),
    "staff": ("Requests and photo wall",
              "Staff send content requests from their phone; the public send photos to a moderated photo wall. "
              "Nothing reaches a screen until it's approved.", "Staff"),
    "languages": ("Several languages",
                  "Give layout text in more than one language and choose each screen's language.", "Scheduling"),
    "compliance": ("Content rules by place and time",
                   "Block age-restricted, alcohol, gambling or political content near schools or at set hours.",
                   "Governance"),
}


def all_flags(db: Session) -> dict[str, bool]:
    stored = get_setting(db, KEY) or {}
    return {name: bool(stored.get(name, False)) for name in FLAGS}


def is_on(db: Session, name: str) -> bool:
    return bool((get_setting(db, KEY) or {}).get(name, False))


def set_flag(db: Session, name: str, on: bool) -> None:
    if name not in FLAGS:
        raise HTTPException(404, "Unknown feature")
    stored = dict(get_setting(db, KEY) or {})
    stored[name] = bool(on)
    set_setting(db, KEY, stored)


def describe(db: Session) -> list[dict[str, Any]]:
    on = all_flags(db)
    return [{"name": n, "title": t, "description": d, "group": g, "enabled": on[n]} for n, (t, d, g) in FLAGS.items()]


def require_feature(name: str):
    """FastAPI dependency: 404 when the feature is off, so its routes don't exist to the outside."""
    from fastapi import Depends

    from .db import get_db

    def dep(db: Session = Depends(get_db)) -> None:
        if not is_on(db, name):
            raise HTTPException(404, "Not found")
    return dep
