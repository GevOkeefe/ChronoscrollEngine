"""Figures a character sheet shows that follow from the character's stored values."""

from app.rules import srd
from app.rules.character import Character
from app.rules.gear import NOTHING

_WEAPON_TRAINING = {
    "all": "Simple and martial weapons",
    "light": "Simple weapons and light martial weapons",
    "finesse_or_light": "Simple weapons, and martial weapons that are finesse or light",
    "none": "Simple weapons",
}


def _speed(character: Character) -> int:
    races = {r["index"]: r["speed"] for r in srd.load("Races")}
    speed = races.get(character.race.replace("_", "-"), 30)
    if character.class_name == "monk" and character.level >= 2:
        armored = any(i.worn and i.place in ("armor", "shield") for i in character.items)
        speed += 0 if armored else 10
    # Heavy armor slows those too weak for it, except dwarves.
    if character.race != "dwarf" and not character.worn.unslowed and any(
        i.worn and i.gear.strength > character.score("str") for i in character.items
    ):
        speed -= 10
    return speed


def _attacks(character: Character) -> list[dict]:
    """Each weapon carried, plus the unarmed strike, as the engine would roll it."""
    subclass = character.subclass_rules
    extra = subclass.damage_bonus if subclass else 0
    monk = character.class_name == "monk"
    weapons = [i for i in character.items if i.item_type == "weapon"]
    result = []
    for weapon in [*weapons, None]:
        armed, name = weapon is not None, weapon.name if weapon else "Unarmed strike"
        props = weapon.properties if weapon else None
        power = character.weapon_power(weapon) if weapon else NOTHING
        ability = "finesse" if power.finesse else (props or {}).get("ability", "str")
        ranged = ability == "dex"
        if ability == "finesse" or (monk and not armed):
            strong = character.modifier("str") > character.modifier("dex")
            ability = "str" if strong else "dex"
        modifier = character.modifier(ability)
        claws = not armed and character.worn.claws
        proficient = not armed or character.is_proficient(weapon, power)
        dice = props.get("damage", "1d6") if armed else (
            "1d8" if claws else "1d6" if monk else "1")
        added = modifier + extra + power.bonus + 2 * power.archer + claws
        if "raging" in character.effects and ability == "str" and not ranged:
            added += 2
        mastery = (props or {}).get("mastery")
        result.append({
            "name": name,
            "to_hit": modifier + power.bonus + claws + (character.proficiency_bonus if proficient else 0),
            "damage": f"{dice}{added:+d}" if added else dice,
            "ability": ability,
            "mastery": mastery if (props or {}).get("weapon") in character.masteries else "",
        })
    return result


def sheet_figures(character: Character) -> dict:
    rules = character.rules
    casting = None
    ability = rules.caster_ability if rules.caster else None
    if ability:
        casting = {
            "ability": ability, "save_dc": character.spell_dc(ability),
            "attack": character.spell_attack(ability),
        }
    return {
        "initiative": character.initiative,
        "speed": _speed(character),
        "passive_perception": 10 + character.skill_modifier("perception")
        + {"advantage": 5, "disadvantage": -5, "none": 0}[character.bent("perception")],
        "attacks": _attacks(character),
        "attacks_per_action": 2 if rules.extra_attack and character.level >= 5 else 1,
        "spellcasting": casting,
        "proficiencies": {
            "armor": [a.capitalize() for a in rules.armor],
            "weapons": _WEAPON_TRAINING[rules.martial],
            "saves": list(rules.saving_throws),
        },
    }
