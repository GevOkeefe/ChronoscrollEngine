"""The starting shop. Prices are in copper pieces (100 cp = 1 gp)."""

import re
from dataclasses import dataclass, field
from functools import cache

from app.rules import srd

STARTING_BUDGET_CP = 50 * 100


@dataclass(frozen=True)
class ShopItem:
    key: str
    name: str
    item_type: str  # weapon | armor | potion | gear
    cost_cp: int
    properties: dict = field(default_factory=dict)


def _key(name: str) -> str:
    return name.lower().replace("'", "").replace(" ", "_")


def _weapon(name: str, cost: int, damage: str, category: str, mastery: str,
            ability: str = "str", light: bool = False) -> ShopItem:
    return ShopItem(_key(name), name, "weapon", cost, {
        "weapon": _key(name), "damage": damage, "ability": ability, "category": category,
        "mastery": mastery, "light": light,
    })


def _armor(name: str, cost: int, kind: str, base: int, dex_cap: int | None) -> ShopItem:
    return ShopItem(_key(name), name, "armor", cost, {
        "armor": kind, "base": base, "dex_cap": dex_cap,
    })


def _gear(name: str, cost: int) -> ShopItem:
    return ShopItem(_key(name), name, "gear", cost)


@cache
def _traits() -> dict[frozenset[str], frozenset[str]]:
    """By the words of a weapon's name: the rulebook writes "Crossbow, light"."""
    return {
        frozenset(re.findall(r"[a-z]+", record["name"].lower())):
            frozenset(p["index"] for p in record["properties"])
        for record in srd.load("Equipment") if "weapon_category" in record
    }


def weapon_traits(key: str) -> frozenset[str]:
    """The rulebook's properties of a weapon, such as "two-handed" or "monk"."""
    return _traits().get(frozenset(key.split("_")), frozenset())


_WEAPONS = (
    _weapon("Club", 10, "1d4", "simple", "slow", light=True),
    _weapon("Dagger", 200, "1d4", "simple", "nick", "finesse", True),
    _weapon("Greatclub", 20, "1d8", "simple", "push"),
    _weapon("Handaxe", 500, "1d6", "simple", "vex", light=True),
    _weapon("Javelin", 50, "1d6", "simple", "slow"),
    _weapon("Light Hammer", 200, "1d4", "simple", "nick", light=True),
    _weapon("Mace", 500, "1d6", "simple", "sap"),
    _weapon("Quarterstaff", 20, "1d6", "simple", "topple"),
    _weapon("Sickle", 100, "1d4", "simple", "nick", light=True),
    _weapon("Spear", 100, "1d6", "simple", "sap"),
    _weapon("Dart", 5, "1d4", "simple", "vex", "finesse"),
    _weapon("Sling", 10, "1d4", "simple", "slow", "dex"),
    _weapon("Shortbow", 2500, "1d6", "simple", "vex", "dex"),
    _weapon("Light Crossbow", 2500, "1d8", "simple", "slow", "dex"),
    _weapon("Battleaxe", 1000, "1d8", "martial", "topple"),
    _weapon("Flail", 1000, "1d8", "martial", "sap"),
    _weapon("Glaive", 2000, "1d10", "martial", "graze"),
    _weapon("Greataxe", 3000, "1d12", "martial", "cleave"),
    _weapon("Greatsword", 5000, "2d6", "martial", "graze"),
    _weapon("Halberd", 2000, "1d10", "martial", "cleave"),
    _weapon("Longsword", 1500, "1d8", "martial", "sap"),
    _weapon("Maul", 1000, "2d6", "martial", "topple"),
    _weapon("Morningstar", 1500, "1d8", "martial", "sap"),
    _weapon("Rapier", 2500, "1d8", "martial", "vex", "finesse"),
    _weapon("Scimitar", 2500, "1d6", "martial", "nick", "finesse", True),
    _weapon("Shortsword", 1000, "1d6", "martial", "vex", "finesse", True),
    _weapon("Trident", 500, "1d8", "martial", "topple"),
    _weapon("Warhammer", 1500, "1d8", "martial", "push"),
    _weapon("War Pick", 500, "1d8", "martial", "sap"),
    _weapon("Whip", 200, "1d4", "martial", "slow", "finesse"),
    _weapon("Longbow", 5000, "1d8", "martial", "slow", "dex"),
)

