"""Familiars, steeds, summoned creatures and allies, with statistics from the SRD data.

A companion acts when its owner's turn ends: on the owner's command if one was given,
otherwise on its own. Simplifications against the rules: companions share their
owner's place in the initiative order, and positions and concentration are not tracked.
"""

from dataclasses import dataclass
from uuid import uuid4

from app.game.engine import (
    INCAPACITATING, Command, Companion, GameState, TurnContext,
)
from app.rules.character import Character, RuleError
from app.rules.monsters import ALL_MONSTERS, MONSTERS, find_monster
from app.rules.spells import SPELLS, SUMMONING_SPELLS

MAX_ALLIES = 2  # story companions per character
MAX_UNDEAD = 4
MAX_COMPANIONS = 16  # in the whole party
MAX_ALLY_CHALLENGE = 2
FAMILIAR_COST_CP = 1000  # the charcoal, incense and herbs the spell consumes
_FAMILIARS = (
    "bat", "cat", "crab", "frog", "hawk", "lizard", "octopus", "owl", "poisonous-snake",
    "quipper", "rat", "raven", "sea-horse", "spider", "weasel",
)
_PACT_FAMILIARS = ("imp", "quasit", "pseudodragon", "sprite")  # of the Pact of the Chain
_STEEDS = ("warhorse", "pony", "camel", "elk", "mastiff")


@dataclass(frozen=True)
class Summon:
    kind: str  # the kind of companion it makes
    forms: tuple[str, ...]
    uses_slot: bool
    in_combat: bool  # False: the casting takes too long for a fight
    note: str
    pact_forms: tuple[str, ...] = ()  # more of them, for a warlock of the Chain


SUMMONS: dict[str, Summon] = {
    "find_familiar": Summon(
        "familiar", _FAMILIARS, False, False,
        "Cast as a ritual (no spell slot); consumes 10 gp of materials.", _PACT_FAMILIARS,
    ),
    "find_steed": Summon("steed", _STEEDS, True, False, "Uses a level 2 slot."),
    "animate_dead": Summon(
        "undead", ("skeleton", "zombie"), True, False,
        "Uses a level 3 slot. It serves until the next long rest.",
    ),
    "conjure_animals": Summon(
        "conjured",
        tuple(sorted(
            k for k, m in MONSTERS.items()
            if m.kind == "beast" and m.challenge <= MAX_ALLY_CHALLENGE
        )),
        True, True,
        "Uses a level 3 slot: 8, 4, 2 or 1 beasts by their challenge. They last until "
        "the fight ends or the party rests.",
    ),
}


def ally_creatures() -> list[str]:
    """Creatures that may join a party in the story."""
    return sorted(
        k for k, m in ALL_MONSTERS.items() if m.challenge <= MAX_ALLY_CHALLENGE
    )


def _conjured_count(challenge: float) -> int:
    return 8 if challenge <= 0.25 else 4 if challenge <= 0.5 else 2 if challenge <= 1 else 1


def _join(
    turn: TurnContext, owner: Character, monster: str, name: str, kind: str
) -> Companion:
    if len(turn.state.companions) >= MAX_COMPANIONS:
        raise RuleError("The party cannot manage any more companions")
    creature = ALL_MONSTERS[monster]
    taken = {c.name.lower() for c in turn.state.companions}
    taken |= {c.name.lower() for c in turn.state.characters.values()}
    base = (name.strip() or f"{owner.name}'s {creature.name}")[:40]
    chosen, number = base, 1
    while chosen.lower() in taken:
        number += 1
        chosen = f"{base[:35]} {number}"
    companion = Companion(
        id=f"companion-{uuid4().hex[:10]}", owner_id=owner.id, monster=monster,
        name=chosen, kind=kind, hp=creature.hp, max_hp=creature.hp,
    )
    turn.state.companions = [*turn.state.companions, companion]
    turn.record(f"{companion.name} ({creature.name}) joins {owner.name}")
    return companion


