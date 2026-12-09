"""What's new: the changelog sections someone hasn't seen yet, read from the copy of
docs/CHANGELOG.md shipped inside the package (kept identical by a test)."""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from .updates import is_newer, parse_version

CHANGELOG = Path(__file__).with_name("CHANGELOG.md")
HEAD = re.compile(r"^## (\d+\.\d+\.\d+)(?:\s*\(([^)]*)\))?\s*$")


@lru_cache(maxsize=1)
def sections() -> list[dict[str, Any]]:
    """Released versions, newest first: {"version", "date", "body"} (body is the markdown under the heading)."""
    try:
        text = CHANGELOG.read_text(encoding="utf-8")
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            m = HEAD.match(line)
            cur = {"version": m.group(1), "date": m.group(2) or "", "lines": []} if m else None  # skips "Unreleased"
            if cur:
                out.append(cur)
        elif cur is not None:
            cur["lines"].append(line)
    for s in out:
        s["body"] = "\n".join(s.pop("lines")).strip()
    out.sort(key=lambda s: parse_version(s["version"]), reverse=True)
    return out


def unseen(seen: str | None, current: str, limit: int = 5) -> list[dict[str, Any]]:
    """Sections newer than what this person last saw, up to the running version.
    Someone with nothing recorded (accounts from before this feature) sees the running version's notes."""
    m = re.match(r"\d+\.\d+\.\d+", current or "")
    current = m.group(0) if m else current
    rows = [s for s in sections() if not is_newer(s["version"], current)]
    if seen is None:
        rows = [s for s in rows if s["version"] == current][:1]
    else:
        rows = [s for s in rows if is_newer(s["version"], seen)]
    return rows[:limit]


def release_notes(version: str | None) -> str:
    """Notes for a version we're running or that's available, from the shipped changelog if it's there."""
    for s in sections():
        if s["version"] == (version or ""):
            return s["body"]
    return ""
