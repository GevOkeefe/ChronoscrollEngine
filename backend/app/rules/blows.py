"""One blow with a weapon or a fist: everything about it that is known before the dice.

The engine rolls it and the sheet shows it, so that both say the same.
"""

from dataclasses import dataclass

from app.rules.character import Character, Item
from app.rules.equipment import weapon_traits
from app.rules.gear import NOTHING, Power
from app.rules.lures import BEASTS

MONK_DIE = "1d6"
LIVING_STAFFS = ("club", "quarterstaff")  # what Shillelagh works on


@dataclass(frozen=True)
class Blow:
    name: str
    ability: str
    dice: str
    modifier: int  # of the ability, added to the damage
    bonus: int  # anything else added to the damage
    to_hit: int
    ranged: bool
    agile: bool  # finesse or ranged: fit for a Sneak Attack
    mastery: str
    power: Power
    claws: int
    rerolls: bool  # Great Weapon Fighting
    monk: bool  # it brings a monk's extra unarmed strike
    pact: bool  # a pact weapon
    kind: str = ""  # of its damage, without a weapon


def _held_in_two_hands(character: Character, traits: frozenset[str]) -> bool:
    shield = any(i.worn and i.place == "shield" for i in character.items)
    return "two-handed" in traits or "versatile" in traits and not shield


def blow(character: Character, weapon: Item | None) -> Blow:
    props = weapon.properties if weapon else {}
    power = character.weapon_power(weapon) if weapon else NOTHING
    traits = weapon_traits(str(props.get("weapon", "")))
    claws = 0 if weapon else character.worn.claws  # of a Demon Armor
    ranged = props.get("ability") == "dex"
    beast = None if weapon else BEASTS.get(character.effects.get("beast", ""))
    living = "staff" in character.effects and props.get("weapon") in LIVING_STAFFS
    ability = "finesse" if power.finesse else props.get("ability", "str")
    agile = ability in ("finesse", "dex")
    bare = not any(i.worn and i.place in ("armor", "shield") for i in character.items)
    monk = character.has("martial_arts") and bare and (weapon is None or "monk" in traits)
    dice = props.get("damage", MONK_DIE) if weapon else (
        "1d8" if claws else MONK_DIE if character.class_name == "monk" else "1")
    if monk and dice == "1d4":
        dice = MONK_DIE
    if beast:
        dice = beast.dice
        if beast.nimble and character.modifier("dex") > character.modifier("str"):
            ability = "dex"
    if living:  # Shillelagh
        dice = "1d8"
    if ability == "finesse" or monk or weapon is None and character.class_name == "monk":
        ability = "dex" if character.modifier("dex") >= character.modifier("str") else "str"
    magic = character.rules.caster_ability
    if living and magic and character.modifier(magic) > character.modifier(ability):
        ability = magic
    modifier = character.modifier(ability)
    proficient = weapon is None or character.is_proficient(weapon, power)
    mastery = props.get("mastery", "") if props.get("weapon") in character.masteries else ""
    to_hit = modifier + power.bonus + claws
    to_hit += character.proficiency_bonus if proficient else 0
    bonus = character.subclass_bonus("damage_bonus") + power.bonus + 2 * power.archer + claws
    melee = weapon is not None and not ranged
    if weapon:
        to_hit += int(character.effects.get("sacred", 0))
    if ranged and character.chose("style", "archery"):
        to_hit += 2
    if (
        melee and character.chose("style", "dueling") and "two-handed" not in traits
        and mastery != "nick"  # that one has a second weapon in the other hand
    ):
        bonus += 2
    if "raging" in character.effects and ability == "str" and not ranged:
        bonus += 2
    return Blow(
        name=weapon.name if weapon else beast.attack if beast else "Unarmed strike",
        ability=ability, dice=dice,
        modifier=modifier, bonus=bonus, to_hit=to_hit, ranged=ranged, agile=agile,
        mastery=mastery, power=power, claws=claws, monk=monk,
        rerolls=melee and character.chose("style", "great_weapon")
        and _held_in_two_hands(character, traits),
        pact=melee and character.chose("boon", "blade"),
        kind="" if weapon else beast.kind if beast else "slashing" if claws else "bludgeoning",
    )


def is_light(weapon: Item | None) -> bool:
    """A light weapon for hand to hand fighting."""
    return weapon is not None and weapon.item_type == "weapon" and (
        "light" in weapon_traits(str(weapon.properties.get("weapon", "")))
        and weapon.properties.get("ability") != "dex"
    )


def second_weapon(character: Character, first: Item | None = None) -> Item | None:
    """A light weapon for the other hand besides the first (any light one, if not given)."""
    if any(i.worn and i.place == "shield" for i in character.items):
        return None
    light = [i for i in character.items if is_light(i)]
    first = first or next(iter(light), None)
    if not is_light(first):
        return None
    others = [i for i in light if i.id != first.id or i.quantity > 1]
    return max(others, key=lambda i: blow(character, i).dice[-1], default=None)


def strikes_per_action(character: Character, weapon: Item | None) -> int:
    """How many strikes one Attack action gives, before a monk's fist or a second weapon."""
    if weapon is None and (beast := BEASTS.get(character.effects.get("beast", ""))):
        fighter = character.rules.extra_attack and character.level >= 5
        return max(beast.strikes, 2 if fighter else 1)
    if character.rules.extra_attack and character.level >= 5:
        return 2
    thirsty = character.chose("invocations", "thirsting_blade")
    return 2 if thirsty and weapon and blow(character, weapon).pact else 1
