"""What an item name means: its statistics, damage type and description.

Equipment works as the engine's rules allow. A magic weapon or suit of armor is named
after its magic and its kind: "Longsword, +1", "Flame Tongue (Greatsword)". What magic
does is in `rules/gear.py`.
"""

import re
from functools import cache

from app.rules import srd
from app.rules.equipment import SHOP, ShopItem
from app.rules.spells import SPELLS, SUMMONING_SPELLS, Spell
from app.rules.srd import key_for

MAX_DESCRIPTION = 1800
MAX_NAME = 60
HEALING_POTIONS = {
    "Potion of Healing": "2d4+2",
    "Potion of Greater Healing": "4d4+4",
    "Potion of Superior Healing": "8d4+8",
    "Potion of Supreme Healing": "10d4+20",
}
COPPER = {"cp": 1, "sp": 10, "ep": 50, "gp": 100, "pp": 1000}
# The app's name for something the data calls by another.
_ALIASES = {
    "rope": "Rope, hempen (50 feet)",
    "lantern": "Lantern, hooded",
    "studded leather": "Studded Leather Armor",
}
# Staffs are fought with as quarterstaffs.
STAFF = "Quarterstaff"
# The weakest creature that carries magic of each rarity, and the lowest level at which the
# AI may hand it out. Artifacts are never found.
MAGIC_FROM_CHALLENGE = {
    "common": 1, "uncommon": 1, "rare": 3, "very rare": 5, "legendary": 10,
}
_SWORDS = ("greatsword", "longsword", "rapier", "scimitar", "shortsword")
_SLASHING = ("greatsword", "longsword", "scimitar")
_KIND = re.compile(r"^(weapon|armor) \((.+?)\)")
_PLUS = re.compile(r"^(?:\+([1-3]) (.+?)|(.+?),? \+([1-3]))$")
_FAMILY = re.compile(r"^(.+) \((.+)\)$")
_SCROLL = re.compile(r"^(?:spell )?scroll (?:of |\()(.+?)\)?$")
# The scrolls of each spell level the engine knows, as the data names them.
SCROLLS = ("spell scroll (cantrip)", "spell scroll (1st)", "spell scroll (2nd)",
           "spell scroll (3rd)")
_RESISTANT = re.compile(r"^armor of \w+ resistance$")


def _magic() -> dict[str, dict]:
    found: dict[str, dict] = {}
    for record in srd.load("Magic-Items"):
        name = record["name"].lower()
        # A name can head a family and be one of its members: keep the member.
        if name not in found or found[name]["rarity"]["name"] == "Varies":
            found[name] = record
    return found


MAGIC_ITEMS = _magic()


@cache
def _equipment() -> dict[str, dict]:
    """Equipment by lower-case name; the 2024 entry wins when it says more."""
    found = {r["name"].lower(): dict(r) for r in srd.load("Equipment")}
    for record in srd.load("Equipment", "2024"):
        entry = found.setdefault(record["name"].lower(), {})
        entry |= {k: v for k, v in record.items() if v}
    return found


def _record(name: str) -> dict | None:
    wanted = name.strip().lower()
    return _equipment().get(_ALIASES.get(wanted, wanted).lower())


def equipment_records() -> tuple[dict, ...]:
    return tuple(_equipment().values())


def _names(entries: list[dict]) -> str:
    return ", ".join(e["name"] for e in entries)


def _distance(span: dict) -> str:
    return "/".join(str(span[k]) for k in ("normal", "long") if k in span) + " ft."


def _use(use: dict) -> str:
    """Something a tool can do, with the check it takes (not every one has a number)."""
    check = use.get("dc")
    if not check:
        return use["name"]
    value = f"DC {check['dc_value']} " if "dc_value" in check else ""
    return f"{use['name']} ({value}{check['dc_type']['name']})"


