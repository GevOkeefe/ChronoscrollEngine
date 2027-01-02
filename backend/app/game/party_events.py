"""Party decisions played as story events: rests, trips, fleeing, surrendering, skipping a turn."""

from app.game import combat, repository
from app.game.clock import light_at
from app.game.common import AuthPlayer, GameError
from app.game.encounter import ENCOUNTER_KINDS, check_can_leave, conscious, resolve_departure
from app.game.engine import GameState, RestPlan, RestProposal, TurnContext
from app.game.open_turn import one_action
from app.game.place import place_of
from app.game.rest import activities, check_can_rest, participants, resolve_night
from app.game.travel import (
    TRAVEL, check_can_travel, helm_of, plan, resolve_teleport, resolve_travel,
)
from app.models import SessionRow, new_id
from app.rules.character import RuleError


class PartyEventsMixin:
    """Methods of GameTurnManager. They rely on its helpers (_mutate, _commit, ...)."""

    async def set_encounters(self, player: AuthPlayer, how_often: str) -> dict:
        """Host only: how often creatures cross the party's path. From the next turn."""
        self._require_host(player)
        async with self._sessions.begin() as db:
            session = await db.get_one(SessionRow, player.session_id, with_for_update=True)
            session.encounters = how_often
        return await self._publish_snapshot(player.session_id)

    async def propose_rest(
        self, player: AuthPlayer, kind: str, approach: str = "", place: str = "",
        teleport: bool = False,
    ) -> dict:
        """Propose a party decision: a rest, a trip, or a way out of the current fight."""

        async def change(db, session, state: GameState) -> None:
            character = self._own_character(player, state)
            if state.rest:
                raise GameError("The party is already deciding something", 409)
            turn, hours = TurnContext(state, character.id), 0
            if kind in ENCOUNTER_KINDS:
                if conscious(turn):
                    if character.hp == 0:
                        raise GameError("Someone who is conscious must decide that", 409)
                    self._require_turn(turn, character.id)
                    if state.encounter.acted:
                        raise one_action(character)
                check_can_leave(turn, kind, approach)
            elif kind == TRAVEL:
                here, there = place_of(session), self._destination(session, place)
                check_can_travel(turn, here, there)
                if teleport and (character.status != "ok" or helm_of(character) is None):
                    raise GameError(f"{character.name} has nothing that could do that", 409)
                hours = 0 if teleport else plan(
                    session.visited, session.roads, here, there).hours
            else:
                check_can_rest(turn)
            self._suggestions.check(player.id)
            self._table_suggestions.check(player.session_id)
            state.rest = RestProposal(
                kind=kind, proposed_by=character.id, approach=approach,
                place=place if kind == TRAVEL else "", hours=hours,
                teleport=teleport and kind == TRAVEL)

        snapshot = await self._mutate(player.session_id, change, owner=player.id)
        self._suggestions.record(player.id)
        self._table_suggestions.record(player.session_id)
        return snapshot

    async def nudge(self, player: AuthPlayer) -> dict:
        """Remind the player whose turn it is in a fight. Only that seat is told."""
        self._nudge_limit.check(player.id)
        async with self._sessions() as db:
            session = await db.get_one(SessionRow, player.session_id)
            state = await repository.load_state(db, session)
        active = state.encounter.active_id
        character = state.characters.get(active) if active else None
        if character is None:
            raise GameError("It is not a player's turn", 409)
        if character.player_id == player.id:
            raise GameError("It is your own turn", 409)
        self._nudge_limit.record(player.id)
        self._hub.publish_to(session.id, {character.player_id}, {
            "type": "nudge", "from": player.display_name, "character": character.name,
        })
        return {"nudged": character.name}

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
            await self._skip(session, state, {"type": "skip"})
            return await self.snapshot(session.id)

    async def _skip(self, session: SessionRow, state: GameState, intent: dict) -> None:
        """Pass the turn of the player who is up. Caller holds the slot."""
        turn = TurnContext(state, state.encounter.active_id, self._rng)
        name = turn.actor.name
        if turn.state.encounter.acted:  # the turn was open only for a bonus action

            def finish() -> None:
                turn.untold_before = turn.state.encounter.untold
                combat.end_turn(turn)
                turn.end_if_won()

            await self._play(session.id, turn, finish)
            await self._tell_turn(session, turn)
            return

        def act() -> None:
            # The rules still require a death saving throw from the dying.
            if turn.actor.status == "dying":
                turn.record_death_save(turn.actor)
            else:
                turn.record(f"{name}'s turn is skipped")
            if turn.actor.status != "ok" or not turn.log[-1].startswith("Death save"):
                combat.end_turn(turn)

        await self._play(session.id, turn, act)
        turn.state.rest = None
        turn.action_used = True
        await self._narrate_and_commit(
            session, turn, client_action_id=f"event-{new_id()}",
            action_text=f"{name} hesitates.", intent=intent,
            scene=f"{name} hesitates and the fight moves on.",
        )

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
            elif state.rest.kind == TRAVEL:
                needed = participants(turn)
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
        kind, place = proposal.kind, None
        if kind in ENCOUNTER_KINDS:

            def leave() -> bool:
                gone = resolve_departure(turn, proposal)
                # A failed attempt costs the proposer their turn.
                if not gone and combat.active_id(turn) == proposal.proposed_by:
                    combat.end_turn(turn)
                return gone

            ended = await self._play(session.id, turn, leave)
            action = {
                "flee": "The party tries to flee.",
                "surrender": "The party surrenders.",
                "negotiate": "The party tries to talk its way out of the fight.",
            }[kind]
            scene = f"{action} {'It works.' if ended else 'It fails and the fight goes on.'}"
            intent = {"type": "encounter", "choice": kind}
        elif kind == TRAVEL:
            there = self._destination(session, proposal.place)
            here = place_of(session)
            if proposal.teleport:
                bearer = state.characters.get(proposal.proposed_by)
                if bearer is None:
                    raise GameError("Whoever wanted to do that is gone. Call it off", 409)
                place, scene = resolve_teleport(
                    turn, here, there, turn.state.characters[bearer.id], session.clock)
            else:
                place, scene = await self._play(session.id, turn, lambda: resolve_travel(
                    turn, here, there, session.encounters,
                    plan(session.visited, session.roads, here, there), session.clock))
            action = f"The party travels to {there.name}."
            intent = {"type": TRAVEL, "place": there.name}
        else:
            here = place_of(session)
            completed = await self._play(
                session.id, turn, lambda: resolve_night(turn, proposal, here.kind))
            if completed and here.kind:  # the sun has risen, or set, meanwhile
                light = light_at(session.clock + turn.minutes, here.kind, here.light)
                place = here.model_copy(update={"light": light})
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
            intent=intent, scene=scene, place=place,
        )
        return await self.snapshot(session.id)
