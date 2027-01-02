"""What a creature's hit does beyond its damage, and the traits that sway a fight.

Both are read from the wording of the SRD data, once, when it is loaded. Wording that is
not fully understood gives nothing, never a guess.
"""

import re
from dataclasses import dataclass
from typing import Literal

DAMAGE_TYPES = (
    "acid", "bludgeoning", "cold", "fire", "force", "lightning", "necrotic",
    "piercing", "poison", "psychic", "radiant", "slashing", "thunder",
)
# Until the fight, any rest or a long rest is over, or until it is cured.
Lasts = Literal["fight", "hour", "day", "cured"]
# Harm that a hit leaves behind (see `game/ailments.py`); "" is anything else.
Harm = Literal["", "drain", "weaken", "stone", "wound", "disease", "curse"]

_SAVE = re.compile(r"DC (\d+) (\w+) saving throw(?! against)")
_DAMAGE = re.compile(r"(?:taking|or take) \d+ \(([^)]+)\) (\w+) damage")
_AILMENT = re.compile(r"(?:or be|and become) (poisoned|paralyzed) for (\d+) (minute|hour)")
_GRAPPLE = re.compile(r"is grappled \(escape DC (\d+)\)")
_RESTRAINED = re.compile(r"(?:target|creature) is restrained|\) and restrained")
_SPARES = re.compile(r"other than an? ([a-z ]+?), it must")
# The wording of harm that lasts. Its saving throws may be "against" something.
_ANY_SAVE = re.compile(r"DC (\d+) (\w+) saving throw")
_GRAB = re.compile(r"Instead of dealing damage, [\w ]+ can grapple the target \(escape DC (\d+)\)")
_FEEDS = re.compile(
    r"maximum is reduced by an amount equal to the (\w+) damage taken, "
    r"and [\w ]+ regains hit points")
_RISES = re.compile(
    r"(non-evil )?humanoid (?:dies from|slain by) this attack,?(?: a new (\w+))? rises "
    r"(?:from the corpse )?(1d4|24) hours later(?: as an? (\w+))?")
_DRAIN = re.compile(r"(?:or|have) its hit point maximum (?:is )?reduced by an amount equal to")
_WEAKEN = re.compile(r"Strength score is reduced by (\d*d\d+)")
_WOUND = re.compile(r"lose \d+ \((\d+d\d+)\) hit points at the start of each of its turns")
_WEBBING = re.compile(r"is restrained by webbing\. .*?DC (\d+) Strength check")
_STANCH = re.compile(r"DC (\d+) Wisdom \(Medicine\)")
_CURSED_WITH = re.compile(r"cursed with ([a-z ]+)")
_WORSENS = re.compile(r"hit point maximum (?:decreases )?by \d+ \((\d+d\d+)\)")


@dataclass(frozen=True)
class Rising:
    """What becomes of someone this attack kills."""

    monster: str
    slow: bool = False  # only after a day, so not during a short rest
    not_evil: bool = False  # the evil stay dead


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
    harm: Harm = ""
    name: str = ""  # what the players see: "mummy rot"
    dice: str = ""  # Strength lost, HP a wound costs each turn, or maximum HP lost overnight
    unhealing: Literal["", "all", "natural"] = ""  # what cannot heal its victim
    hinders: bool = False  # disadvantage on checks and Wisdom saves
    at_once: bool = False  # missing the save by 5 or more petrifies without a second one
    stanch: int = 0  # the Medicine check that closes a wound
    clings: bool = False  # a web: it holds on without the creature, and takes Strength to break
    grabs: bool = False  # the grip comes in place of the damage, if the creature wants it
    feeds: str = ""  # the kind of its damage that drains life and heals the creature
    rises: Rising | None = None


@dataclass(frozen=True)
class Traits:
    pack_tactics: bool = False
    martial_advantage: str = ""  # dice added to a hit while an ally is near
    undead_fortitude: bool = False
    relentless: int = 0  # a blow of at most this much leaves it at 1 HP, once
    regeneration: int = 0
    regeneration_stopped_by: frozenset[str] = frozenset()
    magic_resistance: bool = False
    reckless: bool = False  # advantage on its blows, and on those against it
    blood_frenzy: bool = False  # advantage against the wounded
    brave: bool = False  # advantage on saves against fear
    searing: tuple[str, str] | None = None  # dice and type, for whoever strikes it up close
    surprise_attack: str = ""  # dice added to each hit on someone it surprised
    sneak_attack: str = ""  # dice added once a turn, as a rogue does
    ambusher: bool = False  # advantage against those it surprised
    parry: int = 0  # added to its armor class against one blow, as its reaction
    splits: bool = False  # cut or struck by lightning, it becomes two
    catches_rocks: bool = False
    assassinate: bool = False  # the same against the slow; its hits on the surprised are critical