def item_facts(record: dict) -> list[str]:
    """Everything the data says about a piece of equipment besides its description."""
    facts: list[tuple[str, object]] = []
    categories = [
        record["equipment_category"]["name"] if "equipment_category" in record else "",
        _names(record.get("equipment_categories", [])),
        record.get("category_range", ""),
        record.get("armor_category", ""),
        *(record[k]["name"] if isinstance(record.get(k), dict) else record.get(k, "")
          for k in ("gear_category", "tool_category", "vehicle_category")),
    ]
    listed = ", ".join(dict.fromkeys(c for c in categories if c))
    facts.append(("Category", listed))
    if "cost" in record:
        facts.append(("Cost", f"{record['cost']['quantity']} {record['cost']['unit']}"))
    if "weight" in record:
        facts.append(("Weight", f"{record['weight']} lb"))
    if "damage" in record:
        for label, key in (("Damage", "damage"), ("Two-handed", "two_handed_damage")):
            if key in record:
                hurt = record[key]
                facts.append((label, f"{hurt['damage_dice']} "
                                     f"{hurt['damage_type']['name'].lower()} damage"))
    if "armor_class" in record:
        armor = record["armor_class"]
        value = str(armor["base"])
        if armor.get("dex_bonus"):
            limit = armor.get("max_bonus")
            value += f" + Dex{f' (max {limit})' if limit else ''}"
        facts.append(("Armor Class", value))
    if "range" in record:
        facts.append(("Range", _distance(record["range"])))
    if "throw_range" in record:
        facts.append(("Thrown", _distance(record["throw_range"])))
    facts.append(("Properties", _names(record.get("properties", []))))
    if "mastery" in record:
        facts.append(("Mastery", record["mastery"]["name"]))
    if record.get("str_minimum"):
        facts.append(("Strength needed", record["str_minimum"]))
    if record.get("stealth_disadvantage"):
        facts.append(("Stealth", "disadvantage"))
    for label, key in (("Takes to don", "don_time"), ("Takes to doff", "doff_time"),
                       ("Capacity", "capacity"), ("Pack of", "quantity")):
        facts.append((label, record.get(key)))
    if "speed" in record:
        facts.append(("Speed", f"{record['speed']['quantity']} {record['speed']['unit']}"))
    contents = ", ".join(
        f"{c.get('quantity', 1)} × {(c.get('item') or c)['name']}"
        for c in record.get("contents", [])
    )
    facts.append(("Contains", contents))
    for label, key in (("Ammunition", "ammunition"), ("Ability", "ability"),
                       ("Storage", "storage"), ("Holds", "container")):
        value = record.get(key)
        if isinstance(value, list):  # packs list their contents here as well
            value = ", ".join(
                f"{v['quantity']} × {v['name']}" if "quantity" in v else v["name"]
                for v in value
            )
        facts.append((label, value.get("name") if isinstance(value, dict) else value))
    facts.append(("Can craft", _names(record.get("craft", []))))
    facts.append(("Use", "; ".join(map(_use, record.get("utilize", [])))))
    notes = [*record.get("notes", []), *record.get("special", [])]
    facts.append(("Notes", " ".join(notes)))
    return [f"**{label}:** {value}" for label, value in facts if value]


def _explained(record: dict) -> list[str]:
    """What a weapon's properties and mastery mean."""
    properties = {p["index"]: p for p in srd.load("Weapon-Properties")}
    masteries = {m["index"]: m for m in srd.load("Weapon-Mastery-Properties", "2024")}
    refs = [(properties, p) for p in record.get("properties", [])]
    if "mastery" in record:
        refs.append((masteries, record["mastery"]))
    return [
        f"{ref['name']}: {srd.text(table[ref['index']])}"
        for table, ref in refs if ref["index"] in table
    ]


def _shop(name: str) -> ShopItem | None:
    """An ordinary weapon or armor by its name, or None."""
    wanted = name.strip().lower()
    return next((
        i for i in SHOP.values() if i.item_type in ("weapon", "armor")
        and wanted in (i.name.lower(), _ALIASES.get(i.name.lower(), "").lower())
    ), None)


