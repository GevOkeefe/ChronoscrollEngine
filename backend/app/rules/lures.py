"""Creatures that charm, sing, kiss or stare to death, and those that change their shape.

Read once from the wording of the SRD data, like `powers.py`. Wording that is not understood
gives nothing. What a hit does besides (a vampire's grip and bite) is read in `riders.py`.
"""

import re
from dataclasses import dataclass

_CHARM = re.compile(
    r"DC (\d+) Wisdom saving throw(?: against this magic)? or be (?:magically )?charmed\b")
_KISS = re.compile(
    r"kisses a creature charmed by it .*?DC (\d+) Constitution saving throw.*?"
    r"taking \d+ \(([^)]+)\) (\w+) damage on a failed save, or half")
_GLARE = re.compile(r"one frightened creature .*?DC (\d+) (\w+) saving throw.*?"
                    r"drop to 0 hit points")
_RAISES = re.compile(r"dead for no longer than 1 minute .*?rises as an? (\w+)", re.DOTALL)
HUMAN, HYBRID = "-human", "-hybrid"


@dataclass(frozen=True)
class Lure:
    """One such power: its saving throw, and what it does to those who fail."""

    name: str
    ability: str
    dc: int
    dice: str = ""  # a kiss
    damage_type: str = ""
    seen: bool = False  # it does nothing to the blind
    song: bool = False  # heard by several, who can do nothing else
    willing: bool = False  # whoever it charms lets themselves be bitten


@dataclass(frozen=True)
class Lures:
    charm: Lure | None = None
    kiss: Lure | None = None
    glare: Lure | None = None


def read_lures(record: dict) -> Lures:
    charm = kiss = glare = None
    for action in record.get("actions", []):
        name, text = action["name"], action.get("desc", "")
        if action.get("usage"):  # an aboleth's: more than the game can play
            continue
        if found := _CHARM.search(text):
            charm = Lure(
                name, "wis", int(found[1]), seen="target can see" in text,
                song="until the song ends" in text, willing="willing target for" in text,
            )
        elif found := _KISS.search(text):
            kiss = Lure(name, "con", int(found[1]), dice=found[2].replace(" ", ""),
                        damage_type=found[3])
        elif found := _GLARE.search(text):
            glare = Lure(name, found[2][:3].lower(), int(found[1]), seen=True)
    return Lures(charm, kiss, glare)


def read_raising(record: dict) -> tuple[str, str] | None:
    """A wraith's way with the dead: the action, and what rises."""
    for action in record.get("actions", []):
        if found := _RAISES.search(action.get("desc", "")):
            return action["name"], found[1]
    return None


def read_shapes(record: dict) -> tuple[str, str]:
    """The form a lycanthrope fights in once it is hurt, and the one it dies in. Both are
    records of their own. The hybrid is its strongest form, so nothing changes to another."""
    key = record["index"]
    texts = [a["desc"] for a in record.get("special_abilities", []) if a["name"] == "Shapechanger"]
    if not texts or "-humanoid hybrid" not in texts[0]:
        return "", ""
    kind = key.rpartition("-")[0]
    return (kind + HYBRID, "") if key.endswith(HUMAN) else ("", kind + HUMAN)
