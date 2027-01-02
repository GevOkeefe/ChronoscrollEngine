"""Initiative and turn order, following the D&D Beyond free rules.

Everyone rolls a Dexterity check, identical monsters share one roll, and surprised
combatants (see `ambush.py`) roll with disadvantage. The engine plays the monsters' turns; a player
may act only on theirs. Ties go to the party (the rules leave them to the DM).
Monsters that arrive mid-fight (not covered by those rules) roll and slot in.
"""

from app.game import companions
from app.game.ambush import FIRST
from app.game.engine import INCAPACITATING, Combatant, GameState, TurnContext
from app.game.possession import possessor
from app.rules.character import Character
from app.rules.data import MONSTERS
from app.rules.dice import Advantage, roll_d20

# What a character took on for a round: a defense, an open guard, a hiding place.
UNTIL_NEXT_TURN = ("guarded", "located", "reckless", "hidden", "away", "landed")
TAKES_TURNS = ("ok", "dying")  # the dying make a death saving throw on their turn


def active_id(turn: TurnContext) -> str | None:
    """Whose turn it is, or None outside combat."""
    return turn.state.encounter.active_id if turn.living_enemies() else None


def _roll_character(turn: TurnContext, character: Character, surprised: bool) -> Combatant:
    hindered = (
        surprised or not character.hp or character.exhaustion > 0
        or bool(INCAPACITATING & set(character.conditions))
    )
    alert = "initiative" in character.worn.keen or turn.adept(character, "dex")
    mode: Advantage = "none" if hindered == alert else "advantage" if alert else "disadvantage"
    roll = roll_d20(character.initiative, mode, turn.rng)
    turn.record(f"{character.name} rolls initiative: {roll.breakdown}")
    return Combatant(id=character.id, side="party", initiative=roll.total)


def _newcomers(turn: TurnContext) -> list[Combatant]:
    surprised = set(turn.state.encounter.surprised)
    known = {entry.id for entry in turn.state.encounter.order}
    new = [
        _roll_character(turn, c, c.id in surprised)
        for c in turn.state.characters.values()
        if c.id not in known and c.status != "dead"
    ]
    groups: dict[str, list] = {}
    for enemy in turn.living_enemies():
        if enemy.id not in known:
            groups.setdefault(enemy.monster, []).append(enemy)
    for monster, enemies in groups.items():
        mode = "disadvantage" if surprised & {e.id for e in enemies} else "none"
        roll = roll_d20(MONSTERS[monster].initiative, mode, turn.rng)
        names = ", ".join(e.name for e in enemies)
        turn.record(f"Initiative for {names}: {roll.breakdown}")
        new += [Combatant(id=e.id, side="enemy", initiative=roll.total) for e in enemies]
    return new


def sync(turn: TurnContext) -> None:
    """Start, extend or end the turn order to match who is in the fight."""
    encounter = turn.state.encounter
    turn.leave_statues()
    turn.drive_out()
    turn.point_out()
    if not turn.living_enemies():
        encounter.order, encounter.current, encounter.round = [], 0, 0
        encounter.surprised = []
        return
    starting = not encounter.order
    if starting:
        turn.begin_hidden()
    active = encounter.active_id
    new = _newcomers(turn)
    if new:
        encounter.order = sorted(
            [*encounter.order, *new], key=lambda e: (-e.initiative, e.side == "enemy")
        )
    if starting:
        encounter.current, encounter.round = -1, 1
        _advance(turn)
        return
    if active is None:  # nobody could act before; someone may be able to now
        _advance(turn)
        return
    encounter.current = next(i for i, e in enumerate(encounter.order) if e.id == active)
    if not _can_act(turn.state, active):
        _advance(turn)


def end_turn(turn: TurnContext) -> None:
    """Pass to the next player, playing any monsters' turns on the way."""
    if turn.state.encounter.order and turn.living_enemies():
        owner = turn.state.encounter.active_id
        if owner in turn.state.characters:
            companions.take_turn(turn, owner)
        if turn.living_enemies():  # their companions may have finished the fight
            _advance(turn)
        turn.leave_statues()
    else:
        sync(turn)


def leave(state: GameState, character_id: str) -> None:
    """Take a departed character out of the order without playing anyone's turn."""
    encounter = state.encounter
    index = next((i for i, e in enumerate(encounter.order) if e.id == character_id), None)
    if index is None:
        return
    del encounter.order[index]
    if index < encounter.current:
        encounter.current -= 1
    repair(state)


