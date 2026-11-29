"""Figures a character sheet shows that follow from the character's stored values."""

from app.rules import srd
from app.rules.character import Character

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
        armored = any("armor" in i.properties for i in character.items)
        speed += 0 if armored else 10
    return speed


def _attacks(character: Character) -> list[dict]:
    """Each weapon carried, plus the unarmed strike, as the engine would roll it."""
    subclass = character.subclass_rules
    extra = subclass.damage_bonus if subclass else 0
    monk = character.class_name == "monk"
    weapons = [(i.name, i.properties) for i in character.items if i.item_type == "weapon"]
    result = []
    for name, props in [*weapons, ("Unarmed strike", None)]:
        armed = props is not None
        ability = (props or {}).get("ability", "str")
        ranged = ability == "dex"
        if ability == "finesse" or (monk and not armed):
            strong = character.modifier("str") > character.modifier("dex")
            ability = "str" if strong else "dex"
        modifier = character.modifier(ability)
        proficient = not armed or character.rules.is_proficient(props)
        dice = props.get("damage", "1d6") if armed else ("1d6" if monk else "1")
        added = modifier + extra
        if "raging" in character.effects and ability == "str" and not ranged:
            added += 2
        mastery = (props or {}).get("mastery")
        result.append({
            "name": name,
            "to_hit": modifier + (character.proficiency_bonus if proficient else 0),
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
        modifier = character.modifier(ability)
        casting = {
            "ability": ability,
            "save_dc": 8 + character.proficiency_bonus + modifier,
            "attack": character.proficiency_bonus + modifier,
        }
    alert = character.proficiency_bonus if character.feat == "alert" else 0
    return {
        "initiative": character.modifier("dex") + alert,
        "speed": _speed(character),
        "passive_perception": 10 + character.skill_modifier("perception"),
        "attacks": _attacks(character),
        "attacks_per_action": 2 if rules.extra_attack and character.level >= 5 else 1,
        "spellcasting": casting,
        "proficiencies": {
            "armor": [a.capitalize() for a in rules.armor],
            "weapons": _WEAPON_TRAINING[rules.martial],
            "saves": list(rules.saving_throws),
        },
    }
