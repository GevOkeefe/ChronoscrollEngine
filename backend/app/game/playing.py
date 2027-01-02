"""Running the engine for a turn in which a player may be asked something, see `asking.py`."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

from app.game import repository
from app.game.asking import NO, Asker, AskerMixin
from app.game.common import AuthPlayer, GameError
from app.game.state import GameState
from app.models import PlayerRow, SessionRow

T = TypeVar("T")
# Given the database, the session and its state: the turn, and what to play on it.
Begin = Callable[[AsyncSession, SessionRow, GameState], Awaitable[tuple[AskerMixin, Callable]]]


class PlayingMixin:
    """Methods of GameTurnManager. They rely on its helpers (_hub, _stop_clock, ...)."""

    async def _play(self, session_id: str, turn: AskerMixin, act: Callable[[], T]) -> T:
        """Run engine code that may have to wait for a player. Caller holds the slot, and
        no database transaction."""
        if turn.asker is None:
            turn.asker = Asker(
                lambda view: self._show_question(session_id, view),
                lambda player_id: self._hub.connected(session_id, player_id),
            )
        asker = self._askers[session_id] = turn.asker
        waited = asker.waited
        try:
            return await asyncio.get_running_loop().run_in_executor(self._workers, act)
        except BaseException:
            asker.close()  # cancelled: the thread must not go on waiting
            if asker.waited > waited:
                self._in_background(self._refresh_clock(session_id))
            raise
        finally:
            self._askers.pop(session_id, None)

    async def _settle(self, player: AuthPlayer, begin: Begin) -> dict:
        """Something the engine settles without the Dungeon Master, but in which creatures may
        act and so a player may be asked: load, play, save at once. What `begin` checks can
        refuse it; what happens is told as an entry of its own. What `begin` returns to play
        gives True if it has ended the player's turn."""
        async with self._coordinator.slot(player.session_id, player.id):
            async with self._sessions() as db:
                session = await db.get_one(SessionRow, player.session_id)
                state = await repository.load_state(db, session)
                turn, act = await begin(db, session, state)
                dm = None
                if session.dm_player_id == player.id:
                    dm = await db.get(PlayerRow, player.id)
            if await self._play(session.id, turn, act) is True and dm is None:
                # That was the end of a turn that had stayed open.
                await self._tell_turn(session, turn)
                return await self.snapshot(session.id)
            await self._commit(
                session, turn.state, self._log_entry(session.id, dm, turn) if turn.log else None)
            return await self._publish_snapshot(session.id)

    def _show_question(self, session_id: str, view: dict | None) -> None:
        if view:
            self._stop_clock(session_id)  # nobody is hurried by somebody else's decision
        self._hub.publish(session_id, {"type": "question", "question": view})

    def open_question(self, session_id: str) -> dict | None:
        """What a client that has just connected is shown."""
        asker = self._askers.get(session_id)
        return asker.view() if asker else None

    async def answer(self, player: AuthPlayer, question_id: str, answer: str) -> dict:
        """Answer a question. It does not wait in the queue: the turn there waits for it.

        The host may refuse for somebody who keeps the others waiting.
        """
        asker = self._askers.get(player.session_id)
        question = asker.question if asker else None
        if question is None or question.id != question_id:
            raise GameError("That has been decided already", 409)
        if player.id != question.player_id and not (player.is_host and answer == NO):
            raise GameError("That is not yours to decide", 403)
        if answer != NO and answer not in dict(question.options):
            raise GameError("That is not one of the answers", 422)
        asker.settle(question_id, answer)
        return {"answered": answer}

    def _stop_asking(self, session_id: str, player_id: str) -> None:
        """A player has been removed: nobody waits for them."""
        asker = self._askers.get(session_id)
        if asker and asker.question and asker.question.player_id == player_id:
            asker.settle(asker.question.id, NO)
