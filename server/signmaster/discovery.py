"""LAN discovery responder.

Players broadcast ``SIGNMASTER_DISCOVER`` on UDP port 8089; the server replies with a JSON
document containing its HTTP port and version. Browsers cannot use UDP, so the HTML5
player relies on manual entry / serving origin; native wrappers (Windows/Linux/Android,
BrightSign) can use this. mDNS/DNS-SD advertisement is a documented future option.
"""
from __future__ import annotations

import json
import logging
import socket
import threading

from . import PROTOCOL_VERSION, __version__
from .config import get_settings

log = logging.getLogger("signmaster.discovery")
REQUEST = b"SIGNMASTER_DISCOVER"


class DiscoveryResponder:
    def __init__(self) -> None:
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> None:
        s = get_settings()
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", s.discovery_port))
            sock.settimeout(1.0)
        except OSError as exc:
            log.warning("discovery disabled (port %s unavailable): %s", s.discovery_port, exc)
            return
        self._sock = sock
        self._thread = threading.Thread(target=self._run, name="signmaster-discovery", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        s = get_settings()
        reply = json.dumps({"product": "SIGNMASTER", "version": __version__, "protocol": PROTOCOL_VERSION,
                            "port": s.port, "scheme": "https" if s.tls_cert else "http"}).encode()
        assert self._sock
        while not self._stop.is_set():
            try:
                data, addr = self._sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            if data.strip() == REQUEST:
                try:
                    self._sock.sendto(reply, addr)
                except OSError:
                    pass

    def stop(self) -> None:
        self._stop.set()
        if self._sock:
            self._sock.close()


def discover(timeout: float = 2.0, port: int = 8089) -> list[dict]:
    """Client helper (used by the simulator and Python-based tools)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(timeout)
    found = []
    try:
        sock.sendto(REQUEST, ("255.255.255.255", port))
        while True:
            data, addr = sock.recvfrom(1024)
            info = json.loads(data)
            info["host"] = addr[0]
            found.append(info)
    except (socket.timeout, OSError):
        pass
    finally:
        sock.close()
    return found