def read_rising(text: str) -> Rising | None:
    found = _RISES.search(text)
    monster = found and (found[2] or found[4])
    return Rising(monster, found[3] == "24", bool(found[1])) if monster else None


def read_harm(text: str) -> Rider | None:
    """Harm that lasts, in the words of a hit, a gaze or a breath."""
    if weaken := _WEAKEN.search(text):
        return Rider(harm="weaken", name="drained strength", dice=weaken[1], lasts="hour",
                     rises=read_rising(text))
    if feeds := _FEEDS.search(text):  # no saving throw against a vampire's bite
        return Rider(harm="drain", name="drained life", lasts="day", feeds=feeds[1])
    if "magically cursed for 1 hour" in text and "all ability checks" in text:
        return Rider(harm="curse", name="intoxicating curse", hinders=True, lasts="hour")
    save = _ANY_SAVE.search(text)
    if save is None:
        return None
    ability, dc, rest = save[2][:3].lower(), int(save[1]), text[save.end():]
    if "begins to turn to stone" in rest:
        return Rider(ability, dc, harm="stone", name="turning to stone", lasts="day",
                     conditions=("restrained",), at_once="fails by 5 or more" in rest)
    if _DRAIN.search(rest):
        return Rider(ability, dc, harm="drain", name="drained life", lasts="day",
                     rises=read_rising(text))
    if wound := _WOUND.search(rest):
        stanch = _STANCH.search(rest)
        return Rider(ability, dc, harm="wound", name="infernal wound", dice=wound[1],
                     stanch=int(stanch[1]) if stanch else dc)
    worsens = _WORSENS.search(rest)
    dice = worsens[1] if worsens else ""
    if cursed := _CURSED_WITH.search(rest):
        return Rider(ability, dc, harm="curse", name=cursed[1].strip(), dice=dice, lasts="cured",
                     unhealing="all" if "can't regain hit points" in rest else "")
    if "disease" in rest:
        ill = "become poisoned until the disease" in rest
        if not ill and not dice:  # an aboleth's: more than the game can play
            return None
        return Rider(ability, dc, harm="disease", name="disease", dice=dice, lasts="cured",
                     conditions=("poisoned",) if ill else (),
                     unhealing="natural" if "except by magical means" in rest else "")
    return None


def read_web(text: str) -> Rider | None:
    """What a thrown web does."""
    web = _WEBBING.search(text)
    return Rider(escape_dc=int(web[1]), conditions=("restrained",), clings=True) if web else None


def read_rider(text: str) -> Rider | None:
    """The extra effect in an attack's description, if it is one the game plays."""
    _, found, hit = text.partition("Hit:")
    if not found:
        return None
    if harm := read_harm(hit):
        return harm
    if grab := _GRAB.search(hit):
        return Rider(escape_dc=int(grab[1]), conditions=("grappled",), grabs=True)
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


_SEARING = re.compile(
    r"hits it with a melee attack while within 5 \w+\.? of it takes \d+ \((\d+d\d+)\) (\w+) damage")


def read_traits(record: dict) -> Traits:
    texts = {a["name"].split(" (")[0]: a["desc"] for a in record.get("special_abilities", [])}

    def number(name: str, pattern: str) -> int:
        found = re.search(pattern, texts.get(name, ""))
        return int(found[1]) if found else 0

    def extra(name: str) -> str:
        found = re.search(r"extra \d+ \((\d+d\d+)\)", texts.get(name, ""))
        return found[1] if found else ""

    reactions = {a["name"]: a["desc"] for a in record.get("reactions") or []}
    parry = re.search(r"adds (\d) to its AC", reactions.get("Parry", ""))
    stopped = re.search(r"If the \w+ takes ([^,]+),", texts.get("Regeneration", ""))
    return Traits(
        pack_tactics="Pack Tactics" in texts,
        parry=int(parry[1]) if parry else 0,
        splits="Split" in reactions,
        catches_rocks="Rock Catching" in reactions,
        martial_advantage=extra("Martial Advantage"),
        surprise_attack=extra("Surprise Attack"),
        sneak_attack=extra("Sneak Attack"),
        ambusher="Ambusher" in texts,
        assassinate="Assassinate" in texts,
        undead_fortitude="Undead Fortitude" in texts,
        relentless=number("Relentless", r"takes (\d+) damage or less"),
        regeneration=number("Regeneration", r"regains (\d+) hit points"),
        regeneration_stopped_by=frozenset(
            kind for kind in DAMAGE_TYPES if stopped and kind in stopped[1]
        ),
        magic_resistance="Magic Resistance" in texts,
        reckless="Reckless" in texts,
        blood_frenzy="Blood Frenzy" in texts,
        brave="Brave" in texts,
        searing=next(((s[1], s[2]) for t in texts.values() if (s := _SEARING.search(t))), None),
    )
