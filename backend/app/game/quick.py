"""What a player does in a fight besides the action, and letting go of a spell.

The Dungeon Master is not asked: the story takes it up with the action that follows.
"""

from collections.abc import Callable

from app.game import abilities, combat, prose
from app.game.common import AuthPlayer, GameError
from app.game.engine import GameState, TurnContext
from app.game.open_turn import one_action
from app.models import SessionRow, TurnRow, new_id
from app.rules.spells import SPELLS


class QuickMixin:
    """Methods of GameTurnManager. They rely on its helpers (_settle, _own_character, ...)."""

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

        async def begin(db, session, state: GameState) -> tuple[TurnContext, Callable]:
            character = self._own_character(player, state)
            turn = TurnContext(state, character.id, self._rng)
            fighting = combat.active_id(turn) is not None
            if fighting:
                self._require_turn(turn, character.id)
                if turn.state.encounter.awaiting == character.id:
                    raise GameError("Wait for the Dungeon Master to answer", 409)

            def play() -> bool:
                turn.untold_before = turn.state.encounter.untold
                takes_action = act(turn)
                turn.end_if_won()
                over = False
                if fighting and takes_action and turn.living_enemies():
                    if turn.state.encounter.acted:
                        raise one_action(character)
                    over = not turn.stays_open()
                over = self._finish_turn(turn, over)
                turn.state.rest = None
                if not told and not fighting and not turn.curse_shown:
                    turn.log.clear()
                return over

            return turn, play

        return await self._settle(player, begin)

    async def cast_quickly(
        self, player: AuthPlayer, spell: str, slot_level: int, target_id: str, item: str = "",
        quickened: bool = False, choice: str = "", again: bool = False,
    ) -> dict:
        """Cast a bonus-action spell in a fight, or a Quickened one. With an item and no
        spell, a thief's Fast Hands use a potion. `again`: a spell cast before strikes once
        more. The action is still to come, or the turn ends with this."""

        async def begin(db, session, state: GameState) -> tuple[TurnContext, Callable]:
            character = self._own_character(player, state)
            turn = TurnContext(state, character.id, self._rng)
            if combat.active_id(turn) is None:
                raise GameError("Outside a fight, cast it as your action", 409)
            self._require_turn(turn, character.id)
            if turn.state.encounter.awaiting == character.id:
                raise GameError("Wait for the Dungeon Master to answer", 409)

            def play() -> bool:
                turn.untold_before = turn.state.encounter.untold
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
                over = self._finish_turn(turn)
                turn.state.rest = None
                return over

            return turn, play

        return await self._settle(player, begin)

    @staticmethod
    def _finish_turn(turn: TurnContext, over: bool = False) -> bool:
        """After something done at once: pass the turn on if it is over, or if the action
        was taken before and nothing more can follow. Returns whether that was so."""
        acted = turn.state.encounter.acted
        turn.end_if_won()
        if not turn.living_enemies():  # it is won: a story left open is told now
            return bool(turn.untold_before)
        over = over or acted and not turn.bonus_options()
        if over:
            combat.end_turn(turn)
            turn.end_if_won()
        return over

    async def _tell_turn(
        self, session: SessionRow, turn: TurnContext, client_action_id: str = "",
    ) -> TurnRow:
        """A turn that stayed open is over, and the creatures have answered. The Dungeon
        Master tells all of it, unless everything they have not told is the creatures' doing,
        which the engine tells as it does after any action in the player's own words."""
        action_id = client_action_id or f"event-{new_id()}"
        actions = turn.take_up()
        if turn.before and session.dm_player_id is None:
            return await self._narrate_and_commit(
                session, turn, client_action_id=action_id, action_text=actions,
                intent={"type": "end"},
            )
        row = self._engine_row(
            session.id, turn, action_id, "", {"type": "end"},
            prose.tell([*turn.before, *turn.log]))
        await self._commit(session, turn.state, row)
        await self._publish_snapshot(session.id)
        return row

    @staticmethod
    def _engine_row(
        session_id: str, turn: TurnContext, client_action_id: str, action_text: str,
        intent: dict, narrative: str,
    ) -> TurnRow:
        """A player's turn that needs no model."""
        return TurnRow(
            id=new_id(), session_id=session_id, character_id=turn.actor_id,
            client_action_id=client_action_id, action_text=action_text, intent=intent,
            log=turn.log, log_outcomes=turn.outcomes, narrative=narrative, notices=[],
            provider_id="human", model_id="the game",
        )

    async def stop_concentrating(self, player: AuthPlayer) -> dict:
        """Let go of a spell: possible at any moment, and costs nothing."""

        async def change(db, session, state: GameState) -> None:
            turn = TurnContext(state, self._own_character(player, state).id, self._rng)
            turn.stop_concentrating()
            await self._keep(db, session, state, turn, None)

        return await self._mutate(player.session_id, change, owner=player.id)
