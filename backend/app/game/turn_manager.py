"""GameTurnManager: the single point of truth for every change to game state.

Each change runs in its session's queue. A turn follows:

    load state -> resolve the declared action on a scratch copy -> ask the DM
    (which may change the copy through tools) -> commit everything at once

The database is not locked while the model thinks. The commit re-reads the session
row FOR UPDATE and refuses to write if its version moved.
"""

import asyncio
import re
import secrets
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.game import abilities, combat, companions, prose, repository
from app.game.characters import CharactersMixin
from app.game.common import (  # noqa: F401 (re-exported for callers)
    AuthPlayer, GameError, ProposalLimiter, hash_token,
)
from app.game.dm import (
    HISTORY_TURNS, DMContext, DMOutcome, HistoryEntry, send_prompt_to_dm,
)
from app.game.draft import Draft
from app.game.engine import (
    Encounter, GameState, Intent, TurnContext,
)
from app.game.human_dm import HumanDmMixin
from app.game.journal_keeper import JournalMixin
from app.game.loot import SEARCH_EVERY, search, take
from app.game.party_events import PartyEventsMixin
from app.game.place import Place, place_of, remember
from app.game.place_keeper import ASKED_AFTER, PlaceMixin
from app.game.session_actor import Hub, SessionCoordinator
from app.game.turn_clock import Clock, TurnClockMixin, Watched
from app.llm.base import LLMError, ProviderRegistry
from app.models import CharacterRow, ChatRow, PlayerRow, SessionRow, TurnRow, new_id
from app.rules.character import Character
from app.rules.dice import RandomSource
from app.rules.spells import SPELLS

MAX_PLAYERS = 6
JOIN_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
JOIN_CODE_LENGTH = 8
TABLE_SUGGESTIONS = 12  # and per game
CHAT_PER_WINDOW = 15  # messages per player
CHAT_WINDOW_SECONDS = 20
DICE_PER_WINDOW = 30  # free rolls per player
DICE_WINDOW_SECONDS = 10
NUDGE_COOLDOWN_SECONDS = 30  # one nudge per player this often
LOOKUPS_PER_WINDOW = 10  # model lists per player; each one asks every provider
LOOKUP_WINDOW_SECONDS = 30


def _new_join_code() -> str:
    return "".join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(JOIN_CODE_LENGTH))


Change = Callable[[AsyncSession, SessionRow, GameState], Awaitable[None]]


