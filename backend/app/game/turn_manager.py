"""GameTurnManager: the single point of truth for every change to game state.

Each change runs in its session's queue. A turn follows:

    load state -> resolve the declared action on a scratch copy -> ask the DM
    (which may change the copy through tools) -> commit everything at once

The database is not locked while the model thinks. The commit re-reads the session
row FOR UPDATE and refuses to write if its version moved.
"""

import asyncio
import hashlib
import math
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.game import abilities, combat, companions, prose, repository
from app.game.dm import (
    HISTORY_TURNS, DMContext, DMOutcome, HistoryEntry, execute_tool, send_prompt_to_dm,
)
from app.game.encounter import ENCOUNTER_KINDS, check_can_leave, conscious, resolve_departure
from app.game.engine import (
    Encounter, GameState, Intent, RestPlan, RestProposal, TurnContext,
)
from app.game.loot import SEARCH_EVERY, search, take
from app.game.rest import activities, check_can_rest, participants, resolve_night
from app.game.session_actor import Hub, SessionCoordinator
from app.llm.base import LLMError, ProviderRegistry, ToolCall
from app.models import CharacterRow, ChatRow, PlayerRow, SessionRow, TurnRow, new_id
from app.rules.character import Character, RuleError
from app.rules.creation import MAX_ROLL_SETS, Choices, create_character, roll_ability_set
from app.rules.dice import RandomSource
from app.rules.progression import level_up

MAX_PLAYERS = 6
JOIN_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
JOIN_CODE_LENGTH = 8
MAX_PER_WINDOW = 5  # suggestions per player in ten minutes
TABLE_SUGGESTIONS = 12  # and per game
WINDOW_SECONDS = 600
CHAT_PER_WINDOW = 15  # messages per player
CHAT_WINDOW_SECONDS = 20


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


def _new_join_code() -> str:
    return "".join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(JOIN_CODE_LENGTH))


Change = Callable[[AsyncSession, SessionRow, GameState], Awaitable[None]]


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
        self._made[player_id] = recent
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


