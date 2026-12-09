"""Writing help in the Studio, using Claude through the Anthropic API.

Off until an admin saves an Anthropic API key in Settings. The key is stored encrypted (see
``secretbox``) and is never sent back to the dashboard. Only the text a person asks about, their
request and a few facts about the layout (its name, the size of the box, other words on the sign)
are sent to Anthropic.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from . import secretbox

log = logging.getLogger("signmaster.ai")

SETTING_KEY = "ai"
MODEL = "claude-opus-5-5"
MASK = "********"
MODES = ("write", "shorter", "friendlier", "bolder", "fix", "translate")
MAX_TEXT = 2000
MAX_BRIEF = 600

SYSTEM = """You write the words for digital signs: menu boards, shop windows, reception screens, school \
and office notice screens. People read a sign from across a room in a few seconds, often while walking.

Good sign copy is short, concrete and easy to read at a glance. It uses plain words, active verbs and \
sentence case. It names the thing and the reason to care (a price, a time, a place, a benefit). It does \
not use hashtags, emoji, exclamation marks in every line, or marketing filler such as "elevate", \
"unlock", "seamless" or "experience". Keep any facts the person gave you (prices, times, names, dates) \
exactly as written, and never invent new facts such as prices, discounts or opening hours.

Write in the same language as the text you are given unless you are asked to translate. Return \
exactly three options that differ from each other in wording or angle, not just punctuation. Each \
option is the complete text for the box, with line breaks only where a line break should appear on \
the sign."""

INSTRUCTIONS = {
    "write": "Write new text for this box from the request below.",
    "shorter": "Make the current text shorter so it reads faster, keeping its meaning and every fact.",
    "friendlier": "Rewrite the current text so it sounds warmer and more welcoming, keeping every fact.",
    "bolder": "Rewrite the current text so it is more direct and catches the eye, keeping every fact.",
    "fix": "Correct spelling, grammar and punctuation in the current text. Change as little as possible; "
           "if it is already correct, return it unchanged as one option and two lightly polished versions.",
    "translate": "Translate the current text into {language}, keeping it as short and natural as a sign "
                 "written by a native speaker would be.",
}

SCHEMA = {
    "type": "object",
    "properties": {"options": {"type": "array", "items": {"type": "string"}}},
    "required": ["options"],
    "additionalProperties": False,
}


class AIError(Exception):
    """A problem to show to the person, with the HTTP status the API should use."""

    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


# ---- settings ---------------------------------------------------------------------------------

def load_config(db) -> dict[str, Any]:
    from .store import get_setting
    raw = get_setting(db, SETTING_KEY) or {}
    try:
        key = secretbox.decrypt(raw.get("api_key") or "")
    except secretbox.SecretKeyError:
        key = ""
    return {"enabled": bool(raw.get("enabled")) and bool(key), "api_key": key}


def public_config(cfg: dict[str, Any]) -> dict[str, Any]:
    key = cfg.get("api_key") or ""
    return {"enabled": cfg["enabled"], "has_key": bool(key), "key_hint": ("…" + key[-4:]) if len(key) > 8 else "",
            "api_key": MASK if key else "", "model": MODEL}


def save_config(db, values: dict[str, Any]) -> dict[str, Any]:
    from .store import set_setting
    cur = load_config(db)
    key = values.get("api_key")
    if values.get("clear_key"):
        cur["api_key"] = ""
    elif isinstance(key, str) and key.strip() and key.strip() != MASK:
        key = key.strip()
        if not re.fullmatch(r"[A-Za-z0-9_\-]{20,300}", key):
            raise AIError("That doesn't look like an Anthropic API key. Keys start with sk-ant-.", 422)
        cur["api_key"] = key
    enabled = bool(values.get("enabled", cur["enabled"]))
    if enabled and not cur["api_key"]:
        raise AIError("Add an Anthropic API key to turn on writing help.", 422)
    set_setting(db, SETTING_KEY, {"enabled": enabled and bool(cur["api_key"]),
                                  "api_key": secretbox.encrypt(cur["api_key"]) if cur["api_key"] else ""})
    return public_config(load_config(db))


# ---- the API call -----------------------------------------------------------------------------

def _make_client(api_key: str):
    """Build the SDK client. Tests replace this with a fake."""
    import anthropic
    return anthropic.Anthropic(api_key=api_key, timeout=60.0, max_retries=1)


def _fit_hint(box: dict[str, Any] | None) -> str:
    """Roughly how many characters fit in the box at its font size."""
    try:
        w, h, size = float(box["w"]), float(box["h"]), float(box.get("font_size") or 48)
    except (TypeError, KeyError, ValueError):
        return ""
    if w <= 0 or h <= 0 or size <= 0:
        return ""
    per_line = max(4, int(w / (size * 0.55)))
    lines = max(1, int(h / (size * 1.25)))
    return (f"The box fits about {lines} line{'s' if lines != 1 else ''} of about {per_line} characters "
            f"at the current font size, so aim for at most {per_line * lines} characters.")


def build_prompt(mode: str, text: str, brief: str, *, language: str = "", box: dict[str, Any] | None = None,
                 layout_name: str = "", other_text: list[str] | None = None, kind: str = "text") -> str:
    parts = [INSTRUCTIONS[mode].format(language=language or "English")]
    if kind == "ticker":
        parts.append("This is a scrolling ticker line, so keep each option to one line with no line breaks.")
    else:
        fit = _fit_hint(box)
        if fit:
            parts.append(fit)
    if layout_name:
        parts.append(f"<layout_name>{layout_name[:120]}</layout_name>")
    others = [t.strip()[:200] for t in (other_text or []) if t and t.strip()][:12]
    if others:
        parts.append("Other words already on this sign, for tone and context (don't repeat them):\n<other_text>\n"
                     + "\n".join(others) + "\n</other_text>")
    if text.strip():
        parts.append(f"<current_text>\n{text}\n</current_text>")
    if brief.strip():
        parts.append(f"<request>\n{brief}\n</request>")
    return "\n\n".join(parts)


def _options(resp: Any) -> list[str]:
    if getattr(resp, "stop_reason", None) == "refusal":
        raise AIError("Claude declined to write this one. Try wording the request differently.", 422)
    text = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        raise AIError("Claude's reply couldn't be read. Try again.")
    out: list[str] = []
    for o in data.get("options") or []:
        o = str(o).strip()
        if o and o not in out:
            out.append(o[:MAX_TEXT])
    if not out:
        raise AIError("Claude didn't suggest anything. Try adding more detail to the request.")
    return out[:3]


def _call(client, **kw):
    import anthropic
    try:
        return client.beta.messages.create(**kw)
    except anthropic.AuthenticationError:
        raise AIError("Anthropic refused the API key. An admin can check it in Settings.", 502)
    except anthropic.PermissionDeniedError:
        raise AIError("This Anthropic API key isn't allowed to use the model. Check the key's workspace in the Claude Console.", 502)
    except anthropic.RateLimitError:
        raise AIError("Claude is busy right now. Try again in a minute.", 503)
    except anthropic.APIStatusError as exc:
        log.warning("Anthropic API error %s", exc.status_code)
        raise AIError("Claude couldn't answer just now. Try again in a minute.", 502)
    except anthropic.APIConnectionError:
        raise AIError("The server couldn't reach Anthropic. Check the server's internet connection.", 502)


def suggest(db, mode: str, text: str = "", brief: str = "", **ctx: Any) -> list[str]:
    cfg = load_config(db)
    if not cfg["enabled"]:
        raise AIError("Writing help is off. An admin can turn it on in Settings.", 409)
    if mode not in MODES:
        raise AIError(f"mode must be one of {', '.join(MODES)}", 422)
    text, brief = (text or "")[:MAX_TEXT], (brief or "")[:MAX_BRIEF]
    if mode == "write" and not brief.strip():
        raise AIError("Say what the sign is for, for example \"Lunch special: soup and roll $9.50\".", 422)
    if mode != "write" and not text.strip():
        raise AIError("There's no text in this box yet. Use Write to start from a request.", 422)
    if mode == "translate" and not str(ctx.get("language") or "").strip():
        raise AIError("Choose a language to translate into.", 422)
    prompt = build_prompt(mode, text, brief, **ctx)
    resp = _call(
        _make_client(cfg["api_key"]),
        model=MODEL,
        max_tokens=4000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
    )
    return _options(resp)


def check_key(api_key: str) -> None:
    """Confirm the key works without spending tokens."""
    import anthropic
    try:
        _make_client(api_key).models.retrieve(MODEL)
    except anthropic.AuthenticationError:
        raise AIError("Anthropic refused this API key.", 422)
    except anthropic.NotFoundError:
        raise AIError("This key can't use the writing model. Check the key's workspace in the Claude Console.", 422)
    except anthropic.APIConnectionError:
        raise AIError("The server couldn't reach Anthropic. Check the server's internet connection.", 502)
    except anthropic.APIStatusError:
        raise AIError("Anthropic couldn't check the key just now. Try again in a minute.", 502)
