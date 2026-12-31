"""Experience points and level advancement (D&D Beyond free rules, levels 1-5)."""

from app.rules.character import Character, RuleError, SlotPool, calculate_modifier
from app.rules.data import ABILITIES, MAX_LEVEL, max_spell_level, spell_slots
from app.rules.origins import RACES
from app.rules.spells import SPELLS

# Ability Score Improvement (2014 Basic Rules): every class gets it at 4th level, and none
# earlier, so within levels 1-5 it is this one. "+2 to one score or +1 to two; you can't
# increase an ability score above 20."
ASI_LEVEL = 4
ASI_POINTS = 2
ASI_MAX_SCORE = 20
ABILITY_NAMES = {
    "str": "Strength", "dex": "Dexterity", "con": "Constitution",
    "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma",
}
ASI_HINT = "Choose +2 to one ability or +1 to two (no score above 20)"

# Total XP needed to reach each level.
XP_THRESHOLDS = {1: 0, 2: 300, 3: 900, 4: 2700, 5: 6500}


def next_level_xp(level: int) -> int | None:
    return XP_THRESHOLDS.get(level + 1) if level < MAX_LEVEL else None


def can_level_up(character: Character) -> bool:
    needed = next_level_xp(character.level)
    return needed is not None and character.xp >= needed and character.status != "dead"


def level_up_choices(character: Character) -> dict:
    """What the next level lets the player pick."""
    rules, old = character.rules, character.level
    new = old + 1
    highest = max_spell_level(rules.caster, new)
    known = {*character.spells, *character.feat_spells}
    mine = [s for s in SPELLS.values() if rules.key in s.classes and s.key not in known]
    cantrips = [s.key for s in mine if s.level == 0]
    levelled = [s.key for s in mine if 0 < s.level <= highest]

    def gained(table: tuple[int, ...], options: list[str]) -> int:
        if not rules.caster:
            return 0
        return min(table[new - 1] - table[old - 1], len(options))

    return {
        "level": new,
        "ability_points": _ability_points(character, new),
        "cantrips": gained(rules.cantrips, cantrips),
        "spells": gained(rules.prepared, levelled),
        "cantrip_options": cantrips,
        "spell_options": levelled,
    }


def _ability_points(character: Character, new_level: int) -> int:
    """Points of Ability Score Improvement the next level brings (fewer only near 20)."""
    if new_level != ASI_LEVEL:
        return 0
    room = sum(max(0, ASI_MAX_SCORE - score) for score in character.abilities.values())
    return min(ASI_POINTS, room)


def _check_increases(character: Character, points: int, abilities: dict[str, int]) -> None:
    if not points:
        if abilities:
            raise RuleError("This level brings no Ability Score Improvement")
        return
    if (
        not 1 <= len(abilities) <= 2
        or any(a not in ABILITIES for a in abilities)
        or any(value not in (1, 2) for value in abilities.values())
        or (len(abilities) == 2 and set(abilities.values()) != {1})
        or sum(abilities.values()) != points
        or any(character.abilities[a] + v > ASI_MAX_SCORE for a, v in abilities.items())
    ):
        raise RuleError(ASI_HINT)


def level_up(
    character: Character, spells: list[str], abilities: dict[str, int] | None = None
) -> list[str]:
    """Advance one level, taking the fixed hit point value for the class.

    At 4th level the player also raises one ability by 2 or two by 1. A higher
    Constitution modifier raises the hit point maximum by 1 per level, retroactively.
    """
    if not can_level_up(character):
        raise RuleError(f"{character.name} does not have the experience to level up")
    choices = level_up_choices(character)
    cantrips = [s for s in spells if s in choices["cantrip_options"]]
    levelled = [s for s in spells if s in choices["spell_options"]]
    if (
        len(set(spells)) != len(spells)
        or len(cantrips) + len(levelled) != len(spells)
        or len(cantrips) != choices["cantrips"]
        or len(levelled) != choices["spells"]
    ):
        raise RuleError(
            f"Choose {choices['cantrips']} new cantrips and {choices['spells']} new spells"
        )

    abilities = abilities or {}
    _check_increases(character, choices["ability_points"], abilities)

    rules = character.rules
    subclass = character.subclass_rules
    extra = RACES[character.race].subraces[character.subrace].hp_per_level
    extra += subclass.hp_per_level if subclass else 0
    # What is worn lends hit points by level too, but is counted apart from what is gained.
    lent, natural = character.lent_hp, calculate_modifier("con", character.abilities["con"])
    gain = max(1, rules.hit_die // 2 + 1 + natural) + extra
    character.level += 1
    character.max_hp += gain
    if character.hp > 0:
        character.hp += gain
    character.hit_dice_remaining += 1
    old_slots = character.spell_slots
    character.spell_slots = {
        str(slot): SlotPool(
            max=count,
            used=min(count, old_slots[str(slot)].used) if str(slot) in old_slots else 0,
        )
        for slot, count in spell_slots(rules.caster, character.level).items()
    }
    character.spells = [*character.spells, *spells]
    if subclass:
        highest = max_spell_level(rules.caster, character.level)
        character.spells = [
            *character.spells,
            *(s for s in subclass.spells
              if s not in character.spells and SPELLS[s].level <= highest),
        ]
    raised = _raise_abilities(character, abilities)
    gain += raised["hp"]
    character.refit(lent)
    told = " and ".join(f"{ABILITY_NAMES[a]} to {character.abilities[a]}" for a in abilities)
    line = f"{character.name} reaches level {character.level} and gains {gain} HP"
    return [f"{line}, raising {told}" if told else line]


def _raise_abilities(character: Character, abilities: dict[str, int]) -> dict[str, int]:
    """Apply the increases; a better Constitution modifier adds 1 HP per level attained."""
    before = calculate_modifier("con", character.abilities["con"])
    scores = dict(character.abilities)
    for ability, amount in abilities.items():
        scores[ability] += amount
    character.abilities = scores
    extra = (calculate_modifier("con", scores["con"]) - before) * character.level
    if extra:
        character.max_hp += extra
        if character.hp > 0:
            character.hp += extra
    return {"hp": extra}