class GameTurnManager(
    CharactersMixin, PartyEventsMixin, HumanDmMixin, JournalMixin, PlaceMixin, TurnClockMixin
):
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        registry: ProviderRegistry,
        hub: Hub,
        default_provider: str = "",
        default_model: str = "",
        rng: RandomSource | None = None,
        proposal_cooldown: float = 30,
    ):
        self._suggestions = ProposalLimiter(proposal_cooldown)
        # A second cap per table, so extra seats do not buy extra suggestions.
        self._table_suggestions = ProposalLimiter(
            min(proposal_cooldown, 0.001), max_per_window=TABLE_SUGGESTIONS
        )
        self._chat_limit = ProposalLimiter(
            0.001, max_per_window=CHAT_PER_WINDOW, window=CHAT_WINDOW_SECONDS,
            complaint="You are sending messages too quickly",
        )
        self._dice_limit = ProposalLimiter(
            0.001, max_per_window=DICE_PER_WINDOW, window=DICE_WINDOW_SECONDS,
            complaint="You are rolling too quickly",
        )
        self._lookup_limit = ProposalLimiter(
            0.001, max_per_window=LOOKUPS_PER_WINDOW, window=LOOKUP_WINDOW_SECONDS,
            complaint="You are asking for the model list too often",
        )
        self._nudge_limit = ProposalLimiter(
            NUDGE_COOLDOWN_SECONDS, max_per_window=20, window=600,
            complaint="You nudged a moment ago",
        )
        self._publishing: dict[str, asyncio.Lock] = {}
        # The model call of the turn in progress, so the host can stop it.
        self._model_calls: dict[str, asyncio.Task] = {}
        # Journal updates running in the background, and (failures in a row, last turn).
        self._journals: dict[str, asyncio.Task] = {}
        self._journal_failures: dict[str, tuple[int, int]] = {}
        self._places: dict[str, asyncio.Task] = {}  # questions about the place, likewise
        # Turn timers, their tasks, and a turn the timer failed to move past.
        self._clocks: dict[str, Clock] = {}
        self._clock_tasks: set[asyncio.Task] = set()
        self._stalled: dict[str, Watched] = {}
        self._sessions = sessions
        self._registry = registry
        self._hub = hub
        self._coordinator = SessionCoordinator()
        self._defaults = (default_provider, default_model)
        self._rng = rng

    # --- reading ----------------------------------------------------------

    async def authenticate(self, token: str) -> AuthPlayer | None:
        async with self._sessions() as db:
            row = await db.scalar(
                select(PlayerRow).where(PlayerRow.token_hash == hash_token(token))
            )
        if row is None or row.removed_at is not None:
            return None
        return AuthPlayer(row.id, row.session_id, row.display_name, row.is_host)

    async def player_removed(self, player_id: str) -> bool:
        async with self._sessions() as db:
            row = await db.get(PlayerRow, player_id)
        return row is None or row.removed_at is not None

    async def snapshot(self, session_id: str, viewer_id: str | None = None) -> dict:
        async with self._sessions() as db:
            # One consistent view across the several queries a snapshot needs.
            await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            # Checked in the same view, so a removed player never sees what came after.
            if viewer_id:
                viewer = await db.get(PlayerRow, viewer_id)
                if viewer is None or viewer.removed_at is not None:
                    raise GameError("Missing or invalid player token", 401)
            return await repository.build_snapshot(db, session_id)

    async def earlier_turns(self, player: AuthPlayer, before: int, limit: int) -> dict:
        """Older story for a reader who scrolled past the turns a snapshot carries."""
        async with self._sessions() as db:
            rows = await repository.turns_before(db, player.session_id, before, limit)
        return {"turns": [repository.turn_view(r) for r in rows],
                "more": bool(rows) and rows[0].sequence > 1}

    async def export_story(self, player: AuthPlayer) -> dict:
        """The whole story as a Markdown file, for any seat to keep."""
        async with self._sessions() as db:
            session = await db.get_one(SessionRow, player.session_id)
            markdown = await repository.story_markdown(db, session)
        slug = re.sub(r"[^a-z0-9]+", "-", session.title.lower()).strip("-")[:60] or "story"
        return {"filename": f"{slug}.md", "markdown": markdown}

    # --- lobby ------------------------------------------------------------

    async def resume_seat(self, account_id: str, session_id: str) -> dict:
        """Give an account's seat a fresh token; the device that had it is signed out."""
        token = secrets.token_urlsafe(32)
        async with self._sessions.begin() as db:
            row = await db.scalar(
                select(PlayerRow).where(
                    PlayerRow.account_id == account_id,
                    PlayerRow.session_id == session_id,
                    PlayerRow.removed_at.is_(None),
                ).with_for_update()
            )
            if row is None:
                raise GameError("You have no seat in that game", 404)
            row.token_hash = hash_token(token)
            player_id = row.id
        self._hub.sign_out(session_id, player_id)
        return {"token": token, "player_id": player_id,
                "state": await self.snapshot(session_id)}

    async def claim_seat(self, player: AuthPlayer, account_id: str) -> dict:
        """Keep a seat under an account, so it can be resumed from anywhere."""
        async with self._sessions.begin() as db:
            row = await db.get_one(PlayerRow, player.id, with_for_update=True)
            self._require_present(row)
            if row.account_id not in (None, account_id):
                raise GameError("That seat belongs to another account", 409)
            other = await db.scalar(select(PlayerRow.id).where(
                PlayerRow.account_id == account_id,
                PlayerRow.session_id == row.session_id,
                PlayerRow.removed_at.is_(None), PlayerRow.id != row.id,
            ))
            if other:
                raise GameError("Your account already has a seat in this game", 409)
            row.account_id = account_id
        return await self._publish_snapshot(player.session_id)

    async def create_session(
        self, title: str, player_name: str, account_id: str | None = None
    ) -> dict:
        provider_id, model_id = await self._registry.default_selection(*self._defaults)
        token = secrets.token_urlsafe(32)
        join_code = _new_join_code()
        async with self._sessions.begin() as db:
            session = SessionRow(
                id=new_id(), title=title, join_code=join_code, provider_id=provider_id,
                model_id=model_id, encounter=Encounter().model_dump(), version=1,
            )
            db.add(session)
            await db.flush()
            player = PlayerRow(
                id=new_id(), session_id=session.id, display_name=player_name,
                token_hash=hash_token(token), is_host=True, account_id=account_id,
            )
            db.add(player)
        return {"token": token, "player_id": player.id,
                "state": await self.snapshot(session.id)}

    async def join_session(
        self, join_code: str, player_name: str, account_id: str | None = None
    ) -> dict:
        async with self._sessions() as db:
            session_id = await db.scalar(
                select(SessionRow.id).where(SessionRow.join_code == join_code.strip().upper())
            )
        if session_id is None:
            raise GameError("No game with that join code", 404)
        if account_id:  # someone who already has a seat takes it again
            async with self._sessions() as db:
                seated = await db.scalar(select(PlayerRow.id).where(
                    PlayerRow.account_id == account_id,
                    PlayerRow.session_id == session_id,
                    PlayerRow.removed_at.is_(None),
                ))
            if seated:
                return await self.resume_seat(account_id, session_id)
        token = secrets.token_urlsafe(32)
        player_id = new_id()

        # Joining does not wait for the DM: it changes no game state.
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, session_id, with_for_update=True)
            # The code may have been replaced since it was looked up.
            if session.join_code != join_code.strip().upper():
                raise GameError("No game with that join code", 404)
            count = await db.scalar(
                select(func.count()).select_from(PlayerRow)
                .where(PlayerRow.session_id == session.id, PlayerRow.removed_at.is_(None))
            )
            if count >= MAX_PLAYERS:
                raise GameError("This game is full", 409)
            db.add(PlayerRow(
                id=player_id, session_id=session.id, display_name=player_name,
                token_hash=hash_token(token), is_host=False, account_id=account_id,
            ))

        snapshot = await self._publish_snapshot(session_id)
        return {"token": token, "player_id": player_id, "state": snapshot}

    # --- the host's table ---------------------------------------------------

    async def remove_player(self, player: AuthPlayer, target_id: str) -> dict:
        """Remove a player: revoke their access and replace the join code.

        Their character leaves the party; past turns remain in the story.
        """
        self._require_host(player)
        if target_id == player.id:
            raise GameError("The host cannot be removed", 422)

        # This does not wait in the session queue, so nobody can delay their removal.
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            target = await db.get(PlayerRow, target_id)
            if target is None or target.session_id != session.id or target.removed_at:
                raise GameError("No such player in this game", 404)
            target.removed_at = datetime.now(UTC)
            session.join_code = _new_join_code()
            session.rest = None  # any decision in progress included the removed player
            if session.dm_player_id == target_id:  # the AI takes over again
                session.dm_player_id = None
                session.encounter = {**session.encounter, "manual": False, "awaiting": None}
            # Disconnect before the new code can be read by anyone.
            self._hub.remove_player(player.session_id, target_id)
        return await self._publish_snapshot(player.session_id)

    # --- the table: chat, join code, belongings ---------------------------

    async def send_chat(self, player: AuthPlayer, message: str) -> dict:
        """A message between players. It never waits for, or reaches, the DM."""
        self._chat_limit.check(player.id)
        async with self._sessions.begin() as db:
            row = await db.get_one(PlayerRow, player.id, with_for_update=True)
            self._require_present(row)
            chat = ChatRow(
                session_id=player.session_id, player_id=player.id, text=message
            )
            db.add(chat)
            await db.flush()
            await db.refresh(chat)
        self._chat_limit.record(player.id)
        view = repository.chat_view(chat, player.display_name)
        self._hub.publish(player.session_id, {"type": "chat", "message": view})
        return view

    async def new_join_code(self, player: AuthPlayer) -> dict:
        """Replace the join code, so the old one admits nobody."""
        self._require_host(player)
        # Not queued: the host must be able to shut a leaked code at once.
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            session.join_code = _new_join_code()
        return await self._publish_snapshot(player.session_id)

    async def use_ability(
        self, player: AuthPlayer, ability: str, target_id: str, slot: int, amount: int,
        cure: bool = False,
    ) -> dict:
        """Spend a class resource. The engine resolves it at once, without the DM."""
        return await self._act_at_once(
            player, lambda turn: abilities.use(turn, ability, target_id, slot, amount, cure)
        )

    async def _act_at_once(
        self, player: AuthPlayer, act: Callable[[TurnContext], bool], told: bool = True
    ) -> dict:
        """Do something without the DM. `act` returns whether it took the action, which in
        a fight ends the turn. Unless `told`, only what happens in a fight joins the story."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            turn = TurnContext(state, character.id, self._rng)
            fighting = combat.active_id(turn) is not None
            if fighting:
                self._require_turn(turn, character.id)
                if turn.state.encounter.awaiting == character.id:
                    raise GameError("Wait for the Dungeon Master to answer", 409)
            takes_action = act(turn)
            turn.end_if_won()
            if fighting and takes_action and turn.living_enemies():
                if turn.state.encounter.extra_actions:
                    turn.state.encounter.extra_actions -= 1
                else:
                    combat.end_turn(turn)
            turn.end_if_won()
            turn.state.rest = None
            if not told and not fighting and not turn.curse_shown:
                turn.log.clear()
            await self._keep(db, session, state, turn, None)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def cast_quickly(
        self, player: AuthPlayer, spell: str, slot_level: int, target_id: str, item: str = "",
        quickened: bool = False, choice: str = "",
    ) -> dict:
        """Cast a bonus-action spell in a fight, or a Quickened one. With an item and no
        spell, a thief's Fast Hands use a potion. The action is still to come."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            turn = TurnContext(state, character.id, self._rng)
            if combat.active_id(turn) is None:
                raise GameError("Outside a fight, cast it as your action", 409)
            self._require_turn(turn, character.id)
            if turn.state.encounter.awaiting == character.id:
                raise GameError("Wait for the Dungeon Master to answer", 409)
            if item and not spell:
                turn.use_quickly(item, target_id or None)
            elif spell not in SPELLS or not (SPELLS[spell].bonus_action or quickened):
                raise GameError("That spell takes your action")
            elif item:
                if character.find_item(item).gear.scroll != spell:
                    raise GameError("That spell is not on the scroll")
                turn.use_item(item, target_id or None, quick=True)
            else:
                metamagic = "quickened" if quickened else ""
                turn.cast(spell, slot_level, target_id or None, choice, metamagic)
            turn.end_if_won()
            turn.state.rest = None
            await self._keep(db, session, state, turn, None)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def stop_concentrating(self, player: AuthPlayer) -> dict:
        """Let go of a spell: possible at any moment, and costs nothing."""

        async def change(db, session, state: GameState) -> None:
            turn = TurnContext(state, self._own_character(player, state).id, self._rng)
            turn.stop_concentrating()
            await self._keep(db, session, state, turn, None)

        return await self._mutate(player.session_id, change, owner=player.id)

    # --- companions -------------------------------------------------------

    async def summon(self, player: AuthPlayer, spell: str, form: str, name: str) -> dict:
        """Cast a summoning spell. The engine resolves it; the DM narrates it."""
        async with self._coordinator.slot(player.session_id, player.id):
            async with self._sessions() as db:
                session = await db.get_one(SessionRow, player.session_id)
                state = await repository.load_state(db, session)
            character = self._own_character(player, state)
            turn = TurnContext(state, character.id, self._rng)
            fighting = combat.active_id(turn) is not None
            if fighting:
                self._require_turn(turn, character.id)
            scene = companions.summon(turn, spell, form, name)
            if fighting:  # casting takes the turn
                combat.end_turn(turn)
            turn.state.rest = None
            turn.action_used = True
            await self._narrate_and_commit(
                session, turn, client_action_id=f"event-{new_id()}",
                action_text=f"{character.name} casts a summoning spell.",
                intent={"type": "summon"}, scene=scene,
            )
            return await self.snapshot(session.id)

    async def add_companion(
        self, player: AuthPlayer, character_id: str, creature: str, name: str
    ) -> dict:
        """The host has a creature join a character."""
        self._require_host(player)

        async def change(db, session, state: GameState) -> None:
            if character_id not in state.characters:
                raise GameError("Character not found", 404)
            scratch = TurnContext(state, character_id)
            companions.add_ally(scratch, character_id, creature, name)
            state.companions = scratch.state.companions

        return await self._mutate(player.session_id, change, owner=player.id)

    async def command_companion(
        self, player: AuthPlayer, companion_id: str, action: str, target_id: str
    ) -> dict:
        async def change(db, session, state: GameState) -> None:
            owner = self._own_character(player, state)
            if companions.find(state, companion_id).owner_id != owner.id:
                raise GameError("That is not your companion", 403)
            companions.command(state, companion_id, action, target_id)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def dismiss_companion(self, player: AuthPlayer, companion_id: str) -> dict:
        async def change(db, session, state: GameState) -> None:
            companion = companions.find(state, companion_id)
            owner = state.characters.get(companion.owner_id)
            if not player.is_host and (owner is None or owner.player_id != player.id):
                raise GameError("Only its owner or the host can dismiss it", 403)
            companions.dismiss(state, companion_id)

        return await self._mutate(player.session_id, change, owner=player.id)

    # --- loot -------------------------------------------------------------

    async def search_loot(self, player: AuthPlayer) -> dict:
        """Search for loot. The engine rolls the finds; the DM only narrates them."""
        async with self._coordinator.slot(player.session_id, player.id):
            async with self._sessions() as db:
                session = await db.get_one(SessionRow, player.session_id)
                state = await repository.load_state(db, session)
            character = self._own_character(player, state)
            turn = TurnContext(state, character.id, self._rng)
            scene = search(turn)
            turn.state.rest = None
            turn.action_used = True
            await self._narrate_and_commit(
                session, turn, client_action_id=f"event-{new_id()}",
                action_text=f"{character.name} searches for loot.",
                intent={"type": "search"}, scene=scene,
            )
            return await self.snapshot(session.id)

    async def take_loot(self, player: AuthPlayer, what: str) -> dict:
        """Move coins or an item from the shared pile to the party."""

        async def change(db, session, state: GameState) -> None:
            take(state, self._own_character(player, state), what)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def set_model(self, player: AuthPlayer, provider_id: str, model_id: str) -> dict:
        """Switch the DM's model. Takes effect from the next turn."""
        self._require_host(player)
        await self._registry.validate(provider_id, model_id)

        # Not queued: the host must be able to leave a model that is hanging.
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            session.provider_id = provider_id
            session.model_id = model_id
        return await self._publish_snapshot(player.session_id)

    def throttle(self, player: AuthPlayer, kind: str) -> None:
        """Count one free roll ("dice") or model-list request ("models"); 429 when too many."""
        limiter = self._dice_limit if kind == "dice" else self._lookup_limit
        limiter.check(player.id)
        limiter.record(player.id)

    async def set_reply_length(self, player: AuthPlayer, length: str) -> dict:
        """Host only: how long the AI's replies are. Takes effect from the next turn."""
        self._require_host(player)
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            session.reply_length = length
        return await self._publish_snapshot(player.session_id)

    # --- the turn ---------------------------------------------------------

    async def submit_turn(
        self, player: AuthPlayer, character_id: str, client_action_id: str,
        action_text: str, intent: Intent,
    ) -> dict:
        session_id = player.session_id
        async with self._coordinator.slot(session_id, player.id):
            async with self._sessions() as db:
                session = await db.get_one(SessionRow, session_id)
                state = await repository.load_state(db, session)
                self._owned(player, state, character_id)
                existing = await db.scalar(select(TurnRow).where(
                    TurnRow.session_id == session_id,
                    TurnRow.client_action_id == client_action_id,
                ))
            if existing is not None:
                if existing.character_id != character_id:
                    raise GameError("That action id was already used", 409)
                return await self._turn_response(session_id, existing, duplicate=True)

            turn = TurnContext(state, character_id, self._rng)
            fighting = combat.active_id(turn) is not None
            if fighting:
                self._require_turn(turn, character_id)
            human = session.dm_player_id is not None
            if human and turn.state.encounter.awaiting == character_id:
                raise GameError("Wait for the Dungeon Master to answer", 409)
            if not fighting:
                turn.count_action()  # short spells run out as the story moves on
            turn.resolve_intent(intent)
            if intent.type == "free" and not fighting:
                turn.dress_as_told(action_text)
            turn.state.rest = None  # the story moved on, so any planned rest is off
            # Moving the story along is what makes the area worth searching again.
            ground = turn.state.loot
            ground.since_search = min(SEARCH_EVERY, ground.since_search + 1)
            ground.age_claims()
            # Regaining consciousness on a death save leaves the turn still to be taken.
            keeps_turn = intent.type == "death_save" and turn.actor.status == "ok"
            ends_turn = fighting and not keeps_turn
            if ends_turn and turn.state.encounter.extra_actions:  # Action Surge
                turn.state.encounter.extra_actions -= 1
                ends_turn = False
            # Declared actions are settled already, so the DM can narrate the monsters
            # too. A described action is still to be played out by the DM first.
            if ends_turn and intent.type != "free":
                combat.end_turn(turn)
            # A human DM plays a described action out, then ends the turn.
            if human and ends_turn and intent.type == "free":
                turn.state.encounter.awaiting = character_id
            row = await self._narrate_and_commit(
                session, turn, client_action_id=client_action_id,
                action_text=action_text, intent=intent.model_dump(),
                end_turn=ends_turn and intent.type == "free" and not human,
            )
            if not fighting and intent.type in ASKED_AFTER:
                self._keep_place(session)
            return await self._turn_response(session_id, row, duplicate=False)

    async def _narrate_and_commit(
        self, session: SessionRow, turn: TurnContext, *, client_action_id: str,
        action_text: str, intent: dict, scene: str = "", end_turn: bool = False,
        place: Place | None = None,
    ) -> TurnRow:
        """Have the DM narrate the scratch state, then save it. Caller holds the slot.

        `place` is where the party is from now on, if the engine has moved it.
        """
        async with self._sessions() as db:
            history_rows = await repository.recent_turns(db, session.id, HISTORY_TURNS)
            names = await repository.character_names(db, session.id)
        human = None
        if session.dm_player_id:
            async with self._sessions() as db:
                human = await db.get(PlayerRow, session.dm_player_id)
        # A person narrates: the model is neither needed nor asked.
        context = None if human else DMContext(
            provider=self._registry.get(session.provider_id), model=session.model_id,
            turn=turn, title=session.title, scene=scene, reply_length=session.reply_length,
            journal=session.journal if session.journal_on else {}, place=place or place_of(session),
            encounters=session.encounters if intent["type"] == "free" else "off",
            draft=Draft(lambda text: self._hub.turn_draft(session.id, text)),
            history=[
                HistoryEntry(
                    names.get(t.character_id, "Dungeon Master"), t.action_text, t.narrative
                )
                for t in history_rows
            ],
        )

        self._stop_clock(session.id)
        self._hub.turn_started(session.id, {
            "client_action_id": client_action_id, "character_id": turn.actor_id,
            "action_text": action_text,
        })
        failure: str | None = "The turn was interrupted; nothing changed."
        try:
            if context:
                outcome = await self._ask_model(session.id, context, action_text)
            else:
                # An event gets the engine's account; an action waits for the DM.
                told = f"{scene} {prose.tell(turn.log)}".strip() if scene else ""
                outcome = DMOutcome(told, [], False)
            narrated = len(turn.log)
            if end_turn:
                combat.end_turn(turn)
            combat.sync(turn)  # a fight may have just begun, grown or finished
            turn.end_if_won()
            narrative = outcome.narrative
            # What happened after the DM spoke joins the story, told without the
            # numbers; those stay in the log.
            later = prose.tell(turn.log[narrated:]) if context else ""
            if later:
                narrative = f"{narrative}\n\n{later}"
            row = TurnRow(
                id=new_id(), session_id=session.id, character_id=turn.actor_id,
                client_action_id=client_action_id, action_text=action_text,
                intent=intent, log=turn.log, log_outcomes=turn.outcomes, narrative=narrative,
                notices=outcome.notices,
                provider_id="human" if human else session.provider_id,
                model_id=human.display_name if human else session.model_id,
                input_tokens=outcome.input_tokens, output_tokens=outcome.output_tokens,
                cached_tokens=outcome.cached_tokens,
            )
            await self._commit(session, turn.state, row, place)
            failure = None
        except LLMError as exc:
            failure = str(exc)
            raise
        finally:
            if failure:
                self._hub.turn_finished(session.id, error=failure)
                self._in_background(self._refresh_clock(session.id))

        # Snapshot first so clients never see "finished" before the new state.
        try:
            snapshot = await self._publish_snapshot(session.id)
        finally:
            self._hub.turn_finished(session.id)
        self._set_clock(session.id, snapshot)  # the next player's time starts now
        if context:
            self._keep_journal(session.id, row.sequence)
        return row

    async def _ask_model(
        self, session_id: str, context: DMContext, action_text: str
    ) -> DMOutcome:
        """Run the DM call as its own task so that the host can cancel it."""
        task = asyncio.ensure_future(send_prompt_to_dm(context, action_text))
        self._model_calls[session_id] = task
        try:
            return await task
        except asyncio.CancelledError:
            # Cancelled by the host (the task) rather than by the server shutting down.
            current = asyncio.current_task()
            if task.cancelled() and not (current and current.cancelling()):
                raise LLMError(
                    "The host stopped this turn. Nothing changed; send it again to retry.",
                    retryable=True,
                ) from None
            raise
        finally:
            self._model_calls.pop(session_id, None)

    async def cancel_turn(self, player: AuthPlayer) -> dict:
        """Host only: stop the Dungeon Master's answer that is taking too long."""
        self._require_host(player)
        task = self._model_calls.get(player.session_id)
        if task is None or task.done():
            raise GameError("There is no answer to stop", 409)
        task.cancel()
        return {"cancelled": True}

    async def _commit(
        self, loaded: SessionRow, state: GameState, row: TurnRow | None = None,
        place: Place | None = None,
    ) -> None:
        """Write the state (and the turn, if any) in one transaction."""
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, loaded.id, with_for_update=True)
            if session.version != loaded.version:
                raise GameError("The game changed during this turn. Please try again.", 409)
            # Players may have been removed while the DM was speaking.
            present = (await repository.load_state(db, session)).characters
            departed = [key for key in state.characters if key not in present]
            if row is not None and row.character_id in departed:
                raise GameError("That player was removed; the turn was discarded", 403)
            for key in departed:
                del state.characters[key]
            if departed:
                repository.tidy(state)
            await repository.save_state(db, session, state)
            session.version += 1
            if row is None:
                return
            last = await db.scalar(
                select(func.max(TurnRow.sequence)).where(TurnRow.session_id == session.id)
            )
            row.sequence = (last or 0) + 1
            if place:  # newer than any answer of the model that is still on its way
                session.place = place.model_copy(
                    update={"through": row.sequence}).model_dump()
                session.visited = remember(session.visited, place)
            db.add(row)
            await db.flush()
            await db.refresh(row)

    async def _turn_response(self, session_id: str, row: TurnRow, *, duplicate: bool) -> dict:
        snapshot = await self.snapshot(session_id)
        character = next(c for c in snapshot["characters"] if c["id"] == row.character_id)
        return {
            "narrative": row.narrative,
            "turn": repository.turn_view(row),
            "character": character,
            "encounter": snapshot["encounter"],
            "version": snapshot["version"],
            "duplicate": duplicate,
        }

    # --- shared machinery -------------------------------------------------

    async def _mutate(self, session_id: str, change: Change, owner: str = "") -> dict:
        """A change to game state made outside a DM turn, in the session's queue."""
        async with self._coordinator.slot(session_id, owner):
            async with self._sessions.begin() as db:
                session = await db.get_one(SessionRow, session_id, with_for_update=True)
                state = await repository.load_state(db, session)
                await change(db, session, state)
                await db.flush()
                await repository.save_state(db, session, state)
                session.version += 1
            return await self._publish_snapshot(session_id)

    async def _publish_snapshot(self, session_id: str) -> dict:
        # Reading and sending under one lock keeps snapshots in the order they happened.
        async with self._publishing.setdefault(session_id, asyncio.Lock()):
            snapshot = await self.snapshot(session_id)
            self._hub.publish(session_id, {"type": "snapshot", "state": snapshot})
            self._set_clock(session_id, snapshot)
        return snapshot

    @staticmethod
    def _active_character(player_id: str):
        return select(CharacterRow.id).where(
            CharacterRow.player_id == player_id, CharacterRow.retired_at.is_(None)
        )

    @staticmethod
    def _owned(player: AuthPlayer, state: GameState, character_id: str) -> Character:
        character = state.characters.get(character_id)
        if character is None:
            raise GameError("Character not found", 404)
        if character.player_id != player.id:
            raise GameError("That is not your character", 403)
        return character

    @staticmethod
    def _own_character(player: AuthPlayer, state: GameState) -> Character:
        for character in state.characters.values():
            if character.player_id == player.id and character.status != "dead":
                return character
        raise GameError("You need a living character to do that", 409)

    @staticmethod
    def _require_turn(turn: TurnContext, character_id: str) -> None:
        active = combat.active_id(turn)
        if active and active != character_id:
            holder = turn.state.characters.get(active)
            raise GameError(f"It is {holder.name if holder else 'someone else'}'s turn", 409)

    @staticmethod
    def _require_present(row: PlayerRow) -> None:
        """Catch requests that were already in flight when the player was removed."""
        if row.removed_at is not None:
            raise GameError("You were removed from this game", 403)

    @staticmethod
    def _require_host(player: AuthPlayer) -> None:
        if not player.is_host:
            raise GameError("Only the host can do that", 403)
