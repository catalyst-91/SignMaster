"""Outbound webhooks (Zapier, Make, n8n, Power Automate, custom) and optional MQTT publishing.

Payloads are signed with HMAC-SHA256 in the ``X-Signmaster-Signature`` header."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select

from .config import get_settings
from .db import session_scope
from .events import hub
from .models import Webhook

log = logging.getLogger("signmaster.webhooks")

EVENTS = [
    "player.online", "player.offline", "player.paired", "player.revoked", "deployment.published",
    "deployment.active", "deployment.failed", "media.uploaded", "schedule.changed", "emergency.activated",
    "emergency.cleared", "alert.raised", "backup.completed", "trigger.received",
    "venue.booking.created", "venue.booking.updated", "venue.booking.deleted", "venue.booking.imported",
]


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def deliver(hook_id: int, event: str, data: dict[str, Any]) -> None:
    with session_scope() as db:
        hook = db.get(Webhook, hook_id)
        if not hook or not hook.enabled:
            return
        body = json.dumps({"event": event, "data": data, "at": datetime.now(timezone.utc).isoformat()},
                          default=str).encode()
        try:
            r = httpx.post(hook.url, content=body, timeout=10, headers={
                "Content-Type": "application/json", "X-Signmaster-Event": event,
                "X-Signmaster-Signature": sign(hook.secret, body)})
            hook.last_status = r.status_code
            hook.last_error = None if r.is_success else r.text[:300]
        except Exception as exc:
            hook.last_status = None
            hook.last_error = str(exc)[:300]
        hook.last_delivery_at = datetime.now(timezone.utc)


def _on_event(event: str, data: dict[str, Any]) -> None:
    try:
        with session_scope() as db:
            ids = [h.id for h in db.scalars(select(Webhook).where(Webhook.enabled.is_(True)))
                   if not h.events or event in h.events or "*" in h.events]
    except Exception:  # pragma: no cover - db not ready
        return
    for hid in ids:
        threading.Thread(target=deliver, args=(hid, event, data), daemon=True).start()


class MqttBridge:
    """Publishes events to ``<base_topic>/events/<event>`` when SIGNMASTER_MQTT_URL is set
    (requires the optional ``paho-mqtt`` package)."""

    def __init__(self, url: str):
        import paho.mqtt.client as mqtt  # optional dependency

        p = urlparse(url)
        self.topic = (p.path.strip("/") or "signmaster")
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        if p.username:
            self.client.username_pw_set(p.username, p.password)
        self.client.connect_async(p.hostname, p.port or 1883)
        self.client.loop_start()

    def __call__(self, event: str, data: dict[str, Any]) -> None:
        self.client.publish(f"{self.topic}/events/{event}", json.dumps(data, default=str), qos=1)


def install() -> None:
    if _on_event not in hub.listeners:
        hub.listeners.append(_on_event)
    url = get_settings().mqtt_url
    if url:
        try:
            hub.listeners.append(MqttBridge(url))
            log.info("MQTT bridge enabled")
        except Exception as exc:
            log.warning("MQTT bridge unavailable: %s", exc)