@cache
def bases(magic_name: str) -> tuple[ShopItem, ...]:
    """The kinds of weapon or armor that can carry this magic, from its first line."""
    record = MAGIC_ITEMS[magic_name]
    if record["equipment_category"]["index"] == "staff":
        return (_shop(STAFF),)
    found = _KIND.match(srd.text(record).lower())
    if not found:
        return ()
    kind, what = found.groups()
    if kind == "armor" and ("light" in what or "medium" in what):
        return tuple(
            i for i in SHOP.values() if i.properties.get("armor", "shield") in what
            and not (i.name == "Hide Armor" and "not hide" in what)
        )
    if what == "any":
        return tuple(i for i in SHOP.values() if i.item_type == "weapon")
    if "sword" in what or "axe" in what:
        if what.startswith("any"):
            swords = _SLASHING if "slashing" in what else _SWORDS if "sword" in what else ()
            return tuple(
                i for i in SHOP.values() if i.item_type == "weapon"
                and (i.key in swords or "axe" in what and i.key.endswith("axe"))
            )
    one = _shop(what) or _shop(f"{what} armor")
    return (one,) if one else ()


_BY_NAME = {s.name.lower(): s for s in SPELLS.values() if s.classes}


def scroll_spell(name: str) -> Spell | None:
    """The spell on a scroll: "Spell Scroll (Fireball)" or "Scroll of Fireball"."""
    found = _SCROLL.match(" ".join(name.lower().split()))
    return _BY_NAME.get(found[1]) if found else None


@cache
def scroll_pool(level: int) -> tuple[Spell, ...]:
    """The spells a scroll of this level may hold when the server picks one."""
    return tuple(
        s for s in _BY_NAME.values()
        if s.level == level and not s.reaction and s.key not in SUMMONING_SPELLS
    )


def scroll_name(spell: Spell) -> str:
    return f"Spell Scroll ({spell.name})"


SLAYER = "arrow of slaying"


@cache
def magic_parts(name: str) -> tuple[str, ShopItem | None]:
    """The magic of a name (a key of MAGIC_ITEMS, or "") and the real thing that carries it."""
    wanted = " ".join(name.lower().split())
    if wanted in MAGIC_ITEMS:
        kinds = bases(wanted)
        return wanted, kinds[0] if len(kinds) == 1 else None
    if spell := scroll_spell(wanted):
        return SCROLLS[spell.level], None
    if found := _PLUS.match(wanted):
        base = _shop(found[2] or found[3])
        if base:
            return f"{base.item_type}, +{found[1] or found[4]}", base
    if wanted.startswith(f"{SLAYER} ("):  # of a kind of creature
        return SLAYER, None
    if found := _FAMILY.match(wanted):
        magic = "armor of resistance" if _RESISTANT.match(found[1]) else found[1]
        base = _shop(found[2])
        if magic in MAGIC_ITEMS and base in bases(magic):
            return magic, base
    return "", None


def stock(name: str) -> ShopItem | None:
    """Real statistics for equipment, magic weapons and armor, and healing potions, or None."""
    wanted = name.strip().lower()
    magic, base = magic_parts(name)
    if magic and base:
        name = name.strip()
        return ShopItem(key_for(name), name, base.item_type, 0, dict(base.properties))
    if spell := scroll_spell(name):
        name = scroll_name(spell)
        return ShopItem(key_for(name), name, "gear", 0)
    if wanted == "staff":
        wanted = STAFF.lower()
    for item in SHOP.values():
        listed = item.name.lower()
        other = _ALIASES.get(listed, listed).lower()  # the data's name for it
        if wanted in (listed, other) or item.key == key_for(wanted):
            return item
    for potion, dice in HEALING_POTIONS.items():
        if potion.lower() == wanted:
            return ShopItem(key_for(potion), potion, "potion", 0, {"healing": dice})
    record = _record(name)
    # Weapons and armor the shop does not stock have no statistics to give.
    if record and "damage" not in record and "armor_class" not in record:
        return ShopItem(key_for(record["name"]), record["name"], "gear", 0)
    return None


