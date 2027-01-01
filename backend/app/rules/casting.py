"""Which spells a creature can cast, read from its own SRD entry.

Only spells the engine can resolve are kept. The rest stay in the creature's text, for the
Dungeon Master to use in the story.
"""

from dataclasses import dataclass

from app.rules.spells import SPELLS
from app.rules.srd import key_for

DAMAGE_KINDS = ("attack", "save", "auto")
# Spells that last, in the order a creature reaches for them.
HINDERS = (
    "hold_person", "sleep", "entangle", "faerie_fire", "blindness_deafness",
    "ray_of_enfeeblement",
)
WARDS = ("bless", "shield_of_faith", "greater_invisibility", "blur", "mirror_image")
_CASTABLE = {"cure_wounds", "shield", "counterspell", *HINDERS, *WARDS}


@dataclass(frozen=True)
class Known:
    spell: str
    level: int
    # Castings a day; 0 is at will. None: it takes a spell slot.
    a_day: int | None


@dataclass(frozen=True)
class Casting:
    dc: int
    to_hit: int
    modifier: int  # of its spellcasting ability, for healing
    level: int  # its caster level, for cantrips
    slots: tuple[tuple[int, int], ...]  # (spell level, how many), lowest first
    spells: tuple[Known, ...]

    def knows(self, spell: str) -> Known | None:
        return next((k for k in self.spells if k.spell == spell), None)


def castable(key: str) -> bool:
    return key in SPELLS and (key in _CASTABLE or SPELLS[key].kind in DAMAGE_KINDS)


def read_casting(record: dict) -> Casting | None:
    """The first spellcasting trait of a creature, or None without a usable spell."""
    block = next((
        a["spellcasting"] for a in record.get("special_abilities", []) if "spellcasting" in a
    ), None)
    if block is None or not block.get("dc"):
        return None
    known = []
    for entry in block["spells"]:
        key, usage = key_for(entry["name"]), entry.get("usage")
        if not castable(key):
            continue
        a_day = None
        if usage:
            a_day = usage.get("times", 0) if usage["type"] == "per day" else 0
        elif not entry["level"]:
            a_day = 0
        known.append(Known(key, SPELLS[key].level, a_day))
    if not known:
        return None
    full = {
        "int": "intelligence", "wis": "wisdom", "cha": "charisma",
    }[block["ability"]["index"]]
    return Casting(
        dc=block["dc"],
        to_hit=block.get("modifier") or block["dc"] - 8,
        modifier=(record[full] - 10) // 2,
        level=block.get("level") or 1,
        slots=tuple(sorted(
            (int(level), count) for level, count in (block.get("slots") or {}).items() if count
        )),
        spells=tuple(known),
    )
