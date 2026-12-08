"""NTCIP 1203 MULTI (Mark-Up Language for Transportation Information), the subset Signmaster uses.

Tags used:
  [np]          new page               [nl]          new line
  [jl2]/[jl3]/[jl4]  left / centre / right line justification
  [pt{on}o{off}]     page on / off time in tenths of a second
  [fl] … [/fl]       flashing text
Literal brackets are written ``[[`` and ``]]``.
"""
from __future__ import annotations

import re

from .model import VmsMessage, VmsPage

_JUSTIFY_TAG = {"left": "jl2", "centre": "jl3", "right": "jl4"}
_TAG_JUSTIFY = {v: k for k, v in _JUSTIFY_TAG.items()}


class MultiError(ValueError):
    pass


def _escape(text: str) -> str:
    return text.replace("[", "[[").replace("]", "]]")


def _tenths(seconds: float) -> int:
    return max(0, min(255, round(seconds * 10)))


def to_multi(msg: VmsMessage) -> str:
    pages = []
    for page in msg.pages:
        head = f"[pt{_tenths(page.on_seconds)}o{_tenths(page.off_seconds)}][{_JUSTIFY_TAG[page.justify]}]"
        body = "[nl]".join(_escape(line) for line in page.lines)
        if page.flash:
            body = f"[fl]{body}[/fl]"
        pages.append(head + body)
    return "[np]".join(pages)


_TOKEN = re.compile(r"\[\[|\]\]|\[([^\[\]]*)\]|[^\[\]]+|[\[\]]")


def from_multi(text: str) -> VmsMessage:
    """Parse MULTI written by :func:`to_multi` (and simple MULTI from other systems).

    Tags outside the subset above raise :class:`MultiError`, so nothing is silently dropped.
    """
    pages: list[VmsPage] = []
    page = VmsPage(lines=[""])
    for m in _TOKEN.finditer(text):
        tok = m.group(0)
        if tok == "[[":
            page.lines[-1] += "["
        elif tok == "]]":
            page.lines[-1] += "]"
        elif m.group(1) is not None:
            tag = m.group(1).lower()
            if tag == "np":
                pages.append(page)
                page = VmsPage(lines=[""], justify=page.justify, on_seconds=page.on_seconds,
                               off_seconds=page.off_seconds)
            elif tag == "nl":
                page.lines.append("")
            elif tag in _TAG_JUSTIFY:
                page.justify = _TAG_JUSTIFY[tag]  # type: ignore[assignment]
            elif tag in ("fl", "/fl"):
                page.flash = True
            elif (pt := re.fullmatch(r"pt(\d*)o(\d*)", tag)):
                if pt.group(1):
                    page.on_seconds = int(pt.group(1)) / 10
                if pt.group(2):
                    page.off_seconds = int(pt.group(2)) / 10
            else:
                raise MultiError(f"Unsupported MULTI tag [{m.group(1)}]")
        elif tok in ("[", "]"):
            raise MultiError("Unmatched bracket: write [[ or ]] for a literal bracket")
        else:
            page.lines[-1] += tok
    pages.append(page)
    return VmsMessage(pages=pages)
