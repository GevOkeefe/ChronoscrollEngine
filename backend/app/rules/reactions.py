"""The reactions a character may have, and whether each is taken without asking.

Each is off, automatic, or the player is asked. Until the player chooses, whatever costs a
spell slot, ki or a die is asked about, and the rest is automatic.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, get_args

from app.rules.character import Character, RuleError

Mode = Literal["off", "auto", "ask"]
MODES: tuple[str, ...] = get_args(Mode)


@dataclass(frozen=True)
class Reaction:
    key: str
    name: str
    about: str
    cost: str  # "": nothing but the reaction itself
    has: Callable[[Character], bool]
    modes: tuple[str, ...] = MODES


def _spell(key: str, name: str, about: str, cost: str) -> Reaction:
    return Reaction(
        key, name, about, cost,
        lambda character: key in character.spells or key in character.feat_spells)


REACTIONS = {r.key: r for r in (
    # No reaction, but a choice of the same kind. Nobody rolls again without being asked.
    Reaction("inspiration", "Heroic Inspiration",
             "When a d20 of yours has failed and you hold inspiration: roll it again. This does "
             "not use your reaction.", "your inspiration", lambda c: True, ("off", "ask")),
    _spell("shield", "Shield", "When it would stop a hit: +5 Armor Class until your next turn.",
           "your lowest spell slot"),
    _spell("counterspell", "Counterspell", "When a creature casts a spell, except cantrips.",
           "a level 3 slot"),
    _spell("hellish_rebuke", "Hellish Rebuke",
           "When a creature you can see has hurt you: fire, half of it on a Dexterity save. "
           "A higher slot deals more.", "a spell slot"),
    _spell("absorb_elements", "Absorb Elements",
           "When acid, cold, fire, lightning or thunder is about to hurt you: half of it, and "
           "your next turn's first melee hit deals 1d6 more per slot level.", "a spell slot"),
    _spell("feather_fall", "Feather Fall", "When somebody falls in a fight: no damage.",
           "your lowest spell slot"),
    Reaction("opportunity", "Opportunity attack",
             "When a creature you fight hand to hand slips away or runs: you strike at it. "
             "Needs a weapon for close combat.", "", lambda c: True),
    Reaction("cutting_words", "Cutting Words",
             "When it could turn a hit on anyone in the party into a miss.",
             "a die of Bardic Inspiration", lambda c: c.has("cutting_words")),
    Reaction("uncanny_dodge", "Uncanny Dodge", "When an attack hurts you: half its damage.", "",
             lambda c: c.has("uncanny_dodge")),
    Reaction("deflect_missiles", "Deflect Missiles",
             "When a missile hits you: less damage, or none.", "",
             lambda c: c.has("deflect_missiles")),
    Reaction("throw_back", "Throw the missile back",
             "When Deflect Missiles has stopped all of its damage.", "1 ki",
             lambda c: c.has("deflect_missiles")),
    Reaction("protection", "Protection",
             "When a creature attacks somebody else: your shield gives it disadvantage.", "",
             lambda c: c.chose("style", "protection")),
    Reaction("giant_killer", "Giant Killer",
             "When something large has attacked you up close: you strike back.", "",
             lambda c: c.chose("prey", "giant_killer")),
)}


def known(character: Character) -> list[Reaction]:
    return [r for r in REACTIONS.values() if r.has(character)]


def mode(character: Character, key: str) -> Mode:
    return character.reactions.get(key) or ("ask" if REACTIONS[key].cost else "auto")


def set_mode(character: Character, key: str, how: Mode) -> None:
    reaction = REACTIONS.get(key)
    if reaction is None or not reaction.has(character):
        raise RuleError(f"{character.name} has no such reaction")
    if how not in reaction.modes:
        raise RuleError(f"{reaction.name} is never automatic")
    character.reactions = {**character.reactions, key: how}


def view(character: Character) -> list[dict]:
    return [
        {"key": r.key, "name": r.name, "about": r.about, "cost": r.cost,
         "mode": mode(character, r.key), "modes": list(r.modes)}
        for r in known(character)
    ]
