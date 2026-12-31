"""Limited class resources (levels 1-5) and the abilities that spend them.

Counts follow the 2014 SRD class tables; several effects are simplified (see README).
"""

from dataclasses import asdict, dataclass

from app.rules.character import Character

SLOT_COST = {1: 2, 2: 3, 3: 5}  # sorcery points to recover a spell slot


@dataclass(frozen=True)
class Resource:
    key: str
    name: str
    class_name: str
    level: int  # the level it is gained at
    recharge: str  # short | long
    points: bool = False  # shown as a number rather than single uses


@dataclass(frozen=True)
class Ability:
    key: str
    name: str
    resource: str
    action: str  # action | bonus | free
    description: str
    target: str = ""  # "" | ally | enemy
    needs_slot: bool = False
    needs_amount: bool = False
    fight_only: bool = False


RESOURCES = {r.key: r for r in (
    Resource("rage", "Rage", "barbarian", 1, "long"),
    Resource("inspiration", "Bardic Inspiration", "bard", 1, "long"),
    Resource("channel", "Channel Divinity", "cleric", 2, "short"),
    Resource("wild_shape", "Wild Shape", "druid", 2, "short"),
    Resource("second_wind", "Second Wind", "fighter", 1, "short"),
    Resource("action_surge", "Action Surge", "fighter", 2, "short"),
    Resource("ki", "Ki points", "monk", 2, "short", points=True),
    Resource("lay_on_hands", "Lay on Hands", "paladin", 1, "long", points=True),
    Resource("sorcery", "Sorcery points", "sorcerer", 2, "long", points=True),
    Resource("arcane_recovery", "Arcane Recovery", "wizard", 1, "long"),
)}

ABILITIES = {a.key: a for a in (
    Ability("rage", "Rage", "rage", "bonus",
            "Until the fight ends: +2 damage with Strength melee attacks, and half "
            "damage from bludgeoning, piercing and slashing.", fight_only=True),
    Ability("inspire", "Bardic Inspiration", "inspiration", "bonus",
            "An ally adds a die to their next check, save or attack roll.", target="ally"),
    Ability("turn_undead", "Turn Undead", "channel", "action",
            "Undead that fail a Wisdom save lose their next turn.", fight_only=True),
    Ability("wild_shape", "Wild Shape", "wild_shape", "action",
            "Take a beast's resilience: temporary HP equal to four times your level."),
    Ability("second_wind", "Second Wind", "second_wind", "bonus",
            "Regain 1d10 + your level in hit points."),
    Ability("action_surge", "Action Surge", "action_surge", "free",
            "Take one more action this turn.", fight_only=True),
    Ability("flurry", "Flurry of Blows", "ki", "bonus",
            "Spend 1 ki: two unarmed strikes.", target="enemy", fight_only=True),
    Ability("patient_defense", "Patient Defense", "ki", "bonus",
            "Spend 1 ki: attacks against you have disadvantage until your next turn.",
            fight_only=True),
    Ability("lay_on_hands", "Lay on Hands", "lay_on_hands", "action",
            "Heal someone by any amount left in your pool, or spend 5 to end a "
            "disease or poison.", target="ally",
            needs_amount=True),
    Ability("create_slot", "Recover a spell slot", "sorcery", "bonus",
            "Spend sorcery points to recover a used slot (level 1: 2, 2: 3, 3: 5).",
            needs_slot=True),
    Ability("convert_slot", "Turn a slot into points", "sorcery", "bonus",
            "Give up a spell slot for sorcery points equal to its level.",
            needs_slot=True),
    Ability("arcane_recovery", "Arcane Recovery", "arcane_recovery", "free",
            "Outside a fight, recover used slots adding up to half your level "
            "(rounded up)."),
)}


def maximum(character: Character, key: str) -> int:
    resource, level = RESOURCES[key], character.level
    if character.class_name != resource.class_name or level < resource.level:
        return 0
    if key == "rage":
        return 2 if level < 3 else 3
    if key == "inspiration":
        return max(1, character.modifier("cha"))
    if key == "wild_shape":
        return 2
    if key in ("ki", "sorcery"):
        return level
    if key == "lay_on_hands":
        return 5 * level
    return 1


def remaining(character: Character, key: str) -> int:
    return max(0, maximum(character, key) - character.resources_used.get(key, 0))


def recharges_on(character: Character, key: str) -> str:
    # From level 5 a bard's inspiration also returns on a short rest.
    if key == "inspiration" and character.level >= 5:
        return "short"
    return RESOURCES[key].recharge


def resource_view(character: Character) -> list[dict]:
    return [
        {
            "key": key, "name": resource.name, "max": maximum(character, key),
            "left": remaining(character, key), "points": resource.points,
            "recharge": recharges_on(character, key),
        }
        for key, resource in RESOURCES.items() if maximum(character, key)
    ]


def ability_view(character: Character) -> list[dict]:
    return [asdict(a) for a in ABILITIES.values() if maximum(character, a.resource)]
