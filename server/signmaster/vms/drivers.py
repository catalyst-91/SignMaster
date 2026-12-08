"""Sign drivers: the one interface every VMS manufacturer or protocol plugs into.

Adopting a real sign means writing a class like :class:`VirtualDriver` (for example an NTCIP 1203
driver over SNMP, a vendor's serial protocol, or a vendor's cloud API) and registering it with
:func:`register_driver`. Nothing else in the server needs to know which sign it is talking to.
"""
from __future__ import annotations

import abc
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .model import PROFILES, SignProfile, VmsMessage, check_fit
from .multi import to_multi


@dataclass
class SignStatus:
    online: bool
    showing_multi: str | None = None
    brightness: int | None = None        # percent
    faults: list[str] = field(default_factory=list)
    checked_at: float = field(default_factory=time.time)


class VmsDriver(abc.ABC):
    """One physical (or virtual) sign.

    ``config`` holds whatever the driver needs, e.g. ``{"host": "10.0.0.20", "community": "..."}``.
    Drivers must not block for long: the server calls them from background jobs.
    """
    kind: str = ""
    label: str = ""

    def __init__(self, config: dict[str, Any] | None = None):
        self.config = dict(config or {})

    @abc.abstractmethod
    def profile(self) -> SignProfile:
        """The sign's real size and abilities (read from the sign where the protocol allows)."""

    @abc.abstractmethod
    def show(self, message: VmsMessage) -> None:
        """Activate ``message``. Raise ValueError if it does not fit."""

    @abc.abstractmethod
    def blank(self) -> None:
        """Clear the sign."""

    @abc.abstractmethod
    def status(self) -> SignStatus:
        """Online state, current message, brightness and faults."""

    def validate(self, message: VmsMessage) -> None:
        problems = check_fit(message, self.profile())
        if problems:
            raise ValueError("; ".join(p.message for p in problems))


class VirtualDriver(VmsDriver):
    """A sign that only exists in memory: for tests, demos and dashboard previews."""
    kind = "virtual"
    label = "Virtual sign (no hardware)"

    def __init__(self, config: dict[str, Any] | None = None):
        super().__init__(config)
        self._profile = PROFILES[self.config.get("profile", "trailer-3x8")]
        self._showing: str | None = None

    def profile(self) -> SignProfile:
        return self._profile

    def show(self, message: VmsMessage) -> None:
        self.validate(message)
        self._showing = to_multi(message)

    def blank(self) -> None:
        self._showing = None

    def status(self) -> SignStatus:
        return SignStatus(online=True, showing_multi=self._showing, brightness=100)


_REGISTRY: dict[str, Callable[..., VmsDriver]] = {}


def register_driver(cls: type[VmsDriver]) -> type[VmsDriver]:
    """Make a driver available by its ``kind``. Usable as a class decorator."""
    if not cls.kind:
        raise ValueError("A VMS driver needs a kind")
    _REGISTRY[cls.kind] = cls
    return cls


def available_drivers() -> list[dict[str, str]]:
    return [{"kind": k, "label": getattr(c, "label", k)} for k, c in sorted(_REGISTRY.items())]


def create_driver(kind: str, config: dict[str, Any] | None = None) -> VmsDriver:
    try:
        return _REGISTRY[kind](config)
    except KeyError:
        raise ValueError(f"No VMS driver called {kind!r}") from None


register_driver(VirtualDriver)