def summon(turn: TurnContext, spell_key: str, form: str, name: str = "") -> str:
    """The acting character casts a summoning spell. Returns the scene to narrate."""
    actor, rules = turn.actor, SUMMONS.get(spell_key)
    if actor.status != "ok" or INCAPACITATING & set(actor.conditions):
        raise RuleError(f"{actor.name} is in no state to cast a spell")
    turn.act_freely()
    turn.calm()
    from_feat = spell_key in actor.feat_spells
    if rules is None or (spell_key not in actor.spells and not from_feat):
        raise RuleError(f"{actor.name} does not know that summoning spell")
    spell = SPELLS[spell_key]
    pact = rules.pact_forms if actor.chose("boon", "chain") else ()
    if form not in (*rules.forms, *pact):
        raise RuleError(f"{spell.name} cannot summon that creature")
    fighting = bool(turn.living_enemies())
    if fighting and not rules.in_combat:
        raise RuleError(f"{spell.name} takes too long to cast during a fight")
    mine = [c for c in turn.state.companions if c.owner_id == actor.id]
    if rules.kind == "undead" and sum(c.kind == "undead" for c in mine) >= MAX_UNDEAD:
        raise RuleError(f"{actor.name} cannot control more undead")

    seen = not turn.unseen(actor)
    if rules.uses_slot:
        fitting = [
            int(level) for level, pool in actor.spell_slots.items()
            if int(level) >= spell.level and pool.remaining > 0
        ]
        actor.spend_slot(min(fitting, default=spell.level))
    if rules.kind == "familiar":
        actor.change_gold(-FAMILIAR_COST_CP)
    if fighting and turn.counters(spell, "", seen):
        return f"{actor.name} tries to cast {spell.name}, but the spell is countered."
    turn.record(f"{actor.name} casts {spell.name}")

    if rules.kind != "undead":  # casting again replaces what the spell made before
        turn.state.companions = [
            c for c in turn.state.companions
            if not (c.owner_id == actor.id and c.kind == rules.kind)
        ]
    count = 1
    if rules.kind == "conjured":
        room = MAX_COMPANIONS - len(turn.state.companions)
        count = max(1, min(room, _conjured_count(ALL_MONSTERS[form].challenge)))
    made = [_join(turn, actor, form, name, rules.kind) for _ in range(count)]
    if fighting:  # they arrive now and act from the owner's next turn
        for companion in made:
            companion.command = Command(action="hold")
    return f"{actor.name} casts {spell.name}, and {', '.join(c.name for c in made)} appears."


def add_ally(turn: TurnContext, owner_ref: str, creature: str, name: str = "") -> str:
    """A creature joins a character in the story (the DM or the host decides)."""
    owner = turn.character(owner_ref)
    if owner.status == "dead":
        raise RuleError(f"{owner.name} is dead")
    monster = find_monster(creature)
    key = monster.key if monster else creature.strip().lower().replace(" ", "-")
    if key not in ally_creatures():
        raise RuleError(
            f"Only a creature of challenge {MAX_ALLY_CHALLENGE} or lower can join"
        )
    allies = sum(
        c.owner_id == owner.id and c.kind == "ally" for c in turn.state.companions
    )
    if allies >= MAX_ALLIES:
        raise RuleError(f"{owner.name} already has {MAX_ALLIES} companions from the story")
    return f"{_join(turn, owner, key, name, 'ally').name} joins {owner.name}"


def find(state: GameState, companion_id: str) -> Companion:
    for companion in state.companions:
        if companion.id == companion_id:
            return companion
    raise RuleError("That companion is gone")


def command(state: GameState, companion_id: str, action: str, target_id: str) -> None:
    """Set (or with "auto", clear) what a companion does at the end of its owner's turn."""
    companion = find(state, companion_id)
    if action == "auto":
        companion.command = None
        return
    if action == "attack" and not companion.can_attack:
        raise RuleError(f"{companion.name} cannot attack")
    if action != "hold" and not any(
        e.id == target_id and e.hp > 0 and not e.hidden for e in state.encounter.enemies
    ):
        raise RuleError("Choose an enemy that is still standing and in sight")
    companion.command = Command(
        action=action, target_id="" if action == "hold" else target_id
    )


def dismiss(state: GameState, companion_id: str) -> None:
    find(state, companion_id)
    state.companions = [c for c in state.companions if c.id != companion_id]


def take_turn(turn: TurnContext, owner_id: str) -> None:
    """Everything belonging to one character acts, as ordered or as it sees fit."""
    for companion in [c for c in turn.state.companions if c.owner_id == owner_id]:
        order, companion.command = companion.command, None
        enemies = turn.in_sight()
        if not enemies:
            continue
        if order and order.action == "hold":
            turn.record(f"{companion.name} holds back")
            continue
        action = order.action if order else ("attack" if companion.can_attack else "help")
        target = next((e for e in enemies if order and e.id == order.target_id), None)
        target = target or enemies[turn.die(len(enemies)) - 1]
        if action == "attack":
            turn.companion_attack(companion, target)
        elif owner_id not in target.vexed_by:
            target.vexed_by = [*target.vexed_by, owner_id]
            owner = turn.state.characters[owner_id]
            turn.record(
                f"{companion.name} distracts {target.name}: {owner.name} has advantage "
                "on the next attack against it"
            )


def after_rest(turn: TurnContext, long: bool) -> None:
    """A completed long rest ends command of the undead and heals the rest."""
    if long:
        turn.dismiss_companions("undead")
        for companion in turn.state.companions:
            companion.hp = companion.max_hp
