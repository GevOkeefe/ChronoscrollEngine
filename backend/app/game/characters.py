"""A character's life outside the story: rolling, creating, replacing, levelling up, and
what they carry."""

from datetime import UTC, datetime

from app.game import repository
from app.game.common import AuthPlayer, GameError
from app.game.engine import GameState, TurnContext
from app.models import CharacterRow, PlayerRow, SessionRow, new_id
from app.rules.character import Character, RuleError
from app.rules.choosing import choose, swap
from app.rules.creation import MAX_ROLL_SETS, Choices, create_character, roll_ability_set
from app.rules.progression import level_up


def _build(character_id: str, player: PlayerRow, name: str, choices: Choices) -> Character:
    """Apply the choices to the scores the server rolled for this player."""
    rolls = player.ability_rolls
    if choices.roll_set >= len(rolls):
        raise RuleError("Roll your ability scores first")
    return create_character(
        character_id=character_id, player_id=player.id, name=name,
        choices=choices, rolled=rolls[choices.roll_set],
    )


class CharactersMixin:
    """Methods of GameTurnManager. They rely on its helpers (_mutate, _require_present, ...)."""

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
            if session.dm_player_id == player.id:
                raise GameError("The Dungeon Master sits out the party", 409)
            if await db.scalar(self._active_character(player.id)):
                raise GameError("You already have a character in this game", 409)
            state = await repository.load_state(db, session)
            if any(c.name.lower() == name.lower() for c in state.characters.values()):
                raise GameError("Someone in the party already has that name", 409)
            repository.insert_character(
                db, session.id, _build(character_id, row, name, choices)
            )

        snapshot = await self._publish_snapshot(player.session_id)
        return next(c for c in snapshot["characters"] if c["id"] == character_id)

    async def preview_character(self, player: AuthPlayer, name: str, choices: Choices) -> dict:
        """The sheet these choices would give. Nothing is saved or announced."""
        async with self._sessions() as db:
            row = await db.get_one(PlayerRow, player.id)
            self._require_present(row)
            return repository.character_view(_build("preview", row, name, choices))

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

    async def level_up(
        self, player: AuthPlayer, spells: list[str], abilities: dict[str, int] | None = None
    ) -> dict:
        """Advance the player's character a level once it has the experience."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            if any(e.hp > 0 for e in state.encounter.enemies):
                raise GameError("Finish the fight before levelling up", 409)
            level_up(character, spells, abilities)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def choose_features(self, player: AuthPlayer, feature: str, picks: list[str]) -> dict:
        """Make one of the choices a class offers. It is made once and never changed."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            if any(e.hp > 0 for e in state.encounter.enemies):
                raise GameError("Finish the fight before choosing", 409)
            choose(character, feature, picks)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def swap_feature(self, player: AuthPlayer, kind: str, out: str, into: str) -> dict:
        """Replace a spell or an invocation with another, once at each level."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            if any(e.hp > 0 for e in state.encounter.enemies):
                raise GameError("Finish the fight before swapping", 409)
            swap(character, kind, out, into)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def set_reactions(
        self, player: AuthPlayer, shield: bool | None, counterspell: bool | None,
        cutting_words: bool | None = None, throw_back: bool | None = None,
    ) -> dict:
        """Whether the server may spend Shield, Counterspell, Cutting Words or the ki to throw
        a caught missile back for the player's character."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            if shield and "shield" not in [*character.spells, *character.feat_spells]:
                raise GameError(f"{character.name} does not know Shield")
            if counterspell and "counterspell" not in character.spells:
                raise GameError(f"{character.name} does not know Counterspell")
            if cutting_words and not character.has("cutting_words"):
                raise GameError(f"{character.name} does not know Cutting Words")
            if throw_back and not character.has("deflect_missiles"):
                raise GameError(f"{character.name} cannot catch missiles")
            if throw_back is not None:
                character.auto_throw_back = throw_back
            if cutting_words is not None:
                character.auto_cutting_words = cutting_words
            if shield is not None:
                character.auto_shield = shield
            if counterspell is not None:
                character.auto_counterspell = counterspell

        return await self._mutate(player.session_id, change, owner=player.id)

    # --- belongings -------------------------------------------------------

    async def drop_item(self, player: AuthPlayer, item_id: str, quantity: int) -> dict:
        """Throw away something the player's character carries. It is gone for good."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            if character.status != "ok":
                raise GameError(f"{character.name} is in no state to do that", 409)
            item = character.find_item(item_id)
            fighting = any(e.hp > 0 for e in state.encounter.enemies)
            if item.worn and fighting:
                raise GameError(f"In a fight there is no time to take off {item.name}", 409)
            if item.worn and item.gear.curse:
                turn = TurnContext(state, character.id, self._rng)
                turn.clings(turn.actor.find_item(item_id))
                await self._keep(db, session, state, turn, None)
                return
            character.remove_item(item_id, quantity)

        return await self._mutate(player.session_id, change, owner=player.id)

    async def wear_item(self, player: AuthPlayer, item_id: str, worn: bool) -> dict:
        """Put on or take off something carried. In a fight only a shield, as the action."""
        return await self._act_at_once(player, lambda turn: turn.wear(item_id, worn), told=False)

    async def copy_scroll(self, player: AuthPlayer, item_id: str) -> dict:
        """A wizard copies the spell on a scroll into the spellbook, for gold and a check."""
        return await self._act_at_once(player, lambda turn: turn.copy_scroll(item_id))
