"""What a player does in a fight besides the action, and letting go of a spell.

The Dungeon Master is not asked: the story takes it up with the action that follows.
"""

from app.game import combat
from app.game.common import AuthPlayer, GameError
from app.game.engine import GameState, TurnContext
from app.rules.spells import SPELLS


class QuickMixin:
    """Methods of GameTurnManager. They rely on its helpers (_mutate, _own_character, ...)."""

    async def cast_quickly(
        self, player: AuthPlayer, spell: str, slot_level: int, target_id: str, item: str = "",
        quickened: bool = False, choice: str = "", again: bool = False,
    ) -> dict:
        """Cast a bonus-action spell in a fight, or a Quickened one. With an item and no
        spell, a thief's Fast Hands use a potion. `again`: a spell cast before strikes once
        more. The action is still to come."""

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
            elif again:
                turn.strike_again(spell, target_id or None, quick=True)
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
