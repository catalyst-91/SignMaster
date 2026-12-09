"""Site-local sharing: players at one site fetch files from each other instead of the server.

A player that can serve its cache (the Windows and Linux players) reports the LAN addresses and
port it listens on in its heartbeat. When a site has sharing turned on, each heartbeat reply tells
its players which other players at the site are sharing, and the site's peer key. A player then
asks those peers for each file chunk first, checks every file's SHA-256 as usual, and falls back to
the server for anything a peer can't provide. Peers answer only requests carrying the site's key.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Player, Site

MAX_PEERS = 6
# LAN ranges only (RFC 1918). Python's is_private also accepts documentation and other reserved
# ranges, and players only ever fetch from these (see platforms/electron/main.js).
LAN = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def site_key(site_id: int) -> str:
    """A key for the site's players, derived from the server's secret key: never stored, and the
    same on every server restart."""
    from .secretbox import _load_key, key_path
    return hmac.new(_load_key(key_path()), f"peer-sharing:{site_id}".encode(), hashlib.sha256).hexdigest()[:40]


def enabled(site: Site | None) -> bool:
    return bool(site and (site.options or {}).get("local_sharing"))


def clean_report(peer: Any) -> dict[str, Any] | None:
    """Keep only private LAN addresses and a sane port from what a player reports."""
    if not isinstance(peer, dict):
        return None
    try:
        port = int(peer.get("port"))
    except (TypeError, ValueError):
        return None
    if not 1024 <= port <= 65535:
        return None
    addrs = []
    for a in peer.get("addresses") or []:
        try:
            ip = ipaddress.ip_address(str(a))
        except ValueError:
            continue
        if ip.version == 4 and any(ip in n for n in LAN):
            addrs.append(str(ip))
    if not addrs:
        return None
    return {"port": port, "addresses": addrs[:4], "files": int(peer.get("files") or 0)}


def for_player(db: Session, player: Player) -> dict[str, Any]:
    """What a heartbeat reply says about sharing."""
    from .api.common import player_online
    site = db.get(Site, player.site_id) if player.site_id else None
    if not enabled(site):
        return {"enabled": False}
    peers = []
    for p in db.scalars(select(Player).where(Player.site_id == site.id, Player.id != player.id, Player.revoked_at.is_(None))):
        rep = (p.status or {}).get("peer")
        if not rep or not player_online(p):
            continue
        peers.append({"id": p.id, "name": p.name, "urls": [f"http://{a}:{rep['port']}" for a in rep["addresses"]],
                      "files": rep.get("files", 0)})
    peers.sort(key=lambda x: -x["files"])
    return {"enabled": True, "key": site_key(site.id), "peers": peers[:MAX_PEERS]}


def site_summary(db: Session, site: Site) -> dict[str, Any]:
    sharing, saved = 0, 0
    for p in db.scalars(select(Player).where(Player.site_id == site.id, Player.revoked_at.is_(None))):
        st = p.status or {}
        if st.get("peer"):
            sharing += 1
        saved += int(((st.get("download") or {}).get("peer_bytes")) or 0)
    return {"enabled": enabled(site), "sharing_players": sharing, "peer_bytes": saved}
