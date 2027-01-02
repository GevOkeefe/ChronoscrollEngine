"""Creatures that hide, turn invisible or pass for an object, read once from the SRD data.

Wording that is not understood gives nothing, like in `riders.py`.
"""

import re
from dataclasses import dataclass

# "can take the Disengage or Hide action as a bonus action", and the other way round.
_SLIPS = re.compile(r"Hide action as a bonus action|bonus action to take the [^.]*\bHide action")
_VANISHES = re.compile(r"magically (?:turns?|becomes?) invisible")
_STEALTH = re.compile(r"stealth bonus is also improved to \+(\d+)")
_POSES = re.compile(r"is indistinguishable from ([^.]+)\.")
# The phase spider's way is a bonus action, the others spend their turn on it.
_PHASES = re.compile(r"bonus action, .*shift from the Material Plane to the Ethereal Plane")
_STEPS_OUT = re.compile(r"enters? the Ethereal Plane from the Material Plane")
_CLEAR = re.compile(r"takes a successful DC (\d+) Wisdom \(Perception\) check to spot")


@dataclass(frozen=True)
class Hiding:
    slips: bool = False  # hides as a bonus action
    vanishes: bool = False  # turns invisible with its action, until it attacks
    unseen: bool = False  # it is invisible from the start
    poses: str = ""  # what it is taken for while it stands still: "an inanimate statue"
    spot: int = 0  # the Perception that notices it in spite of that; 0: none does
    shade: bool = False  # slips away only where the sun does not shine
    phases: bool = False  # slips into the Ethereal Plane as a bonus action
    steps_out: bool = False  # goes there with its action
    stealth: int = 0  # a better bonus than its skill


def read_hiding(record: dict) -> Hiding:
    traits = record.get("special_abilities", [])
    texts = [a.get("desc", "") for a in traits]
    better = next((found for text in texts if (found := _STEALTH.search(text))), None)
    poses = next((found for text in texts if (found := _POSES.search(text))), None)
    clear = next((found for text in texts if (found := _CLEAR.search(text))), None)
    # By the rules a stalker is never visible. It wins far too often that way, so it
    # comes unseen and then does as an imp does.
    unseen = any(a["name"] == "Invisibility" for a in traits)
    return Hiding(
        slips=any(_SLIPS.search(text) for text in texts),
        vanishes=unseen or any(_VANISHES.search(a.get("desc", "")) for a in record.get("actions", [])),
        unseen=unseen,
        shade=any("While in dim light or darkness" in text for text in texts),
        phases=any(_PHASES.search(text) for text in texts),
        steps_out=any(_STEPS_OUT.search(a.get("desc", "")) for a in record.get("actions", [])),
        poses=poses[1].split(" such as ")[0].rstrip(",") if poses else "clear air" if clear else "",
        spot=int(clear[1]) if clear else 0,
        stealth=int(better[1]) if better else 0,
    )
