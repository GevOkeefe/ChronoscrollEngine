"""What potions and oils do besides healing: pure data, looked up by name.

A potion lasts like a spell, but nobody concentrates on it. Some borrow a spell's effect,
and then the potion and that spell do not add up. The rest of the potions in the data
play out in the story.
"""

from dataclasses import dataclass, replace

from app.rules.spell_effects import EFFECTS, SpellEffect

ENERGIES = ("acid", "cold", "fire", "force", "lightning", "necrotic", "poison", "psychic",
            "radiant", "thunder")
POISON_DICE, POISON_DC = "3d6", 13


@dataclass(frozen=True)
class Potion:
    works: str  # for the players
    effect: SpellEffect | None = None
    key: str = ""  # effects with the same key replace each other; often a spell's
    temp_hp: int = 0
    poison: bool = False
    slow: bool = False  # takes a minute, so there is no time for it in a fight


def _borrowed(spell: str, works: str, lasts: str, **more) -> Potion:
    effect = replace(
        EFFECTS[spell], concentration=False, count=1, more_per_slot=0, lasts=lasts, about=works,
    )
    return Potion(works, effect, spell, **more)


def _own(key: str, tag: str, works: str, slow: bool = False, **effect) -> Potion:
    return Potion(works, SpellEffect(
        "ally", tag, works, lasts="hour", concentration=False, **effect,
    ), key, slow=slow)


POTIONS: dict[str, Potion] = {
    "potion of heroism": _borrowed(
        "bless", "10 temporary hit points, and +1d4 to attack rolls and saving throws",
        "hour", temp_hp=10),
    "potion of speed": _borrowed(
        "haste", "+2 to armor class, advantage on DEX saves, one more attack, for one fight",
        "minutes"),
    "potion of invisibility": _borrowed(
        "invisibility",
        "attacks with advantage, is attacked with disadvantage; attacking or casting ends it",
        "hour"),
    "potion of flying": _borrowed(
        "fly",
        "flying: creatures that can neither fly nor shoot attack at a disadvantage", "hour"),
    "potion of growth": _own(
        "growth", "enlarged", "+1d4 weapon damage, advantage on STR checks and saves",
        extra_damage="1d4", advantage_on=("str",), adept="str"),
    "oil of sharpness": _own(
        "sharpness", "armed with a keen edge",
        "+3 to hit and damage with weapons, which count as magical; not during a fight",
        slow=True, weapon_bonus=3),
    "potion of poison": Potion(
        f"poison: {POISON_DICE} damage, and poisoned unless a DC {POISON_DC} CON save succeeds; "
        "in a fight again each turn, 1d6 less for each successful save",
        poison=True),
    **{
        f"potion of {giant} giant strength": _own(
            "giant_strength", f"as strong as a {giant} giant",
            f"Strength {score}, unless yours is higher", strength=score)
        for giant, score in (("hill", 21), ("frost", 23), ("stone", 23), ("fire", 25),
                             ("cloud", 27), ("storm", 29))
    },
    **{
        f"potion of {kind} resistance": _own(
            f"{kind}_resistance", f"resistant to {kind}", f"half {kind} damage", resists=kind)
        for kind in ENERGIES
    },
}


def potion(name: str) -> Potion | None:
    return POTIONS.get(" ".join(name.lower().split()))
