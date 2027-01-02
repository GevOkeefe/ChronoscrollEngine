"""Limited class resources (levels 1-5) and the abilities that spend them.

Counts follow the 2014 SRD class tables; several effects are simplified (see docs/guide).
"""

from dataclasses import asdict, dataclass

from app.rules.blows import second_weapon
from app.rules.character import Character
from app.rules.features import DAILY

SLOT_COST = {1: 2, 2: 3, 3: 5}  # sorcery points to recover a spell slot


@dataclass(frozen=True)
class Resource:
    key: str
    name: str
    class_name: str
    level: int  # the level it is gained at
    recharge: str  # short | long
    points: bool = False  # shown as a number rather than single uses
    subclass: str = ""
    invocation: str = ""  # the warlock's choice that brings it


@dataclass(frozen=True)
class Ability:
    key: str
    name: str
    resource: str  # "": nothing is used up
    action: str  # action | bonus | free
    description: str
    target: str = ""  # "" | ally | enemy
    needs_slot: bool = False
    needs_amount: bool = False
    fight_only: bool = False
    feature: str = ""  # the class feature it needs, see `features.py`


RESOURCES = {r.key: r for r in (
    Resource("rage", "Rage", "barbarian", 1, "long"),
    Resource("inspiration", "Bardic Inspiration", "bard", 1, "long"),
    Resource("channel", "Channel Divinity", "cleric", 2, "short"),
    Resource("wild_shape", "Wild Shape", "druid", 2, "short"),
    Resource("second_wind", "Second Wind", "fighter", 1, "short"),
    Resource("action_surge", "Action Surge", "fighter", 2, "short"),
    Resource("ki", "Ki points", "monk", 2, "short", points=True),
    Resource("lay_on_hands", "Lay on Hands", "paladin", 1, "long", points=True),
    Resource("oath", "Channel Divinity", "paladin", 3, "short", subclass="devotion"),
    Resource("natural_recovery", "Natural Recovery", "druid", 2, "long", subclass="land"),
    Resource("sorcery", "Sorcery points", "sorcerer", 2, "long", points=True),
    Resource("arcane_recovery", "Arcane Recovery", "wizard", 1, "long"),
    *(Resource(key, key.replace("_", " ").title().replace(" Of ", " of ").replace(" The ", " the "),
               "warlock", 2, "long", invocation=key) for key in DAILY),
)}

ABILITIES = {a.key: a for a in (
    Ability("rage", "Rage", "rage", "bonus",
            "Until the fight ends: +2 damage with Strength melee attacks, advantage on "
            "Strength checks and saves, and half damage from bludgeoning, piercing and "
            "slashing. No spells while it lasts.", fight_only=True),
    # For others it is a part of the attack; before a frenzy it must be said first.
    Ability("reckless", "Reckless Attack", "", "free",
            "Before a Frenzy strike: advantage on your Strength attacks this turn, and on "
            "attacks against you until your next.", fight_only=True, feature="frenzy"),
    Ability("frenzy", "Frenzy", "", "bonus",
            "In a rage, from the turn after it began: one more melee attack. You are "
            "exhausted when the fight is over.", target="enemy", fight_only=True,
            feature="frenzy"),
    Ability("inspire", "Bardic Inspiration", "inspiration", "bonus",
            "An ally adds a die to their next check, save or attack roll.", target="ally"),
    Ability("turn_undead", "Turn Undead", "channel", "action",
            "Undead that fail a Wisdom save lose their next turn. From level 5 weak ones are "
            "destroyed.", fight_only=True),
    Ability("preserve_life", "Preserve Life", "channel", "action",
            "Share out five times your level in hit points among the badly hurt, up to half "
            "of each one's maximum.", feature="preserve_life"),
    Ability("sacred_weapon", "Sacred Weapon", "oath", "action",
            "Until the fight ends, your weapon attacks add your Charisma modifier to hit and "
            "are magical.", fight_only=True, feature="sacred_weapon"),
    Ability("turn_unholy", "Turn the Unholy", "oath", "action",
            "Fiends and undead that fail a Wisdom save lose their next turn.", fight_only=True,
            feature="turn_unholy"),
    Ability("wild_shape", "Wild Shape", "wild_shape", "action",
            "Take a beast's resilience: temporary HP equal to four times your level."),
    Ability("off_hand", "Off-hand attack", "", "bonus",
            "After an attack with a light weapon: one strike with the other. Your ability "
            "modifier adds to its damage only with the Two-Weapon Fighting style.",
            target="enemy", fight_only=True),
    Ability("second_wind", "Second Wind", "second_wind", "bonus",
            "Regain 1d10 + your level in hit points."),
    Ability("action_surge", "Action Surge", "action_surge", "free",
            "Take one more action this turn.", fight_only=True),
    Ability("flurry", "Flurry of Blows", "ki", "bonus",
            "Spend 1 ki: two unarmed strikes.", target="enemy", fight_only=True),
    Ability("patient_defense", "Patient Defense", "ki", "bonus",
            "Spend 1 ki: attacks against you have disadvantage until your next turn.",
            fight_only=True),
    Ability("hide", "Hide", "", "bonus",
            "Stealth against the enemies' passive Perception: your next attack before your "
            "next turn has advantage, and attacks against you disadvantage.",
            fight_only=True, feature="hide"),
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
    Ability("natural_recovery", "Natural Recovery", "natural_recovery", "free",
            "Outside a fight, recover used slots adding up to half your level "
            "(rounded up)."),
)}


def maximum(character: Character, key: str) -> int:
    resource, level = RESOURCES[key], character.level
    if (
        character.class_name != resource.class_name or level < resource.level
        or resource.subclass not in ("", character.subclass)
        or resource.invocation and not character.chose("invocations", resource.invocation)
    ):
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


def daily_spells(character: Character) -> list[str]:
    """Spells an invocation still lets the character cast today."""
    return [spell for key, spell in DAILY.items() if remaining(character, key)]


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


def can_use(character: Character, ability: Ability) -> bool:
    """Whether the character has this ability at all, spent or not."""
    if ability.key == "off_hand":
        return second_weapon(character) is not None
    return (
        (not ability.feature or character.has(ability.feature))
        and (not ability.resource or maximum(character, ability.resource) > 0)
    )


def spend(character: Character, key: str, amount: int = 1) -> None:
    used = character.resources_used.get(key, 0) + amount
    character.resources_used = {**character.resources_used, key: max(0, used)}


def ability_view(character: Character) -> list[dict]:
    return [asdict(a) for a in ABILITIES.values() if can_use(character, a)]
