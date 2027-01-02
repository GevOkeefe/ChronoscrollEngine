"""The optional turn timer: moves a fight past a player whose time is up.

It lives in memory, like the rest of the realtime machinery. Every published snapshot
says what the clock should be doing; `_set_clock` compares that with what it is doing.
When time is up, the turn is skipped the way the host's Skip does it.
"""

import asyncio
import logging
import time
from collections.abc import Coroutine
from dataclasses import dataclass

from app.game import repository
from app.game.combat import TAKES_TURNS
from app.game.common import AuthPlayer
from app.models import SessionRow

logger = logging.getLogger("chronoscroll")

SECOND = 1.0  # tests make time pass faster


@dataclass(frozen=True)
class Watched:
    """One turn as the clock sees it. Any difference is a reason to give the full time."""

    seconds: int
    character_id: str
    round: int
    told: int  # the last story entry: acting without ending the turn renews the time
    deciding: bool  # so does suggesting a way out of the fight
    idle: bool  # a whole round went by in which nobody acted


@dataclass(eq=False)
class Clock:
    watched: Watched
    paused: bool
    deadline: float = 0.0
    task: asyncio.Task | None = None

    def view(self) -> dict:
        left = 0 if self.paused else max(0.0, self.deadline - time.monotonic()) / SECOND
        return {"seconds": self.watched.seconds, "left": round(left, 1), "paused": self.paused}


def watched_turn(snapshot: dict) -> Watched | None:
    """The turn that is running out in this snapshot, or None when no time limit applies."""
    encounter, seconds = snapshot["encounter"], snapshot["session"]["turn_seconds"]
    order, current = encounter["order"], encounter["current"]
    if not seconds or not 0 <= current < len(order):
        return None
    party = {c["id"]: c["status"] for c in snapshot["characters"]}
    holder = order[current]["id"]
    # Monsters are not hurried, nor a described action that waits for a human DM, nor
    # somebody who keeps no one else waiting.
    alive = [status for status in party.values() if status != "dead"]
    if holder not in party or encounter["awaiting"] or len(alive) < 2:
        return None
    skipped = 0
    for turn in reversed(snapshot["turns"]):
        if turn["intent"].get("by") != "timer":
            break
        skipped += 1
    return Watched(
        seconds=seconds, character_id=holder, round=encounter["round"],
        told=snapshot["turns"][-1]["sequence"] if snapshot["turns"] else 0,
        deciding=snapshot["rest"] is not None,
        idle=skipped >= sum(status in TAKES_TURNS for status in party.values()),
    )


class TurnClockMixin:
    """Methods of GameTurnManager. They rely on its helpers (_sessions, _hub, _skip, ...)."""

    async def set_turn_timer(self, player: AuthPlayer, seconds: int) -> dict:
        """Host only: how long a player's turn in a fight may take; 0 is no limit."""
        self._require_host(player)
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            session.turn_seconds = seconds
        self._stalled.pop(player.session_id, None)
        return await self._publish_snapshot(player.session_id)

    def turn_clock(self, session_id: str) -> dict | None:
        """What a client that has just connected is shown."""
        clock = self._clocks.get(session_id)
        return clock.view() if clock else None

    def presence_changed(self, session_id: str) -> None:
        """With nobody connected the clock stops; the first to return starts it afresh."""
        if not self._hub.occupied(session_id):
            self._stop_clock(session_id)
            self._stalled.pop(session_id, None)
        elif session_id not in self._clocks:
            self._in_background(self._refresh_clock(session_id))

    async def stop_clocks(self) -> None:
        """At shutdown, before the database goes away."""
        self._clocks.clear()
        for asker in list(self._askers.values()):
            asker.close()
        running = list(self._clock_tasks)
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)

    def _in_background(self, work: Coroutine) -> asyncio.Task:
        task = asyncio.create_task(work)
        self._clock_tasks.add(task)  # the event loop itself keeps only a weak reference
        task.add_done_callback(self._clock_tasks.discard)
        return task

    async def _refresh_clock(self, session_id: str) -> None:
        async with self._publishing.setdefault(session_id, asyncio.Lock()):
            self._set_clock(session_id, await self.snapshot(session_id))

    def _set_clock(self, session_id: str, snapshot: dict) -> None:
        """Start, keep, pause or stop the clock to match the state of the game."""
        turn = watched_turn(snapshot)
        # While the DM is answering nobody can act, and an empty table is not hurried.
        if (turn is None or self._hub.active_turn(session_id) or self.open_question(session_id)
                or not self._hub.occupied(session_id)):
            self._stop_clock(session_id)
            return
        paused = turn.idle or self._stalled.get(session_id) == turn
        running = self._clocks.get(session_id)
        if running and (running.watched, running.paused) == (turn, paused):
            return
        if running and running.task:
            running.task.cancel()
        clock = Clock(turn, paused)
        self._clocks[session_id] = clock
        if not paused:
            clock.deadline = time.monotonic() + turn.seconds * SECOND
            clock.task = self._in_background(self._run_out(session_id, clock))
        self._hub.publish(session_id, {"type": "turn_clock", "clock": clock.view()})

    def _stop_clock(self, session_id: str) -> None:
        clock = self._clocks.pop(session_id, None)
        if clock is None:
            return
        if clock.task:
            clock.task.cancel()
        self._hub.publish(session_id, {"type": "turn_clock", "clock": None})

    async def _run_out(self, session_id: str, clock: Clock) -> None:
        await asyncio.sleep(clock.deadline - time.monotonic())
        try:
            async with self._coordinator.slot(session_id):
                # An action that was already waiting in the queue has gone first.
                if self._clocks.get(session_id) is not clock:
                    return
                if watched_turn(await self.snapshot(session_id)) != clock.watched:
                    return
                if self._clocks.get(session_id) is not clock:
                    return
                async with self._sessions() as db:
                    session = await db.get_one(SessionRow, session_id)
                    state = await repository.load_state(db, session)
                # From here on this is a turn like any other, and no longer the clock's.
                clock.task = None  # this task: stopping the clock must not cancel it
                self._stop_clock(session_id)
                # If the DM cannot tell it, wait for a person instead of trying for ever.
                self._stalled[session_id] = clock.watched
                await self._skip(session, state, {"type": "skip", "by": "timer"})
        except Exception as exc:  # there is no request to report it to
            logger.warning("The turn timer could not move the fight on: %s", type(exc).__name__)
