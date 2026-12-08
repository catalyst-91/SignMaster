"""WebSocket hub for players and dashboards, plus an internal event bus."""
from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from typing import Any, Callable

from fastapi import WebSocket

log = logging.getLogger("signmaster.events")


class Hub:
    def __init__(self) -> None:
        self.players: dict[str, set[WebSocket]] = defaultdict(set)
        self.dashboards: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.listeners: list[Callable[[str, dict[str, Any]], None]] = []

    # -- connection management -------------------------------------------
    def add_player(self, player_id: str, ws: WebSocket) -> None:
        self.players[player_id].add(ws)

    def remove_player(self, player_id: str, ws: WebSocket) -> None:
        self.players[player_id].discard(ws)
        if not self.players[player_id]:
            self.players.pop(player_id, None)

    def is_connected(self, player_id: str) -> bool:
        return bool(self.players.get(player_id))

    # -- sending ------------------------------------------------------------
    async def _send(self, sockets: set[WebSocket], message: dict[str, Any]) -> None:
        data = json.dumps(message, default=str)
        for ws in list(sockets):
            try:
                await ws.send_text(data)
            except Exception:  # pragma: no cover - dead socket
                sockets.discard(ws)

    def _dispatch(self, coro) -> None:
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(coro)
        except RuntimeError:
            if self.loop and self.loop.is_running():
                asyncio.run_coroutine_threadsafe(coro, self.loop)
            else:
                coro.close()

    def notify_player(self, player_id: str, message: dict[str, Any]) -> None:
        if player_id in self.players:
            self._dispatch(self._send(self.players[player_id], message))

    def notify_dashboards(self, message: dict[str, Any]) -> None:
        if self.dashboards:
            self._dispatch(self._send(self.dashboards, message))

    def emit(self, event: str, data: dict[str, Any]) -> None:
        """Internal event: forwarded to dashboards, webhooks and MQTT listeners."""
        self.notify_dashboards({"type": "event", "event": event, "data": data})
        for fn in list(self.listeners):
            try:
                fn(event, data)
            except Exception:  # pragma: no cover
                log.exception("event listener failed")


hub = Hub()
