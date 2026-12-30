"""The reply as the players see it while the model is still writing.

A draft is only shown: the turn is judged, trimmed and saved from the finished reply. Every
draft carries the whole text so far, so a lost or late one does no harm, and it is cleaned
like the final text, so nothing appears that the finished turn would not show.
"""

import re
import time
from collections.abc import Callable

from app.game.story import tidy

INTERVAL_SECONDS = 0.25
FIRST_CHARS = 20  # a speaker label is told from a first word only after a few letters
MAX_DRAFT = 6000
# A tag or an internal id that has only just begun; the next words decide what it is.
_UNFINISHED = re.compile(r"(?:<[^<>\n]{0,40}|\s\((?:i(?:d(?: [\w-]*)?)?)?)$")


class Draft:
    def __init__(self, send: Callable[[str], None], clock: Callable[[], float] = time.monotonic):
        self._send = send
        self._clock = clock
        self._finished: list[str] = []  # the text of earlier steps, before their tool calls
        self._shown = ""
        self._sent_at = float("-inf")

    def writing(self, text: str) -> None:
        """The model's text in this step so far."""
        if len(text) + sum(map(len, self._finished)) < FIRST_CHARS:
            return
        if self._clock() - self._sent_at >= INTERVAL_SECONDS:
            self._show([*self._finished, _UNFINISHED.sub("", text)])

    def step_done(self, text: str) -> None:
        if text:
            self._finished.append(text)
            self._show(self._finished)

    def restart(self) -> None:
        """The reply is thrown away and written again."""
        self._finished = []
        self._show([])

    def _show(self, parts: list[str]) -> None:
        text = tidy("\n\n".join(part for part in parts if part))[:MAX_DRAFT]
        if text != self._shown:
            self._shown = text
            self._sent_at = self._clock()
            self._send(text)
