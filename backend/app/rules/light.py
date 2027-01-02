"""Who carries a light, who sees without one, and whom the sun hurts. Pure rules.

A creature that cannot see in the dark has a light of its own: it would hardly live there.
"""

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # characters know monsters, and monsters are read with this
    from app.rules.character import Character

# As `place.light`: by day, under lamps or the moon, or neither.
LIGHTS = ("sun", "lit", "dark")
SEE_IN_DARK = frozenset({"dwarf", "elf", "gnome", "half_elf", "half_orc", "tiefling"})
LIGHT_SPELLS = frozenset({"light", "dancing_lights", "produce_flame"})
# An Explorer's Pack holds ten torches, a Burglar's Pack a lantern, others candles or a lamp.
# Some weapons shine too.
_SHINES = re.compile(
    r"\b(?:torch(?:es)?|lanterns?|lamps?|candles?|driftglobe|flame tongue|sun blade|"
    r"mace of disruption|gem of brightness|"
    r"(?:explorer|dungeoneer|burglar|priest|diplomat|entertainer)['’]?s pack)\b(?! oil)",
    re.IGNORECASE)
_SENSES = ("darkvision", "blindsight", "truesight", "tremorsense")
_SHUNS = re.compile(r"While in sunlight, the .+ has disadvantage on attack rolls")


def sees_in_dark(character: "Character") -> bool:
    return (
        character.race in SEE_IN_DARK or character.worn.darkvision
        or character.chose("invocations", "devils_sight")
    )


def has_light(character: "Character") -> bool:
    """Something that shines, or a cantrip that does. Torches are not counted."""
    return bool(LIGHT_SPELLS & {*character.spells, *character.feat_spells}) or any(
        _SHINES.search(i.name) for i in character.items)


def creature_sees_in_dark(record: dict) -> bool:
    return any(sense in record["senses"] for sense in _SENSES)


def creature_pierces(record: dict) -> frozenset[str]:
    """What does not blind this creature: magical darkness ("dark") or fog ("mist")."""
    senses = record["senses"]
    if "blindsight" in senses or "tremorsense" in senses:
        return frozenset({"dark", "mist"})
    devilish = any(a["name"] == "Devil's Sight" for a in record.get("special_abilities", []))
    return frozenset({"dark"}) if "truesight" in senses or devilish else frozenset()


def shuns_sun(record: dict) -> bool:
    return any(_SHUNS.search(a["desc"]) for a in record.get("special_abilities", []))
