"""How long the Dungeon Master's replies are, a host setting kept on the session.

Normal is the default behaviour (the system prompt asks for at most three short
paragraphs and the provider's own cap applies), so it changes nothing. Short and
Long scale the cap and add one line to the request, never to the system prompt, so
a cached system prompt stays valid.
"""

from typing import Final

from app.llm.base import DEFAULT_REPLY_TOKENS

LENGTHS: Final = ("short", "normal", "long")
MIN_CAP, MAX_CAP = 200, 16000

# setting -> (cap multiplier, line added to the request)
_RULES: Final = {
    "short": (0.5, "Reply length for this game: one or two short paragraphs."),
    "long": (1.6, "Reply length for this game: up to five short paragraphs."),
}


def prompt_line(length: str) -> str:
    """The wording for Short and Long; empty for Normal."""
    return _RULES.get(length, ("", ""))[1]


def reply_cap(length: str, base: int = DEFAULT_REPLY_TOKENS) -> int | None:
    """The output cap for this setting, or None to leave the provider's own cap alone."""
    if length not in _RULES:
        return None
    return max(MIN_CAP, min(MAX_CAP, round(base * _RULES[length][0])))
