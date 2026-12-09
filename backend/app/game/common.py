"""Shared types for the game layer: errors, the authenticated player, rate limits."""

import hashlib
import math
import time
from collections.abc import Callable
from dataclasses import dataclass

MAX_PER_WINDOW = 5  # suggestions per player in ten minutes
WINDOW_SECONDS = 600


class GameError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class AuthPlayer:
    id: str
    session_id: str
    display_name: str
    is_host: bool


def hash_token(token: str) -> str:
    # surrogatepass: a malformed token must simply fail to match, not raise.
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


class ProposalLimiter:
    """Stops a player spamming the table with suggestions (single process, in memory)."""

    def __init__(
        self, cooldown: float, clock: Callable[[], float] = time.monotonic,
        max_per_window: int = MAX_PER_WINDOW, window: float = WINDOW_SECONDS,
        complaint: str = "You are suggesting things too often",
    ):
        self.window = window
        self.complaint = complaint
        self.max_per_window = max_per_window
        self.cooldown = cooldown
        self._clock = clock
        self._made: dict[str, list[float]] = {}

    def check(self, player_id: str) -> None:
        now = self._clock()
        recent = [t for t in self._made.get(player_id, []) if now - t < self.window]
        if recent:
            self._made[player_id] = recent
        else:  # forget keys with nothing left, so the table cannot grow without bound
            self._made.pop(player_id, None)
        if not self.cooldown:  # limits switched off
            return
        wait = 0.0
        if recent:
            wait = recent[-1] + self.cooldown - now
        if len(recent) >= self.max_per_window:
            wait = max(wait, recent[0] + self.window - now)
        if wait > 0:
            raise GameError(f"{self.complaint}. Try again in {math.ceil(wait)} s.", 429)

    def record(self, player_id: str) -> None:
        self._made.setdefault(player_id, []).append(self._clock())
