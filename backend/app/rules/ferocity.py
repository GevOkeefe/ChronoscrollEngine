"""Charges, and creatures that burst when they die. Read once from the wording of the SRD data,
like `riders.py`; wording that is not understood gives nothing.
"""

import re
from dataclasses import dataclass

from app.rules.powers import Power, read_entry

_RUSHES = ("Charge", "Trampling Charge", "Pounce")
_BURSTS = ("Death Burst", "Death Throes")
_WEAPON = re.compile(r"hits it with (?:an?|its) (\w+)")
_EXTRA = re.compile(r"takes an extra \d+ \((\d+d\d+)\) (?:(\w+) )?damage")
_FALL = re.compile(r"DC (\d+) Strength saving throw or be (?:pushed up to \d+ \w+\.? away and )?"
                   r"knocked prone")
_FOLLOW = re.compile(r"can make (?:one|another) (?:attack with its )?(\w+)")
_BLAST = re.compile(r"DC (\d+) (\w+) saving throw(?:,| or) tak(?:e|ing) \d+ \((\d+d\d+)\) (\w+)")
_FEET = re.compile(r"within (\d+) f")
WIDE = 30  # feet; a burst so large catches the whole party


@dataclass(frozen=True)
class Charge:
    """What the turn brings in which a creature closes in. Weapons are named as in the text."""

    name: str  # charge | pounce
    weapon: str
    extra: tuple[str, str] | None  # dice and damage type ("": that of the weapon)
    dc: int  # a Strength save, or knocked prone; 0: no save
    follow: str  # the weapon for one more attack on someone prone


@dataclass(frozen=True)
class Burst:
    name: str
    wide: bool
    dc: int = 0
    ability: str = ""
    dice: str = ""
    kind: str = ""
    half: bool = False
    power: Power | None = None  # a condition instead of damage


def same_weapon(name: str, other: str) -> bool:
    """Whether two names mean one weapon: "its tusks" is the attack "Tusk"."""
    return name.lower().rstrip("s") == other.split(" (")[0].lower().rstrip("s")


def _entry(record: dict, names: tuple[str, ...]) -> dict | None:
    return next((
        a for a in record.get("special_abilities", []) if a["name"].split(" (")[0] in names
    ), None)


def read_charge(record: dict) -> Charge | None:
    entry = _entry(record, _RUSHES)
    weapon = _WEAPON.search(entry["desc"]) if entry else None
    if weapon is None:
        return None
    extra, fall, follow = (p.search(entry["desc"]) for p in (_EXTRA, _FALL, _FOLLOW))
    return Charge(
        name="pounce" if entry["name"] == "Pounce" else "charge", weapon=weapon[1],
        extra=(extra[1], extra[2] or "") if extra else None,
        dc=int(fall[1]) if fall else 0, follow=follow[1] if follow else "",
    )


def read_burst(record: dict) -> Burst | None:
    entry = _entry(record, _BURSTS)
    if entry is None:
        return None
    text = entry["desc"]
    wide = int(_FEET.search(text)[1]) >= WIDE
    if blast := _BLAST.search(text):
        return Burst(entry["name"], wide, int(blast[1]), blast[2][:3].lower(), blast[3],
                     blast[4], half="half as much" in text)
    power = read_entry(entry, free=True)
    return Burst(entry["name"], wide, power=power) if power else None
