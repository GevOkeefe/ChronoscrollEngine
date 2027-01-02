"""Monsters, read from the SRD data.

The engine uses a creature's Armor Class, hit points, saves, Dexterity, XP, damage
defences, weapon-like attacks (with Multiattack), what a hit does beyond its damage, a few
traits (both in `riders.py`), its spells (`casting.py`), powers that frighten or disable
(`powers.py`), what it shoots or throws, its web, its charge and its end (`ferocity.py`) and damaging
breath weapons, and how it hides (`hiding.py`). Legendary
actions, reactions and other traits are not played out by the engine; the rulebook shows them.
"""

import re
from dataclasses import dataclass, replace

from app.rules import srd
from app.rules.casting import Casting, read_casting
from app.rules.hiding import Hiding, read_hiding
from app.rules.ferocity import Burst, Charge, read_burst, read_charge, same_weapon
from app.rules.lures import (
    Lures, read_haunting, read_lures, read_pose, read_raising, read_shapes,
)
from app.rules.calling import GIANT_FLY
from app.rules.light import creature_pierces, creature_sees_in_dark, shuns_sun
from app.rules.powers import Possession, Power, read_possession, read_power
from app.rules.riders import (
    DAMAGE_TYPES, Rider, Traits, read_harm, read_rider, read_traits, read_web,
)

_ABILITY_FIELDS = {
    "str": "strength", "dex": "dexterity", "con": "constitution",
    "int": "intelligence", "wis": "wisdom", "cha": "charisma",
}
MAX_ATTACKS = 4
_MINDLESS_KINDS = ("undead", "construct", "ooze", "plant", "elemental")
_CANNOT_SPEAK = re.compile(r"can't speak|doesn't speak|cannot speak")
# Where this game's earlier choice differs from what the data suggests.
_TEMPERAMENTS = {"skeleton": "mindless"}
# Offered to the DM as examples, weakest first.
_WELL_KNOWN = (
    "goblin", "skeleton", "wolf", "bandit", "kobold", "zombie", "giant-rat", "orc",
    "hobgoblin", "giant-spider", "ghoul", "dire-wolf", "bugbear", "brown-bear",
    "ogre", "ghast", "owlbear", "werewolf-human", "wight", "troll", "young-white-dragon",
)


@dataclass(frozen=True)
class Attack:
    name: str
    to_hit: int
    damage: tuple[tuple[str, str], ...]  # (dice, damage type)
    melee: bool = False
    ranged: bool = False  # only that, and with a weapon
    thrown: bool = False  # a spear or dagger, which also serves hand to hand
    spell: bool = False  # only for what is shot: a devil's hurled flame
    rider: Rider | None = None
    instead: "Attack | None" = None  # for whoever already suffers what this one brings
    also: Rider | None = None  # what a charge adds
    rushing: str = ""  # charge | pounce, for the log


@dataclass(frozen=True)
class Breath:
    """A limited attack that catches the whole party, such as a dragon's breath."""

    name: str
    dc: int
    ability: str  # the saving throw
    damage: tuple[tuple[str, str], ...]
    half_on_save: bool
    recharge: int | None  # a d6 of at least this restores it; None: once per fight
    rider: Rider | None = None  # a gorgon's breath turns to stone and does no damage


@dataclass(frozen=True)
class Web:
    attack: Attack
    recharge: int  # a d6 of at least this restores it


@dataclass(frozen=True)
class Rush:
    charge: Charge
    attack: Attack
    follow: Attack | None  # once more, on someone prone


