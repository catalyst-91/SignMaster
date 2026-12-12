"""Optional features, switched on and off by an admin under Settings > Advanced.

Every optional feature is off until an admin turns it on. When a feature is off its menus, routes
and player content are hidden, but its data is kept, so turning it back on restores everything.
Flags are stored in the settings table under ``_features`` as ``{name: bool}``.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from .store import get_setting, set_setting

KEY = "_features"

# name -> (title, one-line explanation, group)
FLAGS: dict[str, tuple[str, str, str]] = {
    "venue_mode": ("Venue Event Mode",
                   "Room door screens and wayfinding screens driven by room bookings, for conference centres, "
                   "hotels, universities and corporate buildings.", "Venues"),
    "ad_rules": ("Advertiser rules",
                 "Keep competing advertisers apart, give sponsors their promised share of airtime, book airtime "
                 "ahead without overbooking, and create schedules from a plain sentence.", "Scheduling"),
    "optimiser": ("Learn from results",
                  "Suggest airtime for each item from plays and recorded results (sales, scans, sign-ups), within "
                  "a floor and cap you set. Suggestions only: nothing changes until you apply them.", "Scheduling"),
    "audience": ("Audience sensors",
                 "Counts of people passing and dwell time sent by a sensor or the player. Counts only: no faces "
                 "or images are stored or sent, and counts are deleted after 90 days.", "Interaction"),
    "interactive": ("Interactive extras",
                    "Live polls people vote in from their phones, and phone handoff: a QR code on screen that "
                    "opens what the screen is showing on the phone, with a link to find out more.", "Interaction"),
    "queues": ("Queues and call staff",
               "People take a number on their phone and watch for it on screen; staff call the next one. A "
               "call-staff button or voice command at a screen alerts staff.", "Interaction"),
    "controls": ("Voice and gesture control",
                 "Swipe on a touch screen, or say \"next\", \"back\" or \"help\", to move through content or "
                 "call staff. Voice uses the device's speech recognition where it has one.", "Interaction"),
    "beacons": ("Beacon-triggered content",
                "Show chosen content on a screen for a few minutes when a Bluetooth beacon (a tagged trolley, a "
                "member's card, a staff badge) is seen nearby.", "Interaction"),
    "twin": ("Digital twin",
             "A floor plan of each site with every screen in place, showing what it is playing and whether it "
             "is online, for remote support and planning.", "Reliability"),
    "alert_routing": ("Alert routing",
                      "Send each kind of alert to the right people: by alert type, site, severity and time of day, "
                      "with a fallback to each channel's own choices.", "Reliability"),
    "history": ("Configuration history",
                "Keep every saved version of playlists, schedules, layouts, player settings and server settings, "
                "compare any two, and restore an earlier one.", "Governance"),
    "ambient": ("Ambient mode and themes",
                "Calm, dimmed content for quiet hours or when a condition is true, and a brand theme (colours) "
                "that layouts use, changed in one place.", "Scheduling"),
    "venue_systems": ("Lighting, sound and building links",
                      "Send lighting cues over Art-Net (simulated unless a lighting controller is set up), and let "
                      "building events such as a lift out of service turn a condition on or off.", "Interaction"),
    "reliability": ("Extra reliability",
                    "Burn-in protection, staggered start after a power cut, a safe screen when a player loses its "
                    "server for too long, automatic rollback of a version that keeps failing, hot-swap spare "
                    "screens, grouped outage alerts and a one-time link for whoever is fixing a screen.", "Reliability"),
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


def describe(db: Session, hidden: set[str] | None = None) -> list[dict[str, Any]]:
    """enabled is what this person gets (on for everyone and not turned off for them); on_for_everyone
    is the server-wide switch under Settings > Advanced."""
    on = all_flags(db)
    hidden = hidden or set()
    return [{"name": n, "title": t, "description": d, "group": g, "enabled": on[n] and n not in hidden,
             "on_for_everyone": on[n], "hidden_for_you": n in hidden} for n, (t, d, g) in FLAGS.items()]


def require_feature(name: str):
    """FastAPI dependency: 404 when the feature is off, so its routes don't exist to the outside."""
    from fastapi import Depends

    from .db import get_db

    def dep(request: Request, db: Session = Depends(get_db)) -> None:
        if not is_on(db, name):
            raise HTTPException(404, "Not found")
        from .deps import optional_actor
        actor = optional_actor(request, db)  # public routes (a phone taking a queue number) have none
        if actor is not None and name in actor.hidden_features:
            raise HTTPException(404, "Not found")
    return dep