class GameTurnManager:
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
        self._publishing: dict[str, asyncio.Lock] = {}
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

    # --- changes outside a DM turn ----------------------------------------

    async def ability_rolls(self, player: AuthPlayer) -> list[list[int]]:
        async with self._sessions() as db:
            row = await db.get_one(PlayerRow, player.id)
            return row.ability_rolls

    async def roll_abilities(self, player: AuthPlayer) -> list[list[int]]:
        """Roll one more set of ability scores. The server keeps every set."""
        async with self._sessions.begin() as db:
            row = await db.get_one(PlayerRow, player.id, with_for_update=True)
            self._require_present(row)
            if await db.scalar(self._active_character(player.id)):
                raise GameError("Your character already has its ability scores", 409)
            if len(row.ability_rolls) >= MAX_ROLL_SETS:
                raise GameError(f"You have used all {MAX_ROLL_SETS} rolls", 409)
            row.ability_rolls = [*row.ability_rolls, roll_ability_set(self._rng)]
            return row.ability_rolls

    async def create_character(self, player: AuthPlayer, name: str, choices: Choices) -> dict:
        character_id = new_id()

        # Adding a character does not wait for the DM: a turn in progress never
        # touches a character it did not load.
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            row = await db.get_one(PlayerRow, player.id)
            self._require_present(row)
            if await db.scalar(self._active_character(player.id)):
                raise GameError("You already have a character in this game", 409)
            state = await repository.load_state(db, session)
            if any(c.name.lower() == name.lower() for c in state.characters.values()):
                raise GameError("Someone in the party already has that name", 409)
            rolls = row.ability_rolls
            if choices.roll_set >= len(rolls):
                raise RuleError("Roll your ability scores first")
            repository.insert_character(db, session.id, create_character(
                character_id=character_id, player_id=player.id, name=name,
                choices=choices, rolled=rolls[choices.roll_set],
            ))

        snapshot = await self._publish_snapshot(player.session_id)
        return next(c for c in snapshot["characters"] if c["id"] == character_id)

    async def retire_character(self, player: AuthPlayer) -> dict:
        """Lay a dead character to rest so its player can make a new one."""

        async def change(db, session, state: GameState) -> None:
            own = next(
                (c for c in state.characters.values() if c.player_id == player.id), None
            )
            if own is None or own.status != "dead":
                raise GameError("Only a dead character can be replaced", 409)
            row = await db.get_one(CharacterRow, own.id)
            row.retired_at = datetime.now(UTC)
            (await db.get_one(PlayerRow, player.id)).ability_rolls = []
            del state.characters[own.id]
            repository.tidy(state)

        return await self._mutate(player.session_id, change, owner=player.id)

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

    async def level_up(self, player: AuthPlayer, spells: list[str]) -> dict:
        """Advance the player's character a level once it has the experience."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            if any(e.hp > 0 for e in state.encounter.enemies):
                raise GameError("Finish the fight before levelling up", 409)
            level_up(character, spells)

        return await self._mutate(player.session_id, change, owner=player.id)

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

    async def drop_item(self, player: AuthPlayer, item_id: str, quantity: int) -> dict:
        """Throw away something the player's character carries. It is gone for good."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            if character.status != "ok":
                raise GameError(f"{character.name} is in no state to do that", 409)
            character.remove_item(item_id, quantity)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def use_ability(
        self, player: AuthPlayer, ability: str, target_id: str, slot: int, amount: int
    ) -> dict:
        """Spend a class resource. The engine resolves it at once, without the DM."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            turn = TurnContext(state, character.id, self._rng)
            fighting = combat.active_id(turn) is not None
            if fighting:
                self._require_turn(turn, character.id)
                if turn.state.encounter.awaiting == character.id:
                    raise GameError("Wait for the Dungeon Master to answer", 409)
            takes_action = abilities.use(turn, ability, target_id, slot, amount)
            turn.end_if_won()
            if fighting and takes_action and turn.living_enemies():
                if turn.state.encounter.extra_actions:
                    turn.state.encounter.extra_actions -= 1
                else:
                    combat.end_turn(turn)
            turn.end_if_won()
            turn.state.rest = None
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

    # --- resting ----------------------------------------------------------

    async def propose_rest(self, player: AuthPlayer, kind: str, approach: str = "") -> dict:
        """Propose a party decision: a rest, or a way out of the current fight."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            if state.rest:
                raise GameError("The party is already deciding something", 409)
            turn = TurnContext(state, character.id)
            if kind in ENCOUNTER_KINDS:
                if conscious(turn):
                    if character.hp == 0:
                        raise GameError("Someone who is conscious must decide that", 409)
                    self._require_turn(turn, character.id)
                check_can_leave(turn, kind, approach)
            else:
                check_can_rest(turn)
            self._suggestions.check(player.id)
            self._table_suggestions.check(player.session_id)
            state.rest = RestProposal(kind=kind, proposed_by=character.id, approach=approach)

        snapshot = await self._mutate(player.session_id, change, owner=player.id)
        self._suggestions.record(player.id)
        self._table_suggestions.record(player.session_id)
        return snapshot

    async def skip_turn(self, player: AuthPlayer, character_id: str) -> dict:
        """The host moves combat past a player who is not answering."""
        self._require_host(player)
        async with self._coordinator.slot(player.session_id, player.id):
            async with self._sessions() as db:
                session = await db.get_one(SessionRow, player.session_id)
                state = await repository.load_state(db, session)
            active = state.encounter.active_id
            if active not in state.characters:
                raise GameError("There is no player's turn to skip", 409)
            if active != character_id:
                raise GameError("That turn is already over", 409)
            turn = TurnContext(state, active, self._rng)
            name = turn.actor.name
            # The rules still require a death saving throw from the dying.
            if turn.actor.status == "dying":
                turn.record(turn.actor.death_save(self._rng))
            else:
                turn.record(f"{name}'s turn is skipped")
            if turn.actor.status != "ok" or not turn.log[-1].startswith("Death save"):
                combat.end_turn(turn)
            turn.state.rest = None
            turn.action_used = True
            await self._narrate_and_commit(
                session, turn, client_action_id=f"event-{new_id()}",
                action_text=f"{name} hesitates.", intent={"type": "skip"},
                scene=f"{name} hesitates and the fight moves on.",
            )
            return await self.snapshot(session.id)

    async def cancel_rest(self, player: AuthPlayer) -> dict:
        async def change(db, session, state: GameState) -> None:
            if not state.rest:
                raise GameError("The party is not deciding anything", 409)
            if not player.is_host:
                if self._own_character(player, state).id != state.rest.proposed_by:
                    raise GameError("Only the proposer or the host can call it off", 403)
            state.rest = None

        return await self._mutate(player.session_id, change, owner=player.id)

    async def ready_for_rest(
        self, player: AuthPlayer, activity: str, hit_dice: int
    ) -> dict:
        """Agree to the proposal (for a rest, with your plan for the night).

        It plays out once everyone who can take part is ready.
        """
        async with self._coordinator.slot(player.session_id, player.id):
            session, state = await self._load_for_rest(player.session_id)
            character = self._own_character(player, state)
            turn = TurnContext(state, character.id)
            if state.rest.kind in ENCOUNTER_KINDS:
                needed = conscious(turn) or participants(turn)
            else:
                if activity not in activities(state.rest.kind):
                    raise RuleError(f"A {state.rest.kind} rest has no such watch")
                if hit_dice > character.hit_dice_remaining:
                    raise RuleError(f"Only {character.hit_dice_remaining} hit dice remaining")
                needed = participants(turn)
            state.rest.plans[character.id] = RestPlan(
                activity=activity, hit_dice=hit_dice, ready=True
            )
            waiting = [
                c for c in needed
                if not (c.id in state.rest.plans and state.rest.plans[c.id].ready)
            ]
            if waiting:
                await self._commit(session, state)
                return await self._publish_snapshot(player.session_id)
            return await self._play_proposal(session, state, character.id)

    async def start_rest(self, player: AuthPlayer) -> dict:
        """The host goes ahead without waiting; absent players sleep or go along."""
        self._require_host(player)
        async with self._coordinator.slot(player.session_id, player.id):
            session, state = await self._load_for_rest(player.session_id)
            # A host whose character has died can still move the party on.
            able = sorted(
                (c for c in state.characters.values() if c.status != "dead"),
                key=lambda c: c.player_id != player.id,
            )
            if not able:
                raise GameError("Nobody in the party can act", 409)
            return await self._play_proposal(session, state, able[0].id)

    async def _load_for_rest(self, session_id: str) -> tuple[SessionRow, GameState]:
        async with self._sessions() as db:
            session = await db.get_one(SessionRow, session_id)
            state = await repository.load_state(db, session)
        if not state.rest:
            raise GameError("The party is not deciding anything", 409)
        return session, state

    async def _play_proposal(
        self, session: SessionRow, state: GameState, actor_id: str
    ) -> dict:
        """The engine resolves the event; the DM only narrates it."""
        turn = TurnContext(state, actor_id, self._rng)
        proposal = turn.state.rest
        kind = proposal.kind
        if kind in ENCOUNTER_KINDS:
            ended = resolve_departure(turn, proposal)
            # A failed attempt costs the proposer their turn.
            if not ended and combat.active_id(turn) == proposal.proposed_by:
                combat.end_turn(turn)
            action = {
                "flee": "The party tries to flee.",
                "surrender": "The party surrenders.",
                "negotiate": "The party tries to talk its way out of the fight.",
            }[kind]
            scene = f"{action} {'It works.' if ended else 'It fails and the fight goes on.'}"
            intent = {"type": "encounter", "choice": kind}
        else:
            completed = resolve_night(turn, proposal)
            action = f"The party settles down for a {kind} rest."
            scene = (
                f"The party completes a {kind} rest." if completed
                else f"The {kind} rest is shattered by an attack."
            )
            intent = {"type": "rest", "rest": kind}
        turn.state.rest = None
        turn.action_used = True
        await self._narrate_and_commit(
            session, turn, client_action_id=f"event-{new_id()}", action_text=action,
            intent=intent, scene=scene,
        )
        return await self.snapshot(session.id)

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

    # --- a human Dungeon Master -------------------------------------------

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
            encounter = state.encounter
            encounter.manual = bool(dm) and not auto_monsters
            if not state.characters:
                return
            scratch = TurnContext(state, next(iter(state.characters)), self._rng)
            if not dm and scratch.state.encounter.awaiting:
                combat.end_turn(scratch)  # nobody is left to answer that action
            combat.resume(scratch)
            await self._keep(db, session, state, scratch, dm)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def dm_narrate(
        self, player: AuthPlayer, text: str, turn_id: str | None, end_turn: bool
    ) -> dict:
        """The Dungeon Master writes: in answer to an action, or on their own."""

        async def change(db, session, state: GameState) -> None:
            dm = await self._require_dm(db, session, player)
            row = None
            if turn_id:
                row = await db.get(TurnRow, turn_id)
                if row is None or row.session_id != session.id:
                    raise GameError("No such action", 404)
                if row.narrative:
                    raise GameError("That action has already been answered", 409)
            log: list[str] = []
            if end_turn and state.encounter.awaiting and state.characters:
                scratch = TurnContext(state, state.encounter.awaiting, self._rng)
                combat.end_turn(scratch)
                scratch.end_if_won()
                self._adopt(state, scratch.state)
                log = scratch.log
            told = "\n\n".join(filter(None, [text, prose.tell(log)]))
            if row is None:
                await self._add_dm_entry(db, session, dm, log, told)
            else:
                row.narrative, row.log = told, [*row.log, *log]
                row.model_id = dm.display_name

        return await self._mutate(player.session_id, change, owner=player.id)

    async def dm_act(self, player: AuthPlayer, tool: str, args: dict) -> dict:
        """The Dungeon Master uses the same tools as the AI, without its limits."""

        async def change(db, session, state: GameState) -> None:
            dm = await self._require_dm(db, session, player)
            if not state.characters:
                raise GameError("Nobody has made a character yet", 409)
            scratch = TurnContext(state, next(iter(state.characters)), self._rng)
            scratch.human_dm = True
            result = execute_tool(scratch, ToolCall("dm", tool, args))
            if result.is_error:
                raise GameError(result.content)
            combat.sync(scratch)  # a fight may have begun, grown or finished
            scratch.end_if_won()
            await self._keep(db, session, state, scratch, dm)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def dm_monster(
        self, player: AuthPlayer, enemy_id: str, action: str, target_id: str
    ) -> dict:
        """Play the turn of the monster that is up."""

        async def change(db, session, state: GameState) -> None:
            dm = await self._require_dm(db, session, player)
            enemy = next(
                (e for e in state.encounter.enemies if e.id == enemy_id and e.hp > 0), None
            )
            if enemy is None or not state.characters or state.encounter.active_id != enemy_id:
                raise GameError("It is not that creature's turn", 409)
            scratch = TurnContext(state, next(iter(state.characters)), self._rng)
            scratch.human_dm = True
            targets = [c.id for c in state.characters.values() if c.hp > 0]
            targets += [c.id for c in state.companions]
            if action == "hold" or action == "auto" and not targets:
                scratch.record(f"{enemy.name} holds back")
            else:
                chosen = target_id
                if action == "auto":
                    chosen = targets[scratch.die(len(targets)) - 1]
                if chosen not in targets:
                    raise GameError("Choose someone who is still standing")
                scratch.enemy_turn(enemy_id, chosen)
            combat.end_turn(scratch)
            scratch.end_if_won()
            await self._keep(db, session, state, scratch, dm)

        return await self._mutate(player.session_id, change, owner=player.id)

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
            await self._add_dm_entry(db, session, dm, scratch.log, prose.tell(scratch.log))

    @staticmethod
    async def _add_dm_entry(
        db: AsyncSession, session: SessionRow, dm: PlayerRow | None,
        log: list[str], narrative: str,
    ) -> None:
        last = await db.scalar(
            select(func.max(TurnRow.sequence)).where(TurnRow.session_id == session.id)
        )
        db.add(TurnRow(
            id=new_id(), session_id=session.id, character_id=None,
            client_action_id=f"dm-{new_id()}", action_text="", intent={"type": "dm"},
            log=list(log), narrative=narrative, notices=[], provider_id="human",
            model_id=dm.display_name if dm else "the game", sequence=(last or 0) + 1,
        ))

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
            turn.resolve_intent(intent)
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
            return await self._turn_response(session_id, row, duplicate=False)

    async def _narrate_and_commit(
        self, session: SessionRow, turn: TurnContext, *, client_action_id: str,
        action_text: str, intent: dict, scene: str = "", end_turn: bool = False,
    ) -> TurnRow:
        """Have the DM narrate the scratch state, then save it. Caller holds the slot."""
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
            turn=turn, title=session.title, scene=scene,
            history=[
                HistoryEntry(
                    names.get(t.character_id, "Dungeon Master"), t.action_text, t.narrative
                )
                for t in history_rows
            ],
        )

        self._hub.turn_started(session.id, {
            "client_action_id": client_action_id, "character_id": turn.actor_id,
            "action_text": action_text,
        })
        failure: str | None = "The turn was interrupted; nothing changed."
        try:
            if context:
                outcome = await send_prompt_to_dm(context, action_text)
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
                intent=intent, log=turn.log, narrative=narrative,
                notices=outcome.notices,
                provider_id="human" if human else session.provider_id,
                model_id=human.display_name if human else session.model_id,
            )
            await self._commit(session, turn.state, row)
            failure = None
        except LLMError as exc:
            failure = str(exc)
            raise
        finally:
            if failure:
                self._hub.turn_finished(session.id, error=failure)

        # Snapshot first so clients never see "finished" before the new state.
        try:
            await self._publish_snapshot(session.id)
        finally:
            self._hub.turn_finished(session.id)
        return row

    async def _commit(
        self, loaded: SessionRow, state: GameState, row: TurnRow | None = None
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