@dataclass(frozen=True)
class Monster:
    key: str
    name: str
    kind: str  # beast, humanoid, undead, ...
    challenge: float
    armor_class: int
    hp: int
    attacks: tuple[Attack, ...]  # everything it does with one turn
    save_modifiers: dict[str, int]
    initiative: int
    perception: int  # passive
    intelligence: int
    temperament: str  # talks | beast | mindless
    xp: int
    vulnerabilities: frozenset[str]
    resistances: frozenset[str]
    immunities: frozenset[str]
    # The same again, but only against weapons that are not magical.
    weapon_resistances: frozenset[str]
    weapon_immunities: frozenset[str]
    condition_immunities: frozenset[str]
    about: str  # a few words for the Dungeon Master
    # The armor it wears and the names of its attacks; loot picks the real objects.
    gear: tuple[str, ...] = ()
    breath: Breath | None = None
    gaze: Rider | None = None  # it turns whom the creature attacks to stone
    traits: Traits = Traits()
    casting: Casting | None = None
    shots: tuple[Attack, ...] = ()  # one turn of shooting or throwing, from afar
    web: Web | None = None
    power: Power | None = None
    possession: Possession | None = None
    flies: bool = False
    sees_in_dark: bool = False
    pierces: frozenset[str] = frozenset()  # magical darkness, fog: what does not blind it
    shuns_sun: bool = False  # disadvantage on attacks in sunlight
    grows: bool = False  # a duergar: once a fight, twice the size and the weapon dice
    lures: Lures = Lures()
    bite: Attack | None = None  # a vampire's, for those who cannot or will not resist it
    raises: tuple[str, str] | None = None  # a wraith: the action, and what it calls
    changes_to: str = ""  # a lycanthrope's other form, once it is hurt
    dies_as: str = ""  # and the one it falls back into
    poses_as: str = ""  # the plain animal it looks like until then
    haunts: str = ""  # a night hag: the maximum hit points that a night of her dreams costs
    rush: Rush | None = None
    rampage: Attack | None = None  # on somebody else, once its victim is down
    burst: Burst | None = None
    size: str = "medium"  # tiny | small | medium | large | huge | gargantuan
    subtype: str = ""  # demon, goblinoid, ...
    stealth: int | None = None  # its skill; None: it does not lie in wait
    hiding: Hiding = Hiding()

    def defence(self, damage_type: str, magical: bool) -> str | None:
        """How it takes this damage: "immune", "resistant", "vulnerable" or None."""
        if damage_type in self.immunities:
            return "immune"
        # Only the Magic Weapon spell makes a weapon magical here, so immunity to
        # ordinary weapons just halves their damage: otherwise some fights never end.
        ordinary = self.weapon_resistances | self.weapon_immunities
        if damage_type in self.resistances or (not magical and damage_type in ordinary):
            return "resistant"
        return "vulnerable" if damage_type in self.vulnerabilities else None

    @property
    def called(self) -> tuple[str, ...]:
        """The names a story uses: "Werewolf" rather than "Werewolf, Hybrid Form"."""
        if self.poses_as:
            return (self.poses_as.replace("-", " ").title(),)
        name = re.sub(r" \(.*\)$|, [\w ]+ Form$", "", self.name)
        if "'" in name:  # the one creature with more than one spelling
            return name, "Will-o'-the-Wisp"
        return tuple(name.split("/"))


def _damage(action: dict) -> tuple[tuple[str, str], ...]:
    parts = []
    for entry in action.get("damage", []):
        if "from" in entry:  # a choice of damage: take the first
            entry = entry["from"]["options"][0]
        if "damage_dice" in entry:
            kind = entry.get("damage_type", {}).get("index", "")
            parts.append((entry["damage_dice"], kind))
    return tuple(parts)


# "Claw (Fiend Form Only)": nobody needs to read that in the log.
_FORM = re.compile(r" \([\w ,-]*Form Only\)")


def _usable(record: dict) -> dict[str, Attack]:
    """Its attacks by name, one of each."""
    return {
        _FORM.sub("", a["name"]).lower(): Attack(
            _FORM.sub("", a["name"]), a["attack_bonus"], _damage(a),
            melee="melee" in a.get("desc", "").split(":")[0].lower(),
            ranged=a.get("desc", "").lower().startswith("ranged weapon attack"),
            rider=read_rider(a.get("desc", "")),
        )
        for a in record.get("actions", [])
        if "attack_bonus" in a and (_damage(a) or read_harm(a.get("desc", "")))
    }


def _rush(record: dict) -> Rush | None:
    charge, usable = read_charge(record), _usable(record).values()
    if charge is None:
        return None
    attack, follow = (
        next((a for a in usable if name and same_weapon(name, a.name)), None)
        for name in (charge.weapon, charge.follow)
    )
    return Rush(charge, attack, follow) if attack else None


def _rampage(record: dict) -> Attack | None:
    if not any(a["name"] == "Rampage" for a in record.get("special_abilities", [])):
        return None
    return _usable(record).get("bite")


def _turn_attacks(record: dict) -> tuple[Attack, ...]:
    actions, usable = record.get("actions", []), _usable(record)
    if not usable:
        return ()
    multi = next((a for a in actions if "multiattack_type" in a), None)
    planned: list[dict] = []
    usual: list[dict] = []

    def named(step: dict) -> Attack | None:
        return usable.get(_FORM.sub("", str(step.get("action_name", ""))).lower())

    if multi and multi["multiattack_type"] == "actions":
        planned = multi.get("actions", [])
    elif multi:
        plans = [o.get("items", [o]) for o in multi["action_options"]["from"]["options"]]
        # A vampire bites only whom it holds, which the fight itself decides (`Monster.bite`).
        plans = [plan for plan in plans if not any(
            (a := named(step)) and a.rider and a.rider.feeds for step in plan)]
        usual = plans[0]
        # Rather the one with harm that lasts: a wight drains life in place of one blow.
        planned = next((
            plan for plan in plans
            if any((a := named(step)) and a.rider and a.rider.harm for step in plan)
        ), usual)
    attacks: list[Attack] = []
    for step in planned:
        attack = named(step)
        if attack:
            if not attack.damage:  # a lamia's touch, or else her dagger
                attack = replace(attack, instead=next(
                    (a for s in usual if s not in planned and (a := named(s))), None))
            count = str(step.get("count", 1))
            attacks += [attack] * (int(count) if count.isdigit() else 1)
    if attacks:
        return tuple(attacks[:MAX_ATTACKS])
    # One attack a turn: a ghoul claws and a constrictor squeezes rather than bite.
    return (next(
        (a for a in usable.values() if a.melee and a.rider), next(iter(usable.values()))
    ),)


