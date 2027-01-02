"""Wearing things, and what magic items do.

Everything is looked up by the item's name, so an effect can neither be invented by a
model nor stored on a character. A magic item the tables do not name plays out in the
story, or only has its charges counted.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, fields, replace
from functools import cache

from app.rules import calling, spell_effects, srd
from app.rules.data import CLASSES
from app.rules.equipment import ShopItem
from app.rules.items import (
    HEALING_POTIONS, MAGIC_ITEMS, SCROLLS, SLAYER, armor_drawbacks, bases, magic_parts, scroll_name,
    scroll_pool, scroll_spell, stock,
)
from app.rules.potions import ENERGIES, potion
from app.rules.spells import SPELLS
from app.rules.srd import key_for

MAX_RINGS = 5
MAX_ATTUNED = 3
HELD = "held"  # wands, staffs, stones and weapons that work only once attuned
# Where things are worn, in the order the sheet lists them. One of each, except rings.
PLACES = {
    "armor": "Armor", "shield": "Shield", "clothes": "Clothes", "cloak": "Cloak", "head": "Head",
    "eyes": "Eyes", "neck": "Neck", "hands": "Hands", "wrists": "Wrists", "waist": "Waist",
    "feet": "Feet", "ring": "Ring", HELD: "Held",
}
PHYSICAL = frozenset({"bludgeoning", "piercing", "slashing"})


@dataclass(frozen=True)
class Power:
    """What an item changes while it is worn; for a weapon, also what its hits do."""

    ac: int = 0
    bare_ac: int = 0  # only without armor and shield
    bare_base: int = 0  # Armor Class without armor, before Dexterity
    saves: int = 0
    checks: int = 0
    proficiency: int = 0
    scores: tuple[tuple[str, int], ...] = ()  # an ability becomes this, if it is lower
    raises: tuple[tuple[str, int], ...] = ()  # an ability rises by this, up to 20
    hp_per_level: int = 0
    resists: frozenset[str] = frozenset()
    immune: frozenset[str] = frozenset()  # damage
    hardy: bool = False  # as dwarves are against poison
    unpoisoned: bool = False
    free: bool = False  # magic cannot paralyze or restrain
    keen: frozenset[str] = frozenset()  # skills with advantage, and "initiative"
    spell_saves: bool = False  # advantage against spells
    spell_ward: bool = False  # spell attacks have disadvantage
    spell_attack: int = 0
    spell_dc: int = 0
    no_crits: bool = False
    displaced: bool = False  # attackers have disadvantage until one hurts the wearer
    missile_proof: bool = False
    missile_guard: bool = False  # half damage from ranged weapon attacks
    claws: bool = False  # unarmed strikes are magic weapons: +1, 1d8 slashing
    unslowed: bool = False
    quiet: bool = False  # the armor does not hinder Stealth
    darkvision: bool = False
    flies: bool = False
    lands_softly: bool = False  # no damage from a fall
    archer: bool = False  # longbow and shortbow: training, and 2 more damage
    # A weapon's own.
    bonus: int = 0  # to hit and to damage
    extra: tuple[str, str] = ()  # dice and type on each hit
    against: frozenset[str] = frozenset()  # only against these creatures
    on_critical: str = ""  # more dice of the weapon's type
    blade: str = ""  # its damage type, if not the usual one
    finesse: bool = False
    deed: str = ""  # one of DEEDS, done by `game/deeds.py`


@dataclass(frozen=True)
class Cast:
    """A spell an item casts. Charges beyond the cost raise its level, if `rises`."""

    spell: str
    cost: int = 1
    level: int = 0  # 0: the spell's own
    rises: bool = False
    most: int = 0  # charges at once; 0 is all of them


@dataclass(frozen=True)
class Strike:
    """Charges spent on a hit with the weapon."""

    dice: str  # for each charge
    kind: str
    most: int = 1
    dc: int = 0  # a CON save avoids it
    leaves: str = ""  # one of `spell_effects.DEEDS`, on whoever it harms
    leaves_dc: int = 0  # a CON save avoids only that


@dataclass(frozen=True)
class Charges:
    most: int = 0  # 0: rolled when the item is found, see `dice`
    dice: str = ""
    regains: str = ""  # on a long rest; "all", or "" for never
    casts: tuple[Cast, ...] = ()
    strike: Strike | None = None
    dc: int = 0  # 0: the wearer's own
    to_hit: int = 0
    slot: bool = False  # gives back a spell slot instead
    calls: calling.Call | None = None  # creatures
    flies: bool = False  # it carries its user until the next rest
    teleports: bool = False  # the whole party, to a place it knows, see `game/travel.py`
    endless: bool = False  # using it costs no charge
    by_itself: bool = False  # nobody uses it: the weapon spends them when it slays
    # On a 1 after the last charge: "gone", or what is left of it. "spent" is always gone.
    breaks: str = ""


@dataclass(frozen=True)
class Curse:
    """What a cursed item does to whoever wears it. It also stays on."""

    about: str
    jealous: bool = False  # disadvantage with other weapons
    berserk_dc: int = 0  # a WIS save when an enemy hurts the wearer
    hated: str = ""  # creatures: disadvantage on attacks on them and saves against them
    exposes: bool = False  # double damage of the physical kinds it does not halve
    draws: bool = False  # ranged weapon attacks on others turn to the wearer


@dataclass(frozen=True)
class Gear:
    """Everything the engine knows about an item from its name."""

    magic: str = ""  # its key in the data
    place: str = ""  # "" cannot be worn
    attunes: bool = False
    by: tuple[str, ...] = ()  # classes, a race or "spellcaster"; empty is anyone
    power: Power | None = None
    charges: Charges | None = None
    hinders_stealth: bool = False
    strength: int = 0
    any_training: bool = False
    scroll: str = ""  # the spell written on it
    curse: Curse | None = None  # kept from the players until it shows


def _scores(ability: str, value: int) -> Power:
    return Power(scores=((ability, value),))


def _raises(ability: str) -> Power:
    return Power(raises=((ability, 2),))


def _resists(*kinds: str, **more) -> Power:
    return Power(resists=frozenset(kinds), **more)


_DRAGONS = {
    "black": "acid", "blue": "lightning", "brass": "fire", "bronze": "lightning",
    "copper": "acid", "gold": "fire", "green": "poison", "red": "fire", "silver": "cold",
    "white": "cold",
}
POWERS: dict[str, Power] = {
    **{f"{kind}, +{n}": Power(ac=n) if kind == "armor" else Power(bonus=n)
       for kind in ("armor", "weapon") for n in (1, 2, 3)},
    **{f"{color} dragon scale mail": _resists(kind, ac=1) for color, kind in _DRAGONS.items()},
    **{f"ring of {kind} resistance": _resists(kind) for kind in ENERGIES},
    **{f"wand of the war mage, +{n}": Power(spell_attack=n) for n in (1, 2, 3)},
    # Armor and shields
    "adamantine armor": Power(no_crits=True),
    "armor of invulnerability": _resists(*PHYSICAL),
    "armor of vulnerability": _resists("slashing"),  # or another kind, see `exposed_armor`
    "demon armor": Power(ac=1, claws=True),
    "shield of missile attraction": Power(missile_guard=True),
    "dwarven plate": Power(ac=2),
    "elven chain": Power(ac=1),
    "glamoured studded leather armor": Power(ac=1),
    "mithral armor": Power(unslowed=True, quiet=True),
    "spellguard shield": Power(spell_saves=True, spell_ward=True),
    # Worn
    "amulet of health": _scores("con", 19),
    "belt of dwarvenkind": replace(_raises("con"), hardy=True),
    "belt of hill giant strength": _scores("str", 21),
    "belt of stone giant strength": _scores("str", 23),
    "belt of frost giant strength": _scores("str", 23),
    "belt of fire giant strength": _scores("str", 25),
    "belt of cloud giant strength": _scores("str", 27),
    "belt of storm giant strength": _scores("str", 29),
    "boots of elvenkind": Power(keen=frozenset({"stealth"})),
    "boots of striding and springing": Power(unslowed=True),
    "boots of the winterlands": _resists("cold"),
    "bracers of archery": Power(archer=True),
    "bracers of defense": Power(bare_ac=2),
    "brooch of shielding": _resists("force", missile_proof=True),
    "cloak of arachnida": _resists("poison"),
    "cloak of displacement": Power(displaced=True),
    "cloak of elvenkind": Power(keen=frozenset({"stealth"})),
    "cloak of protection": Power(ac=1, saves=1),
    "cloak of the bat": Power(keen=frozenset({"stealth"})),
    "eyes of minute seeing": Power(keen=frozenset({"investigation"})),
    "eyes of the eagle": Power(keen=frozenset({"perception"})),
    "gauntlets of ogre power": _scores("str", 19),
    "goggles of night": Power(darkvision=True),
    "headband of intellect": _scores("int", 19),
    "helm of brilliance": _resists("fire"),
    "mantle of spell resistance": Power(spell_saves=True),
    "periapt of proof against poison": Power(immune=frozenset({"poison"}), unpoisoned=True),
    "ring of fire elemental command": _resists("fire"),
    "ring of feather falling": Power(lands_softly=True),
    "ring of free action": Power(free=True),
    "ring of protection": Power(ac=1, saves=1),
    "ring of warmth": _resists("cold"),
    "winged boots": Power(flies=True),
    "robe of eyes": Power(keen=frozenset({"perception"})),
    "robe of stars": Power(saves=1),
    "robe of the archmagi": Power(bare_base=15, spell_saves=True, spell_attack=2, spell_dc=2),
    # Held, or kept close
    "ioun stone of agility": _raises("dex"),
    "ioun stone of fortitude": _raises("con"),
    "ioun stone of insight": _raises("wis"),
    "ioun stone of intellect": _raises("int"),
    "ioun stone of leadership": _raises("cha"),
    "ioun stone of mastery": Power(proficiency=1),
    "ioun stone of protection": Power(ac=1),
    "ioun stone of strength": _raises("str"),
    "rod of alertness": Power(keen=frozenset({"perception", "initiative"})),
    "scarab of protection": Power(spell_saves=True),
    "staff of fire": _resists("fire"),
    "staff of frost": _resists("cold"),
    "staff of power": Power(ac=2, saves=2, spell_attack=2, bonus=2),
    "staff of striking": Power(bonus=3),
    "staff of the magi": Power(spell_attack=2, spell_saves=True, bonus=2),
    "staff of the woodlands": Power(spell_attack=2, bonus=2),
    "staff of thunder and lightning": Power(bonus=2),
    "stone of good luck (luckstone)": Power(saves=1, checks=1),
    # Weapons
    "berserker axe": Power(bonus=1, hp_per_level=1),
    "dagger of venom": Power(bonus=1),
    "defender": Power(bonus=3),
    "dragon slayer": Power(bonus=1, extra=("3d6", ""), against=frozenset({"dragon"})),
    "dwarven thrower": Power(bonus=3),
    "flame tongue": Power(extra=("2d6", "fire")),
    "frost brand": _resists("fire", extra=("1d6", "cold")),
    "giant slayer": Power(bonus=1, extra=("2d6", ""), against=frozenset({"giant"}),
                          deed="topple"),
    "hammer of thunderbolts": Power(bonus=1),
    "holy avenger": Power(
        bonus=3, extra=("2d10", "radiant"), against=frozenset({"fiend", "undead"}),
        spell_saves=True),
    "luck blade": Power(bonus=1, saves=1),
    "mace of disruption": Power(
        extra=("2d6", "radiant"), against=frozenset({"fiend", "undead"}), deed="disrupt"),
    "mace of smiting": Power(bonus=1, on_critical="2d6"),
    "nine lives stealer": Power(bonus=2, deed="slay"),
    "scimitar of speed": Power(bonus=2),
    "sun blade": Power(
        bonus=2, extra=("1d8", "radiant"), against=frozenset({"undead"}), blade="radiant",
        finesse=True),
    "sword of life stealing": Power(deed="steal"),
    "sword of sharpness": Power(on_critical="4d6"),
    "sword of wounding": Power(deed="wound"),
    "vicious weapon": Power(on_critical="2d6"),
    "vorpal sword": Power(bonus=3),
}

DEEDS = {
    "topple": "a giant you hit makes a DC 15 STR save or falls prone",
    "disrupt": "a fiend or undead left with 25 HP or fewer makes a DC 15 WIS save: it is "
               "destroyed, or at least frightened",
    "slay": "a critical hit slays a creature with fewer than 100 HP (DC 15 CON save), not "
            "constructs and undead; each death takes a charge",
    "steal": "on a 20, 3d6 more necrotic damage and as many temporary HP for you, not from "
             "constructs and undead",
    "wound": "once a turn a hit leaves a wound: 1d4 necrotic damage as each of its turns "
             "begins, until a DC 15 CON save; what it loses does not regenerate",
}

# What works by being carried, in words for the sheet.
KEPT = {
    "lantern of revealing":
        "While somebody of the party carries it, nobody stays hidden by being invisible.",
}

CURSES: dict[str, Curse] = {
    "armor of vulnerability": Curse(
        "you take double damage of the two physical kinds it does not halve", exposes=True),
    "berserker axe": Curse(
        "you have disadvantage with other weapons, and may go berserk when an enemy hurts you",
        jealous=True, berserk_dc=15),
    "demon armor": Curse(
        "you have disadvantage on attacks against demons and on saves against what they do",
        hated="demon"),
    "shield of missile attraction": Curse(
        "ranged attacks on your companions turn toward you", draws=True),
}


def exposed_armor(resists: str) -> Power:
    """Armor of Vulnerability halves the one kind that was settled when it was found."""
    return _resists(resists) if resists in PHYSICAL else POWERS["armor of vulnerability"]


def _wand(*casts: Cast, dc: int = 0) -> Charges:
    return Charges(7, regains="1d6+1", casts=casts, dc=dc, breaks="gone")


def _staff(*casts: Cast, strike: Strike | None = None, breaks: str = "gone") -> Charges:
    return Charges(10, regains="1d6+4", casts=casts, strike=strike, breaks=breaks)


# Items whose charges do something here. Their spells above level 3 are left out.
CHARGED: dict[str, Charges] = {
    "cape of the mountebank": Charges(1, regains="all", casts=(Cast("misty_step"),)),
    "helm of teleportation": Charges(3, regains="1d3", teleports=True),
    "wings of flying": Charges(1, regains="all", flies=True),
    **{name: Charges(1, flies=True, endless=True) for name in MAGIC_ITEMS
       if name.startswith(("carpet of flying", "broom of flying", "boots of levitation"))},
    "circlet of blasting": Charges(1, regains="all", casts=(Cast("scorching_ray"),), to_hit=5),
    "cloak of arachnida": Charges(1, regains="all", casts=(Cast("web"),), dc=13),
    "dagger of venom": Charges(1, regains="all", strike=Strike(
        "2d10", "poison", dc=15, leaves="envenomed")),
    "gem of seeing": Charges(3, regains="1d3", casts=(Cast("see_invisibility"),)),
    "helm of brilliance": Charges(dice="3d10", casts=(Cast("fireball"),), dc=18),
    "mace of terror": Charges(3, regains="1d3", casts=(Cast("fear"),), dc=15),
    "nine lives stealer": Charges(dice="1d8+1", by_itself=True),
    "necklace of fireballs": Charges(
        dice="1d6+3", casts=(Cast("fireball", rises=True),), dc=15, breaks="spent"),
    "necklace of prayer beads": Charges(dice="1d4+2", regains="all", casts=(
        Cast("bless"), Cast("cure_wounds", level=2), Cast("lesser_restoration"))),
    "pearl of power": Charges(1, regains="all", slot=True),
    "ring of shooting stars": Charges(6, regains="1d6", casts=(Cast("faerie_fire"),)),
    "ring of the ram": Charges(
        3, regains="1d3", casts=(Cast("spectral_ram", rises=True),), to_hit=7),
    "robe of stars": Charges(6, regains="1d6", casts=(Cast("magic_missile", level=5),)),
    "staff of fire": _staff(Cast("burning_hands"), Cast("fireball", 3)),
    "staff of frost": _staff(Cast("fog_cloud")),
    "staff of healing": _staff(
        Cast("cure_wounds", rises=True, most=4), Cast("lesser_restoration", 2)),
    "staff of power": Charges(
        20, regains="2d8+4", strike=Strike("1d6", "force"), breaks="Quarterstaff, +2", casts=(
            Cast("magic_missile"), Cast("ray_of_enfeeblement"), Cast("fireball", 5, level=5),
            Cast("lightning_bolt", 5, level=5))),
    "staff of striking": _staff(strike=Strike("1d6", "force", most=3), breaks="Quarterstaff"),
    "staff of the magi": Charges(50, regains="4d6+2", casts=(
        Cast("web", 2), Cast("invisibility", 2), Cast("flaming_sphere", 2),
        Cast("dispel_magic", 3), Cast("fireball", 7, level=7),
        Cast("lightning_bolt", 7, level=7))),
    "staff of the woodlands": _staff(Cast("barkskin", 2), breaks="Quarterstaff"),
    "staff of thunder and lightning": Charges(
        1, regains="all", strike=Strike("2d6", "lightning")),
    "staff of withering": Charges(3, regains="1d3", strike=Strike(
        "2d10", "necrotic", leaves="withered", leaves_dc=15)),
    "wand of binding": _wand(Cast("hold_person", 2), dc=17),
    "wand of fear": _wand(Cast("fear", 2), dc=15),
    "wand of fireballs": _wand(Cast("fireball", rises=True), dc=15),
    "wand of lightning bolts": _wand(Cast("lightning_bolt", rises=True), dc=15),
    "wand of magic missiles": _wand(Cast("magic_missile", rises=True)),
    "wand of paralysis": _wand(Cast("paralyzing_ray"), dc=15),
    "wand of web": _wand(Cast("web"), dc=15),
    **{name: Charges(1, regains="all", calls=call) for name, call in calling.DAILY.items()},
    **{name: Charges(3, regains="all", calls=call) for name, call in calling.BAGS.items()},
    **{name: Charges(1, calls=call, breaks="spent") for name, call in calling.GEMS.items()},
    **{name: Charges(3, calls=call, breaks="spent") for name, call in calling.BOTTLE.items()},
}

_COUNT = re.compile(r"(?:has|have) (\d+) charges|expend 1 of its (\d+) charges")
_REGAIN = re.compile(r"regains? (?:(\d+d\d+(?: \+ \d+)?) |(all) )(?:of its )?expended charges")
_WHO = {*CLASSES, "dwarf", "spellcaster"}
_ATTUNES = re.compile(r"requires attunement(?: by an? ([^)]+))?")
_HEADS = (  # what the last word of a name says about where it goes
    ("ring", r"rings?"),
    ("head", r"helm|helmet|hat|cap|hood|crown|circlet|headband|tiara|diadem|mask|veil|wreath"),
    ("eyes", r"goggles|glasses|spectacles|eyes|eyepatch|monocle"),
    ("neck", r"amulet|necklace|periapt|medallion|pendant|brooch|torc|locket|talisman|choker"
             r"|scarf|emblem|scarab"),
    ("cloak", r"cloak|cape|mantle|wings|shawl"),
    ("clothes", r"robes?|clothes|clothing|vestments?|tunic|dress|gown|shirt|costume|outfit"
                r"|doublet|jacket|coat|vest|uniform|kimono|toga|apron"),
    ("hands", r"gloves?|gauntlets?|mittens"),
    ("wrists", r"bracers?|bracelets?|bangles?|armbands?"),
    ("waist", r"belt|girdle|sash"),
    ("feet", r"boots|shoes|slippers|sandals|moccasins"),
)
_HEADS = tuple((place, re.compile(words)) for place, words in _HEADS)
_ASIDE = re.compile(r"\s*(?:[,(].*| (?:of|with|from|for|and) .*)$")
_PAIR = re.compile(r"^(?:an? )?(?:pair|set|suit) of ")


def _place_by_name(name: str) -> str:
    """Where a thing goes by its last word: "a pair of Boots of Haste" on the feet."""
    head = _ASIDE.sub("", _PAIR.sub("", name.lower().strip())).split()
    word = head[-1] if head else ""
    return next((place for place, words in _HEADS if words.fullmatch(word)), "")


def _counted(text: str) -> Charges | None:
    """Charges that are only counted: the story tells what using one does."""
    text = " ".join(text.split())
    found = _COUNT.search(text)
    if not found:
        return None
    regained = _REGAIN.search(text)
    regains = (regained[1] or "all").replace(" ", "") if regained else ""
    return Charges(int(found[1] or found[2]), regains=regains)


@cache
def look_up(name: str, item_type: str = "gear") -> Gear:
    magic, base = magic_parts(name)
    armor = base.properties.get("armor", "") if base else ""
    if not magic:
        if item_type == "armor":  # ordinary armor has its statistics; the rest is dress
            stealth, strength = armor_drawbacks(name)
            return Gear(place="armor", hinders_stealth=stealth, strength=strength)
        return Gear(place=_place_by_name(name) if item_type == "gear" else "")
    record = MAGIC_ITEMS[magic]
    if spell := scroll_spell(name):
        return Gear(magic=magic, scroll=spell.key)
    if record["equipment_category"]["index"] in ("potion", "scroll", "ammunition"):
        return Gear(magic=magic)
    text = srd.text(record)
    attunes = _ATTUNES.search(text.split("\n", 1)[0].lower())
    unnamed = bases(magic) and not base  # "Weapon, +1": nobody has said which weapon
    power = None if unnamed else POWERS.get(magic)
    if magic == "armor of resistance" and base:
        power = _resists(name.lower().split(" resistance")[0].rsplit(" ", 1)[-1])
    if armor:
        place = "shield" if armor == "shield" else "armor"
    else:
        place = "" if base else _place_by_name(name)
        place = place or (HELD if attunes and (base or not bases(magic)) else "")
    stealth, strength = armor_drawbacks(name) if armor else (False, 0)
    return Gear(
        magic=magic, place=place, attunes=bool(attunes),
        by=tuple(w for w in re.findall(r"[a-z]+", attunes[1] or "") if w in _WHO)
        if attunes else (),
        power=power, charges=None if unnamed else CHARGED.get(magic) or _counted(text),
        hinders_stealth=stealth, strength=strength,
        any_training=magic == "elven chain",
        curse=CURSES.get(magic),
    )


# The kinds of creature an Arrow of Slaying may be meant for.
SLAYS = ("aberration", "beast", "celestial", "construct", "dragon", "elemental", "fey", "fiend",
         "giant", "humanoid", "monstrosity", "ooze", "plant", "undead")
SLAYING = Strike("6d10", "piercing", dc=17)


def slays(name: str) -> str:
    """The kind of creature an arrow is meant for, or ""."""
    kind = name.lower().partition(f"{SLAYER} (")[2].rstrip(") ")
    return kind if kind in SLAYS else ""


def concrete(
    item: ShopItem, pick: Callable[[int], int], roll: Callable[[str], int]
) -> ShopItem:
    """Settle what is really found: which ring of a family, which kind of sword, how many
    beads. `pick` chooses a number from 1 up; `roll` rolls dice notation."""
    if item.name.lower() not in MAGIC_ITEMS or item.name in HEALING_POTIONS:
        return item
    name, magic = item.name, item.name.lower()
    if magic == "spell scroll" or magic in SCROLLS:
        level = SCROLLS.index(magic) if magic in SCROLLS else pick(len(SCROLLS)) - 1
        pool = scroll_pool(level)
        return stock(scroll_name(pool[pick(len(pool)) - 1]))
    variants = MAGIC_ITEMS[magic].get("variants") or []
    if variants:
        name = variants[pick(len(variants)) - 1]["name"]
        magic = name.lower()
    if magic == SLAYER:
        name = f"Arrow of Slaying ({SLAYS[pick(len(SLAYS)) - 1].capitalize()})"
    kinds = bases(magic)
    properties, item_type = dict(item.properties), item.item_type
    if kinds:
        base = kinds[pick(len(kinds)) - 1] if len(kinds) > 1 else kinds[0]
        properties, item_type = dict(base.properties), base.item_type
        if magic == "armor of resistance":
            name = f"Armor of {ENERGIES[pick(len(ENERGIES)) - 1].capitalize()} Resistance"
        if "+" in name:
            name = f"{base.name}, {name.split(', ')[1]}"
        elif len(kinds) > 1:
            name = f"{name} ({base.name})"
    known = look_up(name, item_type)
    if known.curse and known.curse.exposes:
        properties["resists"] = sorted(PHYSICAL)[pick(len(PHYSICAL)) - 1]
    charges = known.charges
    if charges and charges.dice:
        properties["charges"] = roll(charges.dice)
    return ShopItem(key_for(name), name, item_type, 0, properties)


def charges_of(name: str, item_type: str, properties: dict) -> int:
    """How many charges an item holds when full."""
    charges = look_up(name, item_type).charges
    if charges is None:
        return 0
    return charges.most or int(properties.get("charges", 4))


def scroll_power(level: int) -> tuple[int, int]:
    """Save DC and attack bonus of a spell scroll (2014 rules, spell levels 0 to 3)."""
    return (15, 7) if level >= 3 else (13, 5)


NOTHING = Power()


def together(powers: list[Power]) -> Power:
    """The powers of everything worn, added up. Copies must be left out beforehand."""
    if not powers:
        return NOTHING
    total = {}
    for field in fields(Power):
        values = [getattr(p, field.name) for p in powers]
        if field.name == "bare_base":
            total[field.name] = max(values)
        elif isinstance(field.default, bool):
            total[field.name] = any(values)
        elif isinstance(field.default, int):
            total[field.name] = sum(values)
        elif isinstance(field.default, frozenset):
            total[field.name] = frozenset().union(*values)
        elif field.name in ("scores", "raises"):
            total[field.name] = tuple(pair for value in values for pair in value)
    return Power(**total)


# --- in words ----------------------------------------------------------------

_SPELLED = {"str": "Strength", "dex": "Dexterity", "con": "Constitution",
            "int": "Intelligence", "wis": "Wisdom", "cha": "Charisma"}


def _list(words) -> str:
    return " and ".join(sorted(words))


def _told(power: Power) -> list[str]:
    weapon = [
        f"{power.bonus:+d} to hit and damage" if power.bonus else "",
        f"{power.extra[0]} more {power.extra[1] + ' ' if power.extra[1] else ''}damage"
        + (f" against {'s and '.join(sorted(power.against))}s".replace("undeads", "undead")
           if power.against else "") if power.extra else "",
        f"{power.on_critical} more damage on a critical hit" if power.on_critical else "",
        f"deals {power.blade} damage" if power.blade else "",
        DEEDS.get(power.deed, ""),
    ]
    return [line for line in (
        *weapon,
        f"{power.ac:+d} Armor Class" if power.ac else "",
        f"{power.bare_ac:+d} Armor Class without armor or shield" if power.bare_ac else "",
        f"Armor Class {power.bare_base} + Dexterity without armor" if power.bare_base else "",
        f"{power.saves:+d} to saving throws" if power.saves else "",
        f"{power.checks:+d} to ability checks" if power.checks else "",
        f"{power.proficiency:+d} proficiency bonus" if power.proficiency else "",
        *(f"{_SPELLED[a]} {value}, unless yours is higher" for a, value in power.scores),
        *(f"{_SPELLED[a]} {value:+d}, up to 20" for a, value in power.raises),
        f"{power.hp_per_level} more HP per level" if power.hp_per_level else "",
        f"half {'physical' if power.resists >= PHYSICAL else _list(power.resists)} damage"
        if power.resists else "",
        f"no {_list(power.immune)} damage" if power.immune else "",
        "advantage on saves against poison, and half its damage" if power.hardy else "",
        "you cannot be poisoned" if power.unpoisoned else "",
        "magic cannot paralyze or restrain you" if power.free else "",
        f"advantage on {_list(k.capitalize() for k in power.keen)}" if power.keen else "",
        "advantage on saves against spells" if power.spell_saves else "",
        "spell attacks against you have disadvantage" if power.spell_ward else "",
        f"{power.spell_attack:+d} to spell attacks" if power.spell_attack else "",
        f"{power.spell_dc:+d} to your spell save DC" if power.spell_dc else "",
        "critical hits against you are ordinary hits" if power.no_crits else "",
        "attacks against you have disadvantage until one hurts you, then again from your next turn"
        if power.displaced else "",
        "Magic Missile cannot hurt you" if power.missile_proof else "",
        "half damage from ranged weapon attacks" if power.missile_guard else "",
        "your unarmed strikes are magical, +1 to hit, 1d8+1 slashing" if power.claws else "",
        "heavy armor does not slow you" if power.unslowed else "",
        "it does not hinder Stealth" if power.quiet else "",
        "you see in the dark" if power.darkvision else "",
        "you fly: creatures that can neither fly nor shoot attack you at a disadvantage"
        if power.flies else "",
        "you take no damage from falling" if power.lands_softly else "",
        "+2 damage with longbows and shortbows, which you can use" if power.archer else "",
    ) if line]


def works(name: str, item_type: str = "gear", resists: str = "") -> str:
    """One line on what a magic item does in this game; "" for ordinary things. A curse is
    not mentioned. `resists` is what an Armor of Vulnerability turned out to halve."""
    gear = look_up(name, item_type)
    if not gear.magic or name in HEALING_POTIONS:
        return ""
    if gear.scroll:
        spell = SPELLS[gear.scroll]
        dc, to_hit = scroll_power(spell.level)
        return (f"Read it to cast {spell.name} without a slot (save DC {dc}, {to_hit:+d} to hit). "
                "It is used up.")
    if known := potion(name):
        return f"{known.works[0].upper()}{known.works[1:]}."
    if kind := slays(name):
        return (f"Choose it when you attack with a bow. Against {kind}s a hit deals "
                f"{SLAYING.dice} more damage, half on a DC {SLAYING.dc} CON save, and the arrow "
                "is used up.").replace("undeads", "the undead").replace("feys", "the fey")
    if gear.magic in KEPT:
        return KEPT[gear.magic]
    power = gear.power
    if gear.curse and gear.curse.exposes:
        power = exposed_armor(resists)
    told = _told(power) if power else []
    if gear.curse and gear.curse.exposes and not resists:
        told = ["half damage of one physical kind"]
    if gear.charges:
        strike = gear.charges.strike
        if strike:
            told.append(f"a charge adds {strike.dice} {strike.kind} damage to a hit")
            if strike.leaves:
                told.append(
                    f"a DC {strike.leaves_dc or strike.dc} CON save keeps the target from being "
                    f"{spell_effects.DEEDS[strike.leaves].tag}")
        if gear.charges.flies:
            told.append("use it to fly until your next rest: creatures that can neither fly nor "
                        "shoot attack you at a disadvantage")
        if gear.charges.teleports:
            told.append("a charge takes the whole party to a known place at once, without "
                        "meetings on the way: choose it under Known places")
        if gear.charges.calls:
            told.append(calling.in_words(gear.charges.calls))
        if gear.charges.slot:
            told.append("gives back one spent spell slot of level 3 or lower")
        if gear.charges.casts:
            told.append("casts spells with its charges")
        if not (strike or gear.charges.slot or gear.charges.casts or gear.charges.calls
                or gear.charges.by_itself or gear.charges.flies or gear.charges.teleports):
            told.append("the charges are counted, and the story tells what they do")
    if not told:
        if item_type == "weapon":
            return "Counts as a magic weapon; the rest plays out in the story."
        return "Its magic plays out in the story."
    line = "; ".join(told)
    return f"{line[0].upper()}{line[1:]}."
