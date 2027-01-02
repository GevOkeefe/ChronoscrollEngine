"""Powers that frighten, blind or stun without an attack: a mummy's glare, a ghost's visage.

Read once from the wording of the SRD data, like `riders.py`. Only the powers named here are
played, and wording that is not understood gives nothing.
"""

import re
from dataclasses import dataclass

NAMES = (
    "dreadful glare", "horrifying visage", "scare", "horrific appearance", "stench",
    "blinding breath", "blinding spittle", "stunning screech",
)
_SAVE = re.compile(r"DC (\d+) (\w+) saving throw")
_CONDITION = re.compile(r"\b(frightened|blinded|poisoned|stunned)\b (?:for 1 minute|until the)")
_WORSE = re.compile(r"fails the saving throw by 5 or more, it is also (\w+)")
# "Each creature in that area", but not "each creature within 5 feet of the flash".
_CROWD = re.compile(r"\b(?:[Ee]ach|Any) (?:non-undead )?(?:creature|humanoid)(?! within 5 |"
                    r" that starts its turn within (?:5|10) )")
# How many times its turn begins or ends before the power lets go. It is used in the middle
# of a turn, so the end of its next turn is the third time.
_UNTIL = ((re.compile(r"until the end of the [\w ]+'s next turn"), 3),
          (re.compile(r"until the start of its next turn"), 2))


@dataclass(frozen=True)
class Power:
    name: str
    dc: int
    ability: str  # the saving throw
    condition: str
    worse: str = ""  # a further condition for whoever misses the save by 5
    crowd: bool = False  # everyone, or only the one it attacks
    beats: int = 0  # 0: until a saving throw ends it
    saves_again: bool = False
    hard: bool = False  # those further saves have disadvantage while it is in sight
    immunity: bool = False  # a successful save protects for the rest of the fight
    seen: bool = False  # it does nothing to the blind
    magic: bool = False
    free: bool = False  # it comes with the creature's attacks, not in their place
    once: bool = False
    recharge: int | None = None  # a d6 of at least this restores it


@dataclass(frozen=True)
class Possession:
    """A ghost's way into someone's body, see `game/possession.py`."""

    dc: int
    ability: str
    recharge: int | None


def read_possession(record: dict) -> Possession | None:
    for action in record.get("actions", []):
        save = _SAVE.search(action.get("desc", ""))
        if save and "be possessed by" in action["desc"]:
            usage = action.get("usage") or {}
            return Possession(int(save[1]), save[2][:3].lower(), usage.get("min_value"))
    return None


def read_entry(entry: dict, free: bool) -> Power | None:
    """One action or trait that gives a condition after a saving throw."""
    text = entry["desc"]
    save, condition = _SAVE.search(text), _CONDITION.search(text)
    if save is None or condition is None:
        return None
    worse, usage = _WORSE.search(text), entry.get("usage") or {}
    beats = next((count for wording, count in _UNTIL if wording.search(text)), 0)
    immunity = "is immune to" in text
    recharge = usage.get("min_value")
    return Power(
        name=entry["name"], dc=int(save[1]), ability=save[2][:3].lower(),
        condition=condition[1], worse=worse[1] if worse else "",
        crowd=bool(_CROWD.search(text)), beats=beats,
        saves_again="repeat the saving throw" in text,
        hard="with disadvantage if" in text, immunity=immunity,
        seen="can see" in text and "creature" in text and condition[1] == "frightened",
        magic="against this magic" in text, free=free,
        # A frightful sight works once on each; nobody is left for it after the first time.
        once=usage.get("type") == "per day" or not beats and not recharge, recharge=recharge,
    )


def read_power(record: dict) -> Power | None:
    """The creature's frightening or disabling power, if the game plays it."""
    actions = record.get("actions", [])
    attacks = next((a for a in actions if a["name"] == "Multiattack"), {"desc": ""})
    together = attacks["desc"] + str(attacks.get("actions", ""))
    for entry in [*actions, *record.get("special_abilities", [])]:
        if entry["name"].lower() in NAMES:
            power = read_entry(entry, free=entry not in actions or entry["name"] in together)
            if power:
                return power
    return None
