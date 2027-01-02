"""Keeps track of where the party is: asks after a turn, stores it, lets people correct it."""

import asyncio
import logging

from sqlalchemy import func, select

from app.game import atlas, clock, place, repository
from app.game.common import AuthPlayer, GameError
from app.game.engine import GameState, TurnContext
from app.game.journal import Told, name_key, one_line
from app.game.light import bearer
from app.llm.base import LLMError
from app.models import SessionRow, TurnRow

logger = logging.getLogger("chronoscroll")

MOST_TURNS = 3  # how many of the latest turns the model reads
ASKED_AFTER = ("free", "check")  # the actions that can move a party


class PlaceMixin:
    """Methods of GameTurnManager. They rely on its helpers (_sessions, _require_host, ...)."""

    def _keep_place(self, session: SessionRow) -> None:
        """Ask in the background where the party is now: no player waits for it."""
        if not place.asked_for(session):
            return
        # An answer still on its way would be out of date, and the next one reads its turns too.
        if running := self._places.get(session.id):
            running.cancel()
        task = asyncio.create_task(self._place_job(session.id))
        self._places[session.id] = task

        def forget(done: asyncio.Task) -> None:
            if self._places.get(session.id) is done:
                del self._places[session.id]

        task.add_done_callback(forget)

    async def stop_places(self) -> None:
        """At shutdown, before the database goes away."""
        running = list(self._places.values())
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)

    async def _place_job(self, session_id: str) -> None:
        try:
            await self._find_place(session_id)
        except (LLMError, TimeoutError):
            # The place stays as it was; these turns are read again after the next one.
            logger.warning("The party's place could not be updated")
        except Exception:
            logger.exception("The place job failed")

    async def _find_place(self, session_id: str) -> None:
        async with self._sessions() as db:
            session = await db.get(SessionRow, session_id)
            if session is None or not place.asked_for(session):
                return
            before = place.Place.model_validate(session.place)
            rows = list(await db.scalars(
                select(TurnRow).where(
                    TurnRow.session_id == session_id, TurnRow.sequence > before.through,
                    TurnRow.narrative != "",
                ).order_by(TurnRow.sequence.desc()).limit(MOST_TURNS)
            ))[::-1]
            names = await repository.character_names(db, session_id)
            last = session.visited[0]["name"] if session.visited else ""
        if not rows:
            return
        reply = await place.ask(
            self._registry.get(session.provider_id), session.model_id, before,
            [Told(names.get(r.character_id or "", "Dungeon Master"), r.action_text, r.narrative)
             for r in rows], last,
        )
        now = place.settle(before, reply.data, rows[-1].sequence)
        async with self._sessions.begin() as db:
            fresh = await db.get_one(SessionRow, session_id, with_for_update=True)
            turn = await db.get_one(TurnRow, rows[-1].id, with_for_update=True)
            turn.input_tokens += reply.input_tokens  # spent, whatever comes of it
            turn.output_tokens += reply.output_tokens
            # Somebody may have corrected it meanwhile, switched it off or taken over as the
            # Dungeon Master. `version` is left alone: a turn in progress goes on.
            stored = place.Place.model_validate(fresh.place)
            before_part, later = clock.part_of(fresh.clock), False
            stale = stored.through > before.through or not place.asked_for(fresh)
            if now and not stale:
                hours, known = place.hours_told(reply.data), len(fresh.roads)
                fresh.place = now.model_dump()
                fresh.visited, fresh.roads = atlas.arrive(fresh.visited, fresh.roads, now, hours)
                if hours and len(fresh.roads) > known:  # the way there took its time
                    fresh.clock += hours * 60
                part = reply.data.get("time")
                fresh.clock = clock.follow(fresh.clock, part if isinstance(part, str) else "")
                later = clock.view(fresh.clock)["part"] != before_part
        if now is None:
            raise LLMError("The answer about the place was unusable")
        if not stale and (later or now.view() != before.view()):
            await self._publish_snapshot(session_id)

    async def set_place(
        self, player: AuthPlayer, kind: str, name: str, light: str = "", time: str = "",
    ) -> dict:
        """A correction. The host picks the kind; only a human Dungeon Master gives names,
        because nobody else decides what there is in the world."""
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            if session.dm_player_id:
                if session.dm_player_id != player.id:
                    raise GameError("The Dungeon Master decides where the party is", 403)
            else:
                self._require_host(player)
                if name:
                    raise GameError("Only a human Dungeon Master can name the place", 403)
                if not place.asked_for(session):
                    raise GameError("This game does not keep track of the place", 409)
                before = place.place_of(session)
                name = before.name if before.kind == kind else ""
            last = await db.scalar(
                select(func.max(TurnRow.sequence)).where(TurnRow.session_id == session.id))
            was = place.Place.model_validate(session.place)
            light = light or (was.light if was.kind == kind else "")
            # Counts as the answer for every turn so far, so one on its way is not stored.
            now = place.Place(
                kind=kind, name=one_line(name, place.MAX_NAME), light=light,
                through=last or 0)
            session.place = now.model_dump()
            session.visited, session.roads = atlas.arrive(session.visited, session.roads, now)
            session.clock = clock.follow(session.clock, time)
        return await self._publish_snapshot(player.session_id)

    async def set_road(self, player: AuthPlayer, one: str, other: str, hours: int) -> dict:
        """A correction, from the same people who may take a place off the list."""
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            if session.dm_player_id:
                if session.dm_player_id != player.id:
                    raise GameError("The Dungeon Master decides how far it is", 403)
            else:
                self._require_host(player)
            if (session.rest or {}).get("place"):
                raise GameError("The party is about to travel. Call that off first", 409)
            ends = [place.find(session.visited, name) for name in (one, other)]
            if None in ends or not atlas.has_road(session.roads, one, other):
                raise GameError("There is no such way on the map", 404)
            session.roads = atlas.set_road(session.roads, ends[0].name, ends[1].name, hours)
        return await self._publish_snapshot(player.session_id)

    async def set_light(self, player: AuthPlayer, lit: bool) -> dict:
        """Anyone may put out the party's light in the dark, or light it again; in a fight on
        their own turn. It costs no action."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            encounter = state.encounter
            if character.status != "ok":
                raise GameError(f"{character.name} is in no state to do that", 409)
            if encounter.order and encounter.active_id != character.id:
                raise GameError("Wait for your turn", 409)
            if encounter.light != "dark":
                raise GameError("It is not dark here", 409)
            if bearer(state) is None:
                raise GameError("Nobody has a light with them", 409)
            if encounter.doused != lit:
                raise GameError("The light burns already" if lit else "The light is out", 409)
            turn = TurnContext(state, character.id, self._rng)
            turn.turn_light(lit)
            await self._keep(db, session, state, turn, None)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def forget_place(self, player: AuthPlayer, name: str) -> dict:
        """Take a place off the list. It returns if the party does."""
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            if session.dm_player_id:
                if session.dm_player_id != player.id:
                    raise GameError("The Dungeon Master keeps the list of places", 403)
            else:
                self._require_host(player)
            kept = place.forget(session.visited, name)
            if kept is None:
                raise GameError("There is no such place on the list", 404)
            if name_key((session.rest or {}).get("place", "")) == name_key(name):
                raise GameError("The party is about to travel there. Call that off first", 409)
            session.visited, session.roads = kept, atlas.without(session.roads, name)
        return await self._publish_snapshot(player.session_id)

    @staticmethod
    def _destination(session: SessionRow, name: str) -> place.Place:
        """The known place of this name. Nobody can travel to one that was made up."""
        if session.dm_player_id:
            raise GameError("The Dungeon Master decides where the party goes", 403)
        if not place.asked_for(session):
            raise GameError("This game does not keep track of the place", 409)
        there = place.find(session.visited, name)
        if there is None:
            raise GameError("The party knows no such place", 404)
        return there
