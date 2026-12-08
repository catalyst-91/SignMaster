"""Variable message signs (VMS): groundwork for adopting roadside and portable message boards.

Nothing here talks to real hardware yet. It gives later work a fixed shape to build on:

- ``model``: sign profiles and messages that do not depend on any one manufacturer.
- ``multi``: NTCIP 1203 MULTI markup, the text format most VMS controllers accept.
- ``drivers``: the interface a sign driver implements, a registry, and a virtual sign for tests and
  previews.

The API routes in ``signmaster.api.vms`` are only mounted when ``SIGNMASTER_VMS_ENABLED=true``.
See docs/VMS.md for the adoption plan.
"""
from .drivers import VirtualDriver, VmsDriver, available_drivers, create_driver, register_driver
from .model import PROFILES, SignProfile, VmsMessage, VmsPage, check_fit
from .multi import MultiError, from_multi, to_multi

__all__ = [
    "PROFILES", "SignProfile", "VmsMessage", "VmsPage", "check_fit",
    "MultiError", "from_multi", "to_multi",
    "VmsDriver", "VirtualDriver", "available_drivers", "create_driver", "register_driver",
]
