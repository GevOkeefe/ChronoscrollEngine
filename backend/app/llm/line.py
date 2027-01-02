"""Questions in the background wait in line, one at a time for each provider.

A model on one's own computer answers them one after another anyway. Asked all at once, the
last ones ran out of time, although nothing was wrong with them. Waiting here costs no time
of the question's own limit. Turns do not wait: players come first.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from weakref import WeakKeyDictionary

from app.llm.base import Provider

_lines: WeakKeyDictionary[Provider, asyncio.Lock] = WeakKeyDictionary()


@asynccontextmanager
async def my_turn(provider: Provider, seconds: float) -> AsyncIterator[None]:
    """Wait for the questions before this one, then allow it so many seconds.
    Raises TimeoutError once they are over."""
    async with _lines.setdefault(provider, asyncio.Lock()), asyncio.timeout(seconds):
        yield
