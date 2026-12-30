"""What a creature's hit does beyond its damage, and the traits that sway a fight.

Both are read from the wording of the SRD data, once, when it is loaded. Wording that is
not fully understood (curses, diseases, wounds that bleed) gives nothing, never a guess.
"""

import re
from dataclasses import dataclass
from typing import Literal

DAMAGE_TYPES = (
    "acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic",
    "piercing", "poison", "psychic", "radiant", "slashing", "thunder",
)
Lasts = Literal["fight", "hour", "day"]  # until the fight, any rest or a long rest is over

_SAVE = re.compile(r"DC (\d+) (\w+) saving throw(?! against)")
_DAMAGE = re.compile(r"(?:taking|or take) \d+ \(([^)]+)\) (\w+) damage")
_AILMENT = re.compile(r"(?:or be|and become) (poisoned|paralyzed) for (\d+) (minute|hour)")
_GRAPPLE = re.compile(r"is grappled \(escape DC (\d+)\)")
_RESTRAINED = re.compile(r"(?:target|creature) is restrained|\) and restrained")
_SPARES = re.compile(r"other than an? ([a-z ]+?), it must")


@dataclass(frozen=True)
class Rider:
    """An extra effect of a hit: a saving throw to avoid it, or a grip to break."""

    ability: str = ""  # the saving throw; none for a grapple
    dc: int = 0
    damage: tuple[str, str] | None = None  # (dice, damage type) on a failed save
    half_on_save: bool = False
    stable: bool = False  # this damage leaves its victim at 0 HP stable, not dying
    conditions: tuple[str, ...] = ()
    saves_again: bool = False  # at the end of each of its victim's turns
    escape_dc: int = 0
    lasts: Lasts = "fight"
    spares: tuple[str, ...] = ()  # races and kinds of creature it does nothing to


@dataclass(frozen=True)
class Traits:
    pack_tactics: bool = False
    martial_advantage: str = ""  # dice added to a hit while an ally is near
    undead_fortitude: bool = False
    relentless: int = 0  # a blow of at most this much leaves it at 1 HP, once
    regeneration: int = 0
    regeneration_stopped_by: frozenset[str] = frozenset()
    magic_resistance: bool = False


def read_rider(text: str) -> Rider | None:
    """The extra effect in an attack's description, if it is one the game plays."""
    _, found, hit = text.partition("Hit:")
    if not found:
        return None
    if grapple := _GRAPPLE.search(hit):
        held = ("grappled", "restrained") if _RESTRAINED.search(hit) else ("grappled",)
        return Rider(escape_dc=int(grapple[1]), conditions=held)
    save = _SAVE.search(hit)
    if save is None:
        return None
    rest = hit[save.end():]
    damage, ailment = _DAMAGE.search(rest), _AILMENT.search(rest)
    conditions: tuple[str, ...] = ()
    lasts: Lasts = "fight"
    if ailment:
        conditions = (ailment[1],)
        if ailment[3] == "hour":
            lasts = "day" if int(ailment[2]) > 8 else "hour"
    elif "or be knocked prone" in rest:
        conditions = ("prone",)
    if not damage and not conditions:
        return None
    spared = _SPARES.search(hit)
    return Rider(
        ability=save[2][:3].lower(), dc=int(save[1]),
        damage=(damage[1].replace(" ", ""), damage[2]) if damage else None,
        half_on_save="half as much damage on a successful" in rest,
        stable="target is stable" in rest,
        conditions=conditions,
        saves_again=bool(ailment) and "repeat the saving throw at the end of each" in rest,
        lasts=lasts,
        spares=tuple(re.split(r" or (?:an? )?", spared[1])) if spared else (),
    )


def read_traits(record: dict) -> Traits:
    texts = {a["name"].split(" (")[0]: a["desc"] for a in record.get("special_abilities", [])}

    def number(name: str, pattern: str) -> int:
        found = re.search(pattern, texts.get(name, ""))
        return int(found[1]) if found else 0

    extra = re.search(r"extra \d+ \((\d+d\d+)\)", texts.get("Martial Advantage", ""))
    stopped = re.search(r"If the \w+ takes ([^,]+),", texts.get("Regeneration", ""))
    return Traits(
        pack_tactics="Pack Tactics" in texts,
        martial_advantage=extra[1] if extra else "",
        undead_fortitude="Undead Fortitude" in texts,
        relentless=number("Relentless", r"takes (\d+) damage or less"),
        regeneration=number("Regeneration", r"regains (\d+) hit points"),
        regeneration_stopped_by=frozenset(
            kind for kind in DAMAGE_TYPES if stopped and kind in stopped[1]
        ),
        magic_resistance="Magic Resistance" in texts,
    )
