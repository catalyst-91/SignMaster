"""Hardware drivers: one small interface for sensors, lighting/sound cues, beacons and building
systems, with a simulated driver for each so everything can be tried and tested without hardware.

Real hardware plugs in by subclassing and registering a driver; nothing else changes. What ships:

  kind         simulated driver        real driver included
  people       SimPeopleCounter        (none: camera/sensor vendors push counts to /audience)
  dmx          SimDmx                  ArtNetDmx (sends Art-Net over UDP; tested against the packet format)
  building     SimBuilding             (none: building systems post events to the webhook endpoint)
  beacon       SimBeacon               (none)

Privacy: people counting is counts only. No images, faces or identifiers reach the server.
"""
from __future__ import annotations

import math
import random
import socket
import struct
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable


class Driver:
    kind = "base"
    simulated = False

    def __init__(self, **config: Any) -> None:
        self.config = config

    def info(self) -> dict[str, Any]:
        return {"kind": self.kind, "driver": type(self).__name__, "simulated": self.simulated}


# ------------------------------------------------------------------ people counting

class SimPeopleCounter(Driver):
    """A believable day: quiet overnight, morning and lunch peaks, an evening shoulder."""
    kind = "people"
    simulated = True

    def count(self, when: datetime, seed: int = 0) -> dict[str, Any]:
        h = when.hour + when.minute / 60
        base = 2 + 30 * math.exp(-((h - 8.5) ** 2) / 2) + 45 * math.exp(-((h - 12.5) ** 2) / 1.5) + 20 * math.exp(-((h - 17.5) ** 2) / 2)
        rng = random.Random(f"{seed}-{when:%Y%m%d%H%M}")
        people = max(0, round(base * (0.85 + rng.random() * 0.3)))
        return {"people": people, "dwell_s": round(4 + rng.random() * 6, 1), "near": round(people * 0.3), "simulated": True}


# ------------------------------------------------------------------ DMX / Art-Net

def artnet_packet(universe: int, channels: list[int], sequence: int = 0) -> bytes:
    """ArtDmx packet (Art-Net 4): header, opcode 0x5000, protocol 14, sequence, physical, universe
    (15-bit, little-endian SubUni+Net), length (even, 2-512, big-endian), then channel data."""
    data = bytes(max(0, min(255, int(v))) for v in channels[:512])
    if len(data) % 2:
        data += b"\x00"
    if len(data) < 2:
        data = data.ljust(2, b"\x00")
    return (b"Art-Net\x00" + struct.pack("<H", 0x5000) + struct.pack(">H", 14) + bytes([sequence & 0xFF, 0])
            + struct.pack("<H", universe & 0x7FFF) + struct.pack(">H", len(data)) + data)


@dataclass
class Cue:
    """A lighting/sound cue tied to content: when the item starts, set these channels."""
    name: str
    universe: int = 0
    channels: dict[int, int] = field(default_factory=dict)  # 1-based channel -> 0..255
    fade_ms: int = 0

    def frame(self, size: int = 512) -> list[int]:
        out = [0] * size
        for ch, v in self.channels.items():
            if 1 <= int(ch) <= size:
                out[int(ch) - 1] = max(0, min(255, int(v)))
        return out


class SimDmx(Driver):
    kind = "dmx"
    simulated = True

    def __init__(self, **config: Any) -> None:
        super().__init__(**config)
        self.sent: list[tuple[int, list[int]]] = []

    def send(self, cue: Cue) -> dict[str, Any]:
        f = cue.frame()
        self.sent.append((cue.universe, f))
        return {"ok": True, "cue": cue.name, "simulated": True, "channels_set": len(cue.channels)}


class ArtNetDmx(Driver):
    kind = "dmx"

    def __init__(self, host: str = "255.255.255.255", port: int = 6454, sender: Callable[[bytes, tuple[str, int]], None] | None = None, **config: Any) -> None:
        super().__init__(host=host, port=port, **config)
        self.seq = 0
        self._sender = sender

    def send(self, cue: Cue) -> dict[str, Any]:
        self.seq = (self.seq % 255) + 1
        pkt = artnet_packet(cue.universe, cue.frame(), self.seq)
        target = (self.config["host"], int(self.config["port"]))
        if self._sender:
            self._sender(pkt, target)
        else:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.sendto(pkt, target)
        return {"ok": True, "cue": cue.name, "bytes": len(pkt), "to": f"{target[0]}:{target[1]}"}


# ------------------------------------------------------------------ building systems and beacons

class SimBuilding(Driver):
    """Emits building events (lift out of service, fire panel test, door held) on request."""
    kind = "building"
    simulated = True
    EVENTS = ("lift_out_of_service", "lift_restored", "fire_panel_test", "door_held_open", "hvac_fault")

    def event(self, name: str, where: str = "") -> dict[str, Any]:
        if name not in self.EVENTS:
            raise ValueError(f"unknown building event {name}")
        return {"event": name, "where": where, "simulated": True}


class SimBeacon(Driver):
    kind = "beacon"
    simulated = True

    def nearby(self, player_id: str, seed: int = 0) -> list[dict[str, Any]]:
        rng = random.Random(f"{player_id}-{seed}")
        return [{"id": f"sim-{i}", "rssi": -40 - rng.randint(0, 50)} for i in range(rng.randint(0, 4))]


REGISTRY: dict[str, type[Driver]] = {
    "SimPeopleCounter": SimPeopleCounter, "SimDmx": SimDmx, "ArtNetDmx": ArtNetDmx,
    "SimBuilding": SimBuilding, "SimBeacon": SimBeacon,
}


def make(name: str, **config: Any) -> Driver:
    if name not in REGISTRY:
        raise ValueError(f"unknown driver {name}")
    return REGISTRY[name](**config)


def catalogue() -> list[dict[str, Any]]:
    return [{"name": n, "kind": c.kind, "simulated": c.simulated} for n, c in REGISTRY.items()]
