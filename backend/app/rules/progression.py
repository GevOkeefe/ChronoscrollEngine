"""Experience points and level advancement (D&D Beyond free rules, levels 1-5)."""

from app.rules.character import Character, RuleError, SlotPool
from app.rules.data import MAX_LEVEL, max_spell_level, spell_slots
from app.rules.origins import RACES
from app.rules.spells import SPELLS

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
        "cantrips": gained(rules.cantrips, cantrips),
        "spells": gained(rules.prepared, levelled),
        "cantrip_options": cantrips,
        "spell_options": levelled,
    }


def level_up(character: Character, spells: list[str]) -> list[str]:
    """Advance one level, taking the fixed hit point value for the class."""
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

    rules = character.rules
    subclass = character.subclass_rules
    extra = RACES[character.race].subraces[character.subrace].hp_per_level
    extra += subclass.hp_per_level if subclass else 0
    gain = max(1, rules.hit_die // 2 + 1 + character.modifier("con")) + extra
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
    return [f"{character.name} reaches level {character.level} and gains {gain} HP"]
