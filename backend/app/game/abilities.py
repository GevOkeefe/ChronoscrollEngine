"""Using a class ability: pay for it, then play out its effect."""

from app.game.engine import INCAPACITATING, TurnContext
from app.game.open_turn import one_action
from app.rules.character import Character, RuleError
from app.rules.data import MONSTERS
from app.rules.resources import ABILITIES, SLOT_COST, can_use, remaining, spend

DESTROYED = 0.5  # the challenge up to which a level 5 cleric destroys undead
CURE_COST = 5  # points of Lay on Hands to end a disease or a poison


def use(
    turn: TurnContext, key: str, target_id: str = "", slot: int = 0, amount: int = 0,
    cure: bool = False,
) -> bool:
    """Use the acting character's ability. Returns True if it takes their action."""
    actor, ability = turn.actor, ABILITIES.get(key)
    if ability is None or not can_use(actor, ability):
        raise RuleError(f"{actor.name} has no such ability")
    if actor.status != "ok" or INCAPACITATING & set(actor.conditions):
        raise RuleError(f"{actor.name} is in no state to do that")
    encounter = turn.state.encounter
    if ability.action == "action":
        if encounter.acted:
            raise one_action(actor)
        turn.act_freely()
    fighting = bool(turn.living_enemies())
    if ability.fight_only and not fighting:
        raise RuleError(f"{ability.name} is only of use in a fight")
    if fighting and ability.action == "bonus" and encounter.bonus_used:
        raise RuleError("You have already used your bonus action this turn")

    if key == "lay_on_hands":
        cost = CURE_COST if cure else amount
    elif key == "create_slot":
        cost = SLOT_COST.get(slot, 0)
    elif key == "convert_slot":
        # Points gained are capped at what has been spent.
        cost = -min(max(0, slot), actor.resources_used.get(ability.resource, 0))
    elif not ability.resource:
        cost = 0
    else:
        cost = 1
    if key == "convert_slot":
        if not cost:
            raise RuleError("Your sorcery points are already full, or choose a slot")
    elif ability.resource and cost < 1:
        raise RuleError("Choose how much to spend")
    elif cost and remaining(actor, ability.resource) < cost:
        raise RuleError(f"Not enough {ability.name} left")

    ally = turn.character(target_id) if target_id and ability.target == "ally" else actor
    if key == "rage":
        turn.rage()
    elif key == "reckless":
        turn.go_reckless()
    elif key == "off_hand":
        turn.strike_off_hand(target_id)
    elif key == "frenzy":
        turn.frenzy(target_id)
    elif key == "hide":
        turn.hide()
    elif key == "inspire":
        if ally.id == actor.id or ally.status == "dead":
            raise RuleError("Choose a living companion to inspire")
        die = "1d8" if actor.level >= 5 else "1d6"
        ally.effects = {**ally.effects, "inspired": die}
        turn.record(f"{actor.name} inspires {ally.name} (a {die} on their next roll)")
    elif key == "turn_undead":
        _turn_away(turn, actor, ("undead",))
    elif key == "turn_unholy":
        _turn_away(turn, actor, ("fiend", "undead"))
    elif key == "sacred_weapon":
        gift = max(1, actor.modifier("cha"))
        actor.effects = {**actor.effects, "sacred": str(gift)}
        turn.record(f"{actor.name}'s weapon shines with holy light (+{gift} to hit)")
    elif key == "preserve_life":
        turn.preserve_life()
    elif key == "wild_shape":
        actor.gain_temp_hp(4 * actor.level)
        turn.record(f"{actor.name} takes a beast's shape and its resilience")
    elif key == "second_wind":
        healed = actor.heal_character(
            turn.healing(actor, turn.roll("1d10")) + actor.level, "natural"
        )
        turn.record(f"{actor.name} catches a second wind and regains {healed} HP")
    elif key == "action_surge":
        if encounter.acted:  # the turn is as if the action were still to come
            encounter.acted = False
        else:
            encounter.extra_actions += 1
        turn.record(f"{actor.name} surges into one more action")
    elif key == "flurry":
        turn.record(f"{actor.name} unleashes a flurry of blows")
        turn.flurry(target_id)
    elif key == "patient_defense":
        actor.effects = {**actor.effects, "guarded": "yes"}
        turn.record(f"{actor.name} settles into a patient defense")
    elif key == "lay_on_hands":
        if ally.status == "dead":
            raise RuleError(f"{ally.name} is beyond this")
        if cure:
            turn.record(f"{actor.name} lays hands on {ally.name}")
            turn.lay_hands(ally)
        else:
            healed = ally.heal_character(cost)
            turn.record(f"{actor.name} lays hands on {ally.name}, who regains {healed} HP")
            turn.close_wounds(ally)
    elif key == "create_slot":
        pool = actor.spell_slots.get(str(slot))
        if pool is None or pool.used < 1:
            raise RuleError(f"No used level {slot} slot to recover")
        pool.used -= 1
        turn.record(f"{actor.name} recovers a level {slot} spell slot")
    elif key == "convert_slot":
        actor.spend_slot(slot)
        turn.record(f"{actor.name} turns a level {slot} slot into {-cost} sorcery points")
    elif key in ("arcane_recovery", "natural_recovery"):
        _recover_slots(turn, actor, ability.name, fighting)

    if ability.resource:
        spend(actor, ability.resource, cost)
    if fighting and ability.action == "bonus":
        encounter.bonus_used = True
    return ability.action == "action"


def _turn_away(turn: TurnContext, actor: Character, kinds: tuple[str, ...]) -> None:
    """Turn Undead and Turn the Unholy."""
    unholy = [e for e in turn.foes() if MONSTERS[e.monster].kind in kinds]
    named = " or ".join("fiends" if kind == "fiend" else kind for kind in kinds)
    if not unholy:
        raise RuleError(f"There are no {named} to turn")
    dc = 8 + actor.proficiency_bonus + actor.modifier(actor.rules.caster_ability)
    turn.record(f"{actor.name} presents a holy symbol to turn the {named}")
    for enemy in unholy:
        saved, total, note = turn.enemy_save(enemy, "wis", dc)
        enemy.turned = not saved
        turn.record(
            f"{enemy.name} {'is turned' if enemy.turned else 'resists'} "
            f"({total} vs DC {dc}){note}"
        )
        turn.drive_out()
        monster = MONSTERS[enemy.monster]
        if (
            enemy.turned and actor.has("destroy_undead") and monster.kind == "undead"
            and monster.challenge <= DESTROYED
        ):
            # Nothing clings on here: this is no damage.
            turn.record(turn._hurt_enemy(enemy, enemy.hp, critical=True))


def _recover_slots(turn: TurnContext, actor: Character, name: str, fighting: bool) -> None:
    if fighting:
        raise RuleError(f"{name} needs a quiet moment")
    budget, back = (actor.level + 1) // 2, []
    for level in sorted(map(int, actor.spell_slots), reverse=True):
        pool = actor.spell_slots[str(level)]
        while pool.used and level <= budget:
            pool.used -= 1
            budget -= level
            back.append(f"level {level}")
    if not back:
        raise RuleError("There are no used slots to recover")
    turn.record(f"{actor.name} recovers spell slots: {', '.join(back)}")