def damage_type(name: str) -> str | None:
    """What kind of damage a weapon of this name deals."""
    record = _record(name)
    return record["damage"]["damage_type"]["index"] if record and "damage" in record else None


@cache
def description(name: str, curse_known: bool = False) -> str:
    """A short account of an item, or "" if the data has none. It keeps quiet about a
    curse that nobody has noticed yet."""
    magic, base = magic_parts(name)
    if magic:
        words = srd.text(MAGIC_ITEMS[magic])
        if not curse_known:
            words = words.split("\n***Curse.***")[0]
        if spell := scroll_spell(name):
            words = f"{spell.name}: {spell.description}\n{words}"
        if base:
            facts = "\n".join(f.replace("**", "") for f in item_facts(_record(base.name)))
            words = f"{words}\n{facts}"
    else:
        record = _record(name)
        if not record:
            return ""
        words = "\n".join(filter(None, [
            *(fact.replace("**", "") for fact in item_facts(record)),
            srd.text(record), *_explained(record),
        ]))
    if len(words) > MAX_DESCRIPTION:
        words = f"{words[:MAX_DESCRIPTION].rsplit(' ', 1)[0]}…"
    return words


def magic_rarity(name: str) -> str | None:
    """"common" to "artifact" for a magic item, None for anything else."""
    magic, _ = magic_parts(name)
    return MAGIC_ITEMS[magic]["rarity"]["name"].lower() if magic else None


def magic_item(name: str) -> ShopItem | None:
    """A magic item without statistics of its own, such as a ring or a family of weapons."""
    record = MAGIC_ITEMS.get(name.strip().lower())
    if record is None:
        return None
    kind = "potion" if record["equipment_category"]["index"] == "potion" else "gear"
    return ShopItem(key_for(record["name"]), record["name"][:MAX_NAME], kind, 0, {})


@cache
def armor_drawbacks(name: str) -> tuple[bool, int]:
    """Whether armor hinders Stealth, and the Strength it asks for."""
    _, base = magic_parts(name)
    record = _record(base.name if base else name) or {}
    return bool(record.get("stealth_disadvantage")), record.get("str_minimum") or 0


def cost_cp(name: str) -> int | None:
    """The listed price of ordinary equipment, in copper pieces."""
    record = _record(name)
    if not record or "cost" not in record:
        return None
    cost = record["cost"]
    return cost["quantity"] * COPPER[cost["unit"]]


@cache
def magic_finds(rarity: str) -> tuple[ShopItem, ...]:
    """Every magic item of one rarity. Weapons and armor among them are still general:
    `gear.concrete` settles which kind is found."""
    found = []
    for record in MAGIC_ITEMS.values():
        if record["rarity"]["name"].lower() != rarity:
            continue
        name = record["name"]
        category = record["equipment_category"]["index"]
        if name in HEALING_POTIONS or magic_parts(name)[1]:
            found.append(stock(name))
        else:
            found.append(ShopItem(
                key_for(name), name[:MAX_NAME], "potion" if category == "potion" else "gear", 0,
            ))
    return tuple(found)


@cache
def supplies(max_cost_cp: int) -> tuple[ShopItem, ...]:
    """Small things that may lie about: cheap adventuring gear and tools."""
    found = []
    for record in srd.load("Equipment"):
        kind = record["equipment_category"]["index"]
        if kind not in ("adventuring-gear", "tools"):
            continue
        if record.get("gear_category", {}).get("index") == "equipment-packs":
            continue
        price = cost_cp(record["name"])
        item = stock(record["name"])
        if item and price is not None and price <= max_cost_cp:
            found.append(item)
    return tuple(found)