_ARMOR = (
    _armor("Padded Armor", 500, "light", 11, None),
    _armor("Leather Armor", 1000, "light", 11, None),
    _armor("Studded Leather", 4500, "light", 12, None),
    _armor("Hide Armor", 1000, "medium", 12, 2),
    _armor("Chain Shirt", 5000, "medium", 13, 2),
    _armor("Scale Mail", 5000, "medium", 14, 2),
    _armor("Ring Mail", 3000, "heavy", 14, 0),
    ShopItem("shield", "Shield", "armor", 1000, {"armor": "shield", "bonus": 2}),
)

_SUPPLIES = (
    ShopItem("potion_of_healing", "Potion of Healing", "potion", 5000, {"healing": "2d4+2"}),
    _gear("Explorer's Pack", 1000),
    _gear("Thieves' Tools", 2500),
    _gear("Healer's Kit", 500),
    _gear("Holy Symbol", 500),
    _gear("Arcane Focus", 1000),
    _gear("Component Pouch", 2500),
    _gear("Lute", 3500),
    _gear("Rope", 100),
    _gear("Bedroll", 100),
    _gear("Rations (1 day)", 50),
    _gear("Torch", 1),
    _gear("Grappling Hook", 200),
    _gear("Lantern", 500),
    _gear("Tinderbox", 50),
    _gear("Waterskin", 20),
)

_FIREARMS = ("Musket", "Pistol")  # left out to keep the setting
_MORE_ARMOR = (
    "Chain Mail", "Breastplate", "Half Plate Armor", "Splint Armor", "Plate Armor",
)


def _cost_cp(record: dict) -> int:
    cost = record["cost"]
    return cost["quantity"] * {"cp": 1, "sp": 10, "ep": 50, "gp": 100, "pp": 1000}[cost["unit"]]


def _srd_weapons(have: set[str]) -> tuple[ShopItem, ...]:
    """Weapons in the SRD data that the list above does not spell out."""
    found = []
    for record in srd.load("Equipment", "2024"):
        name = record["name"]
        if "damage" not in record or "mastery" not in record:
            continue
        if _key(name) in have or name in _FIREARMS:
            continue
        traits = {p["index"] for p in record.get("properties", [])}
        categories = {c["index"] for c in record["equipment_categories"]}
        if "finesse" in traits:
            ability = "finesse"
        else:
            ability = "dex" if "ranged-weapons" in categories else "str"
        found.append(_weapon(
            name, _cost_cp(record), record["damage"]["damage_dice"],
            "martial" if "martial-weapons" in categories else "simple",
            record["mastery"]["index"], ability, "light" in traits,
        ))
    return tuple(found)


def _srd_armor() -> tuple[ShopItem, ...]:
    found = []
    for record in srd.load("Equipment"):
        if record["name"] not in _MORE_ARMOR:
            continue
        stats = record["armor_class"]
        cap = stats.get("max_bonus") if stats["dex_bonus"] else 0
        found.append(_armor(
            record["name"], _cost_cp(record), record["armor_category"].lower(),
            stats["base"], cap,
        ))
    return tuple(found)


_LISTED = (*_WEAPONS, *_ARMOR, *_SUPPLIES)
SHOP: dict[str, ShopItem] = {
    i.key: i
    for i in (*_LISTED, *_srd_weapons({i.key for i in _LISTED}), *_srd_armor())
}

MASTERIES: dict[str, str] = {
    "cleave": "On a hit, strike a second enemy with the weapon's dice (once per turn).",
    "graze": "A miss still deals damage equal to your ability modifier.",
    "nick": "Make one extra strike with this weapon, without your ability modifier.",
    "push": "A hit shoves the target back (narrated).",
    "sap": "A hit gives the target disadvantage on its next attack.",
    "slow": "A hit slows the target (narrated).",
    "topple": "On a hit the target saves or falls prone; attacks against it gain advantage.",
    "vex": "A hit gives you advantage on your next attack against that target.",
}