def resume(turn: TurnContext) -> None:
    """Play a waiting monster's turn once nobody is choosing for the monsters."""
    encounter = turn.state.encounter
    active = encounter.active_id
    if encounter.manual or not active or active in turn.state.characters:
        return
    targets = turn.prey()
    if targets and any(e.id == active for e in turn.living_enemies()):
        turn.enemy_turn(active, turn.whom(active, targets[turn.die(len(targets)) - 1]))
    if turn.living_enemies():
        _advance(turn)


def _can_act(state: GameState, combatant_id: str) -> bool:
    character = state.characters.get(combatant_id)
    if character is None:
        encounter = state.encounter
        # A monster's turn waits for the DM only while there is someone to attack.
        targets = state.companions or any(c.hp > 0 for c in state.characters.values())
        return encounter.manual and bool(targets) and any(
            e.id == combatant_id and e.hp > 0 for e in encounter.enemies
        )
    return _takes_turns(state, character)


def _takes_turns(state: GameState, character: Character) -> bool:
    """A statue has no saving throw to make and nothing to decide, and neither has whoever
    lost their body to a ghost: the turn passes."""
    return (
        character.status in TAKES_TURNS and "petrified" not in character.conditions
        and possessor(state, character.id) is None
    )


def repair(state: GameState) -> None:
    """Make sure the turn belongs to a player who can take it.

    Outside a turn commit nobody plays the monsters, so the turn passes straight to
    the next able player. If there is none, the order is dropped and initiative is
    rolled again on the next action. This can never leave the game stuck.
    """
    encounter = state.encounter
    if not encounter.order or _can_act(state, encounter.active_id or ""):
        return
    count = len(encounter.order)
    start = max(encounter.current, 0)
    for step in range(count):
        index = (start + step) % count
        if _can_act(state, encounter.order[index].id):
            if start + step >= count:
                encounter.round += 1
            encounter.current = index
            return
    encounter.order, encounter.current, encounter.round = [], 0, 0


def _finish(turn: TurnContext, finished: str) -> None:
    """What the end of somebody's turn brings."""
    turn.end_enemy_turn(finished)
    if character := turn.state.characters.get(finished):
        turn.end_character_turn(character)
        turn.blink(character)
        if character.effects.get("hidden") == FIRST:
            character.effects = {k: v for k, v in character.effects.items() if k != "hidden"}
        turn.outlast_stuns(finished)


def _advance(turn: TurnContext) -> None:
    encounter = turn.state.encounter
    encounter.awaiting = None  # the turn it was about is over
    if finished := encounter.active_id:
        _finish(turn, finished)
    left = len(encounter.order)  # one round, or nobody in the party can act
    while left > 0:
        left -= 1
        encounter.current += 1
        if encounter.current >= len(encounter.order):
            encounter.current = 0
            encounter.round += 1
        entry = encounter.order[encounter.current]
        if entry.side == "party":
            character = turn.state.characters.get(entry.id)
            turn.count_round(entry.id)
            if character and _takes_turns(turn.state, character):
                encounter.bonus_used, encounter.extra_actions = False, 0
                encounter.bonus_spell = False
                encounter.reacted = [i for i in encounter.reacted if i != entry.id]
                character.effects = {  # a defense lasts until its owner's turn
                    k: v for k, v in character.effects.items()
                    if k not in UNTIL_NEXT_TURN or v == FIRST
                }
                turn.record(f"It is {character.name}'s turn")
                turn.loosen()
                turn.stand_up(character)
                turn.start_turn(character)
                if turn.run_wild(character):
                    _finish(turn, character.id)
                    if not turn.living_enemies():
                        return
                    left = len(encounter.order)  # their own turn comes a round later
                    continue
                return
            turn.outlast_stuns(entry.id)
            if character:  # nobody to give orders, so their companions fend alone
                companions.take_turn(turn, character.id)
                if not turn.living_enemies():
                    return  # they finished the fight
            continue
        enemy = next((e for e in turn.living_enemies() if e.id == entry.id), None)
        if enemy:
            turn.count_round(enemy.id)
            turn.start_enemy_turn(enemy)
            turn.face_guardians(enemy)
            if not enemy.hp:  # it bled to death, or the spirits had it
                if not turn.living_enemies():
                    return
                continue
        targets = turn.prey()
        if enemy and targets:
            if encounter.manual:  # the human DM decides what it does
                turn.record(f"It is {enemy.name}'s turn")
                return
            turn.enemy_turn(enemy.id, turn.whom(
                enemy.id, targets[turn.die(len(targets)) - 1]))
            turn.end_enemy_turn(enemy.id)
            if not turn.living_enemies():
                return  # it fell by attacking
    encounter.current = -1  # nobody in the party can act