_AFAR = re.compile(r"^(melee or )?ranged (weapon|spell) attack", re.IGNORECASE)


def _shots(record: dict) -> tuple[Attack, ...]:
    """What the creature does with a turn at a distance, as its Multiattack says."""
    actions, usable = record.get("actions", []), {}
    for action in actions:
        afar = _AFAR.match(action.get("desc", ""))
        if afar and "attack_bonus" in action and _damage(action):
            usable[action["name"].lower()] = Attack(
                action["name"], action["attack_bonus"], _damage(action),
                ranged=afar[2].lower() == "weapon", thrown=bool(afar[1]),
                spell=afar[2].lower() == "spell", rider=read_rider(action["desc"]),
            )
    if not usable:
        return ()
    multi = next((a for a in actions if "multiattack_type" in a), {})
    for option in multi.get("action_options", {}).get("from", {}).get("options", []):
        name = str(option.get("action_name", "")).lower()
        if option.get("type") == "ranged" and name in usable:
            return (usable[name],) * min(int(option["count"]), MAX_ATTACKS)
    # One shot a turn, rather with a bow than with a spear it would have to throw.
    return (min(usable.values(), key=lambda a: a.thrown),)


def _web(record: dict) -> Web | None:
    for action in record.get("actions", []):
        rider = read_web(action.get("desc", "")) if "attack_bonus" in action else None
        if rider:
            return Web(Attack(action["name"], action["attack_bonus"], (), ranged=True,
                              rider=rider), action["usage"]["min_value"])
    return None


def _breath(record: dict) -> Breath | None:
    """The first limited-use action that damages everyone caught in it."""
    for action in record.get("actions", []):
        usage = action.get("usage")
        if not usage or "each creature" not in action.get("desc", "").lower():
            continue
        # A choice of breaths: take the first that deals damage.
        choices = action.get("options", {}).get("from", {}).get("options", [action])
        for choice in choices:
            if "dc" in choice and _damage(choice):
                return Breath(
                    name=choice["name"],
                    dc=choice["dc"]["dc_value"],
                    ability=choice["dc"]["dc_type"]["index"],
                    damage=_damage(choice),
                    half_on_save=choice["dc"].get("success_type") == "half",
                    recharge=usage.get("min_value"),
                )
    return None


def _petrifying_breath(record: dict) -> Breath | None:
    for action in record.get("actions", []):
        rider = read_harm(action["desc"]) if action.get("usage") else None
        if rider and rider.harm == "stone":
            return Breath(
                name=action["name"], dc=rider.dc, ability=rider.ability, damage=(),
                half_on_save=False, recharge=action["usage"].get("min_value"), rider=rider,
            )
    return None


def _gaze(record: dict) -> Rider | None:
    return next((
        read_harm(a["desc"]) for a in record.get("special_abilities", [])
        if a["name"] == "Petrifying Gaze"
    ), None)


def _temperament(record: dict) -> str:
    if record["index"] in _TEMPERAMENTS:
        return _TEMPERAMENTS[record["index"]]
    intelligence = record["intelligence"]
    languages = record.get("languages", "")
    if record["type"] in _MINDLESS_KINDS and intelligence <= 7:
        return "mindless"
    if languages and intelligence > 4 and not _CANNOT_SPEAK.search(languages):
        return "talks"
    return "mindless" if intelligence <= 1 else "beast"


def _defences(entries: list[str]) -> tuple[frozenset[str], frozenset[str]]:
    """Split into (always applies, applies only to non-magical weapons)."""
    always = {e for e in entries if e in DAMAGE_TYPES}
    weapons = {
        kind for e in entries if "nonmagical" in e for kind in DAMAGE_TYPES if kind in e
    }
    return frozenset(always), frozenset(weapons)


