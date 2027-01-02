"""A person as Dungeon Master: switching the DM, narrating, and the DM's toolbox."""

from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.game import combat, prose, repository
from app.game.common import AuthPlayer, GameError
from app.game.dm import execute_tool
from app.game.engine import GameState, TurnContext
from app.game.possession import possessor
from app.game.travel import TRAVEL
from app.llm.base import ToolCall
from app.models import ChatRow, PlayerRow, SessionRow, TurnRow, new_id
from app.rules.character import RuleError


class HumanDmMixin:
    """Methods of GameTurnManager. They rely on its helpers (_mutate, _require_host, ...)."""

    async def set_dm(
        self, player: AuthPlayer, dm_player_id: str | None, auto_monsters: bool
    ) -> dict:
        """Hand the game to a person, or back to the AI.

        The host decides who; the Dungeon Master may also change how monsters attack.
        """

        async def change(db, session, state: GameState) -> None:
            own_setting = session.dm_player_id == player.id == dm_player_id
            if not own_setting:
                self._require_host(player)
            dm = None
            if dm_player_id:
                dm = await db.get(PlayerRow, dm_player_id)
                if dm is None or dm.session_id != session.id or dm.removed_at:
                    raise GameError("No such player in this game", 404)
            session.dm_player_id = dm.id if dm else None
            if dm and state.rest and state.rest.kind == TRAVEL:
                state.rest = None  # where the party goes is this person's to decide now
            await repository.reseat_party(db, session, state)
            encounter = state.encounter
            encounter.manual = bool(dm) and not auto_monsters

        snapshot = await self._mutate(player.session_id, change, owner=player.id)
        if not (snapshot["characters"] and snapshot["encounter"]["order"]):
            return snapshot

        async def begin(db, session, state: GameState) -> tuple[TurnContext, Callable]:
            if not state.characters:
                raise GameError("Nobody has made a character yet", 409)
            scratch = TurnContext(state, next(iter(state.characters)), self._rng)

            def go_on() -> None:
                if not session.dm_player_id and scratch.state.encounter.awaiting:
                    combat.end_turn(scratch)  # nobody is left to answer that action
                combat.resume(scratch)
                scratch.end_if_won()

            return scratch, go_on

        return await self._settle(player, begin)

    async def dm_narrate(
        self, player: AuthPlayer, text: str, turn_id: str | None, end_turn: bool
    ) -> dict:
        """The Dungeon Master writes: in answer to an action, or on their own."""

        async with self._coordinator.slot(player.session_id, player.id):
            async with self._sessions() as db:
                session = await db.get_one(SessionRow, player.session_id)
                state = await repository.load_state(db, session)
                dm = await self._require_dm(db, session, player)
                if turn_id:
                    await self._unanswered(db, session, turn_id)
            log: list[str] = []
            outcomes: list[str] = []
            if end_turn and state.encounter.awaiting and state.characters:
                scratch = TurnContext(state, state.encounter.awaiting, self._rng)

                def go_on() -> None:
                    combat.end_turn(scratch)
                    scratch.end_if_won()

                await self._play(session.id, scratch, go_on)
                state, log, outcomes = scratch.state, scratch.log, scratch.outcomes
            told = "\n\n".join(filter(None, [text, prose.tell(log)]))

            async def answer(db: AsyncSession) -> None:
                row = await self._unanswered(db, session, turn_id)
                # Older rows have no tags; pad them so each line keeps its own.
                earlier = [*row.log_outcomes, *[""] * (len(row.log) - len(row.log_outcomes))]
                row.narrative, row.log = told, [*row.log, *log]
                row.log_outcomes = [*earlier, *outcomes]
                row.model_id = dm.display_name

            await self._commit(
                session, state, also=answer if turn_id else None,
                row=None if turn_id else self._entry(session.id, dm, log, told, outcomes))
            return await self._publish_snapshot(session.id)

    @staticmethod
    async def _unanswered(db: AsyncSession, session: SessionRow, turn_id: str) -> TurnRow:
        row = await db.get(TurnRow, turn_id)
        if row is None or row.session_id != session.id:
            raise GameError("No such action", 404)
        if row.narrative:
            raise GameError("That action has already been answered", 409)
        return row

    async def send_whisper(self, player: AuthPlayer, to_player_id: str, message: str) -> dict:
        """A private message between the human Dungeon Master and one player.

        The DM may whisper any player; a player may whisper only the DM. It never enters
        the shared snapshot, and only the two of them receive it.
        """
        self._chat_limit.check(player.id)
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            sender = await db.get_one(PlayerRow, player.id)
            self._require_present(sender)
            dm = session.dm_player_id
            if dm is None:
                raise GameError("Whispers need a human Dungeon Master", 409)
            if to_player_id == player.id or (player.id != dm and to_player_id != dm):
                raise GameError("You can only whisper between the Dungeon Master and a player", 403)
            recipient = await db.get(PlayerRow, to_player_id)
            if (recipient is None or recipient.session_id != session.id
                    or recipient.removed_at is not None):
                raise GameError("That player is not in this game", 404)
            chat = ChatRow(
                session_id=session.id, player_id=player.id, to_player_id=recipient.id,
                text=message,
            )
            db.add(chat)
            await db.flush()
            await db.refresh(chat)
            to_name = recipient.display_name
        self._chat_limit.record(player.id)
        view = repository.whisper_view(chat, player.display_name, to_name)
        self._hub.publish_to(
            player.session_id, {player.id, to_player_id}, {"type": "whisper", "message": view}
        )
        return view

    async def whispers(self, player: AuthPlayer) -> list[dict]:
        async with self._sessions() as db:
            return await repository.recent_whispers(db, player.session_id, player.id)

    async def dm_act(self, player: AuthPlayer, tool: str, args: dict) -> dict:
        """The Dungeon Master uses the same tools as the AI, without its limits."""

        async def begin(db, session, state: GameState) -> tuple[TurnContext, Callable]:
            await self._require_dm(db, session, player)
            if not state.characters:
                raise GameError("Nobody has made a character yet", 409)
            scratch = TurnContext(state, next(iter(state.characters)), self._rng)
            scratch.human_dm = True

            def act() -> None:
                told = dict(args)
                if tool == "spawn_enemy":  # a person decides who lies in wait
                    scratch.lying_in_wait = told.pop("ambush", False) is True
                if tool == "heal_enemy":  # a person's tool only: the AI is never offered it
                    _heal_enemy(scratch, args)
                elif tool == "cure":  # a temple or a healer in the story
                    _cure(scratch, args)
                else:
                    result = execute_tool(scratch, ToolCall("dm", tool, told))
                    if result.is_error:
                        raise GameError(result.content)
                combat.sync(scratch)  # a fight may have begun, grown or finished
                scratch.end_if_won()

            return scratch, act

        return await self._settle(player, begin)

    async def dm_monster(
        self, player: AuthPlayer, enemy_id: str, action: str, target_id: str
    ) -> dict:
        """Play the turn of the monster that is up."""

        async def begin(db, session, state: GameState) -> tuple[TurnContext, Callable]:
            await self._require_dm(db, session, player)
            enemy = next(
                (e for e in state.encounter.enemies if e.id == enemy_id and e.hp > 0), None
            )
            if enemy is None or not state.characters or state.encounter.active_id != enemy_id:
                raise GameError("It is not that creature's turn", 409)
            scratch = TurnContext(state, next(iter(state.characters)), self._rng)
            scratch.human_dm = True
            targets = [
                c.id for c in state.characters.values()
                if c.hp > 0 and possessor(state, c.id) is None
            ]
            targets += [c.id for c in state.companions]

            def act() -> None:
                if action == "hold" or action == "auto" and not targets:
                    scratch.record(f"{enemy.name} holds back")
                else:
                    chosen = target_id
                    if action == "auto":
                        chosen = scratch.whom(enemy_id, targets[scratch.die(len(targets)) - 1])
                    if chosen not in targets:
                        raise GameError("Choose someone who is still standing")
                    scratch.enemy_turn(enemy_id, chosen)
                combat.end_turn(scratch)
                scratch.end_if_won()

            return scratch, act

        return await self._settle(player, begin)

    @staticmethod
    async def _require_dm(
        db: AsyncSession, session: SessionRow, player: AuthPlayer
    ) -> PlayerRow:
        if session.dm_player_id != player.id:
            raise GameError("Only the Dungeon Master can do that", 403)
        return await db.get_one(PlayerRow, player.id)

    @staticmethod
    def _adopt(state: GameState, scratch: GameState) -> None:
        """Take over the results worked out on a scratch copy."""
        for name in GameState.model_fields:
            setattr(state, name, getattr(scratch, name))

    async def _keep(
        self, db: AsyncSession, session: SessionRow, state: GameState,
        scratch: TurnContext, dm: PlayerRow | None,
    ) -> None:
        """Save what happened on the scratch copy and tell it in the story."""
        self._adopt(state, scratch.state)
        if scratch.log:
            await self._add_dm_entry(
                db, session, dm, scratch.log, prose.tell(scratch.log), scratch.outcomes
            )

    @staticmethod
    async def _add_dm_entry(
        db: AsyncSession, session: SessionRow, dm: PlayerRow | None,
        log: list[str], narrative: str, outcomes: list[str] | None = None,
    ) -> None:
        last = await db.scalar(
            select(func.max(TurnRow.sequence)).where(TurnRow.session_id == session.id)
        )
        row = HumanDmMixin._entry(session.id, dm, log, narrative, outcomes)
        row.sequence = (last or 0) + 1
        db.add(row)

    @classmethod
    def _log_entry(cls, session_id: str, dm: PlayerRow | None, turn: TurnContext) -> TurnRow:
        """What happened on the scratch copy, told in the story."""
        return cls._entry(session_id, dm, turn.log, prose.tell(turn.log), turn.outcomes)

    @staticmethod
    def _entry(
        session_id: str, dm: PlayerRow | None, log: list[str], narrative: str,
        outcomes: list[str] | None = None,
    ) -> TurnRow:
        """An entry nobody's action led to. `_commit` gives it its place in the story."""
        return TurnRow(
            id=new_id(), session_id=session_id, character_id=None,
            client_action_id=f"dm-{new_id()}", action_text="", intent={"type": "dm"},
            log=list(log), log_outcomes=list(outcomes or [""] * len(log)),
            narrative=narrative, notices=[], provider_id="human",
            model_id=dm.display_name if dm else "the game",
        )


class _HealEnemyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enemy_id: str = Field(max_length=60)
    amount: int = Field(ge=1, le=1000)


def _cure(turn: TurnContext, args: dict) -> None:
    """End all the harm that lasts on one character."""
    character_id = args.get("character_id")
    if not isinstance(character_id, str) or set(args) != {"character_id"}:
        raise GameError("Choose a character to cure", 422)
    try:
        target = turn.character(character_id)
        if not turn.cure(target, "drain", "weaken", "stone", "wound", "disease", "curse"):
            raise RuleError(f"{target.name} suffers from nothing that lasts")
    except RuleError as exc:
        raise GameError(str(exc)) from exc


def _heal_enemy(turn: TurnContext, args: dict) -> None:
    try:
        parsed = _HealEnemyArgs.model_validate(args)
        turn.atomically(lambda: turn.heal_enemy(parsed.enemy_id, parsed.amount))
    except ValidationError as exc:
        raise GameError("Give a creature and an amount between 1 and 1000", 422) from exc
    except RuleError as exc:
        raise GameError(str(exc)) from exc
