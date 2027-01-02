"""Keeps the campaign journal: asks for it after a turn, stores it, lets the host prune it."""

import asyncio
import logging

from sqlalchemy import select

from app.game import journal, repository
from app.game.common import AuthPlayer, GameError
from app.llm.base import LLMError
from app.models import SessionRow, TurnRow

logger = logging.getLogger("chronoscroll")

EVERY_TURNS = 5  # how many turns must be waiting before the model is asked
CHUNK_TURNS = 10  # how many it reads at once
CHUNKS_PER_RUN = 3  # a long game that starts a journal catches up over a few turns


class JournalMixin:
    """Methods of GameTurnManager. They rely on its helpers (_sessions, _require_host, ...)."""

    def _keep_journal(self, session_id: str, sequence: int) -> None:
        """Bring the journal up to date in the background: no player waits for it."""
        running = self._journals.get(session_id)
        if running and not running.done():
            return
        # A model that keeps failing is asked less and less often.
        failures, last = self._journal_failures.get(session_id, (0, 0))
        if failures and sequence < last + min(failures, EVERY_TURNS):
            return
        task = asyncio.create_task(self._journal_job(session_id, sequence))
        self._journals[session_id] = task

        def forget(done: asyncio.Task) -> None:
            if self._journals.get(session_id) is done:
                del self._journals[session_id]

        task.add_done_callback(forget)

    async def stop_journals(self) -> None:
        """At shutdown, before the database goes away."""
        running = list(self._journals.values())
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)

    async def _journal_job(self, session_id: str, sequence: int) -> None:
        try:
            for _ in range(CHUNKS_PER_RUN):
                if not await self._write_journal(session_id):
                    break
            self._journal_failures.pop(session_id, None)
        except (LLMError, TimeoutError):
            # The journal stays as it was; these turns are read again later.
            failures, _ = self._journal_failures.get(session_id, (0, 0))
            self._journal_failures[session_id] = (failures + 1, sequence)
            logger.warning("The journal could not be updated (%d in a row)", failures + 1)
        except Exception:
            logger.exception("The journal job failed")

    async def _write_journal(self, session_id: str) -> bool:
        """Cover the next turns. False when there is nothing (more) to do."""
        async with self._sessions() as db:
            session = await db.get(SessionRow, session_id)
            if session is None or not session.journal_on or session.dm_player_id:
                return False
            rows = list(await db.scalars(
                select(TurnRow).where(
                    TurnRow.session_id == session_id,
                    TurnRow.sequence > session.journal_through,
                    ~repository.UNTOLD,
                ).order_by(TurnRow.sequence).limit(CHUNK_TURNS)
            ))
            names = await repository.character_names(db, session_id)
        if len(rows) < EVERY_TURNS or session.provider_id == "mock":
            return False
        before = journal.Journal.model_validate(session.journal)
        reply = await journal.ask(
            self._registry.get(session.provider_id), session.model_id, before,
            [
                journal.Told(
                    names.get(r.character_id or "", "Dungeon Master"), r.action_text, r.narrative
                )
                for r in rows if r.narrative
            ],
        )
        through = rows[-1].sequence
        async with self._sessions.begin() as db:
            fresh = await db.get_one(SessionRow, session_id, with_for_update=True)
            turn = await db.get_one(TurnRow, rows[-1].id, with_for_update=True)
            turn.input_tokens += reply.input_tokens  # spent, whatever comes of it
            turn.output_tokens += reply.output_tokens
            # The host may have pruned the journal or switched it off meanwhile, so the
            # updates go into it as it stands now. `version` is left alone: a turn in
            # progress must not be thrown away over this.
            written = None
            if fresh.journal_on and fresh.journal_through == session.journal_through:
                written = journal.merge(
                    journal.Journal.model_validate(fresh.journal), reply.data,
                    set(names.values()),
                )
                if written:
                    fresh.journal = written.model_dump()
                    fresh.journal_through = through
            stopped = not fresh.journal_on
        await self._publish_snapshot(session_id)
        if written is None and not stopped:
            raise LLMError("The journal reply was unusable")
        return written is not None

    async def remove_journal_entry(self, player: AuthPlayer, kind: str, name: str) -> dict:
        """Host only: take out something the journal got wrong. It does not come back."""
        self._require_host(player)
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            pruned = journal.remove(journal.Journal.model_validate(session.journal), kind, name)
            if pruned is None:
                raise GameError("The journal has no such entry", 404)
            session.journal = pruned.model_dump()
        return await self._publish_snapshot(player.session_id)

    async def set_journal(self, player: AuthPlayer, on: bool) -> dict:
        """Host only. Switched off, it is neither updated nor sent to the DM, but kept."""
        self._require_host(player)
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            session.journal_on = on
        return await self._publish_snapshot(player.session_id)