def _stealth(record: dict, dexterity: int) -> int | None:
    for entry in record.get("proficiencies", []):
        if entry["proficiency"]["index"] == "skill-stealth":
            return entry["value"]
    # A doppelganger has no such skill, but lives by surprise.
    return dexterity if any(a["name"] == "Ambusher" for a in record.get(
        "special_abilities", [])) else None


def _monster(record: dict) -> Monster:
    # The same formula as the characters' ability modifiers.
    modifiers = {short: (record[full] - 10) // 2 for short, full in _ABILITY_FIELDS.items()}
    saves = dict(modifiers)
    for entry in record.get("proficiencies", []):
        index = entry["proficiency"]["index"]
        if index.startswith("saving-throw-"):
            saves[index.removeprefix("saving-throw-")] = entry["value"]
    resistances, weapon_resistances = _defences(record["damage_resistances"])
    immunities, weapon_immunities = _defences(record["damage_immunities"])
    shapes = read_shapes(record)
    return Monster(
        key=record["index"],
        name=record["name"],
        kind=record["type"],
        challenge=record["challenge_rating"],
        armor_class=record["armor_class"][0]["value"],
        hp=record["hit_points"],
        attacks=_turn_attacks(record),
        save_modifiers=saves,
        initiative=modifiers["dex"],
        perception=record["senses"]["passive_perception"],
        intelligence=record["intelligence"],
        temperament=_temperament(record),
        xp=record["xp"],
        vulnerabilities=_defences(record["damage_vulnerabilities"])[0],
        resistances=resistances,
        immunities=immunities,
        weapon_resistances=weapon_resistances,
        weapon_immunities=weapon_immunities,
        condition_immunities=frozenset(c["index"] for c in record["condition_immunities"]),
        about=f"{record['size'].lower()} {record['type']}, {record['alignment']}",
        breath=_breath(record) or _petrifying_breath(record),
        gaze=_gaze(record),
        traits=read_traits(record),
        casting=read_casting(record),
        shots=_shots(record),
        web=_web(record),
        power=read_power(record),
        possession=read_possession(record),
        flies="fly" in record["speed"],
        sees_in_dark=creature_sees_in_dark(record),
        pierces=creature_pierces(record),
        shuns_sun=shuns_sun(record),
        grows=any(a["name"] == "Enlarge" for a in record.get("actions", [])),
        lures=read_lures(record),
        bite=next((a for a in _usable(record).values() if a.rider and a.rider.feeds), None),
        raises=read_raising(record),
        changes_to=shapes[0],
        dies_as=shapes[1],
        poses_as=read_pose(record),
        haunts=read_haunting(record),
        rush=_rush(record),
        rampage=_rampage(record),
        burst=read_burst(record),
        size=record["size"].lower(),
        subtype=record.get("subtype", ""),
        stealth=_stealth(record, modifiers["dex"]),
        hiding=read_hiding(record),
        gear=tuple(dict.fromkeys([
            *(worn["name"] for ac in record["armor_class"] for worn in ac.get("armor", [])),
            *(a["name"] for a in record.get("actions", []) if "attack_bonus" in a),
        ])),
    )


# Every creature, for companions; some of these cannot attack.
ALL_MONSTERS: dict[str, Monster] = {m.key: m for m in map(_monster, [
    *srd.load("Monsters"), GIANT_FLY])}
# Creatures with no attack the engine can play never turn up as enemies.
MONSTERS: dict[str, Monster] = {k: m for k, m in ALL_MONSTERS.items() if m.attacks}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower().replace("'", "")).strip("-")


_BY_SLUG = {_slug(m.name): m for m in MONSTERS.values()} | {
    _slug(key): m for key, m in MONSTERS.items()
}


def _short_names() -> dict[str, Monster]:
    """What a story calls a creature, where its record has a longer name. "Werewolf" is one
    in human form, "succubus" half of a name."""
    short = {}
    for key, monster in MONSTERS.items():
        kind, _, form = key.rpartition("-")
        if form in ("human", kind):
            short[kind] = monster
        for name in monster.called:
            short.setdefault(_slug(name), monster)
    return short


_BY_SLUG = _short_names() | _BY_SLUG


def find_monster(ref: str) -> Monster | None:
    """Look a creature up by key or name, however it is spelled out."""
    return _BY_SLUG.get(_slug(ref))


def max_challenge(party_level: int) -> int:
    """The strongest creature the DM may bring in (this game's own limit)."""
    return max(2, party_level + 1)


def examples(party_level: int, most_xp: float = float("inf")) -> list[str]:
    """Well-known creatures within the challenge limit, and worth no more than this."""
    limit = max_challenge(party_level)
    return [k for k in _WELL_KNOWN if k in MONSTERS and MONSTERS[k].challenge <= limit
            and MONSTERS[k].xp <= most_xp]
