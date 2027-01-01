"""Figures a character sheet shows that follow from the character's stored values."""

from app.rules import srd
from app.rules.blows import blow, strikes_per_action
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
        armored = any(i.worn and i.place in ("armor", "shield") for i in character.items)
        speed += 0 if armored else 10
    if character.has("fast_movement") and not any(
        i.worn and i.properties.get("armor") == "heavy" for i in character.items
    ):
        speed += 10
    # Heavy armor slows those too weak for it, except dwarves.
    if character.race != "dwarf" and not character.worn.unslowed and any(
        i.worn and i.gear.strength > character.score("str") for i in character.items
    ):
        speed -= 10
    return speed // 2 if character.exhaustion >= 2 else speed


def _attacks(character: Character) -> list[dict]:
    """Each weapon carried, plus the unarmed strike, as the engine would roll it."""
    weapons = [i for i in character.items if i.item_type == "weapon"]
    result = []
    for weapon in [*weapons, None]:
        strike = blow(character, weapon)
        added = strike.modifier + strike.bonus
        result.append({
            "name": strike.name,
            "to_hit": strike.to_hit,
            "damage": f"{strike.dice}{added:+d}" if added else strike.dice,
            "ability": strike.ability,
            "mastery": strike.mastery,
            "strikes": strikes_per_action(character, weapon),
        })
    return result


def passive_perception(character: Character) -> int:
    return 10 + character.skill_modifier("perception") + {
        "advantage": 5, "disadvantage": -5, "none": 0}[character.bent("perception")]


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
        "passive_perception": passive_perception(character),
        "attacks": _attacks(character),
        "attacks_per_action": 2 if rules.extra_attack and character.level >= 5 else 1,
        "spellcasting": casting,
        "proficiencies": {
            "armor": [a.capitalize() for a in character.armor_training],
            "weapons": _WEAPON_TRAINING[rules.martial],
            "saves": list(rules.saving_throws),
        },
    }
