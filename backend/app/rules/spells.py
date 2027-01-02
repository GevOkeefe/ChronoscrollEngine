"""Spell list for spell levels 0-3, with a few higher ones that only creatures cast.

kind: attack (roll to hit), save (target saves), auto (always lands), heal,
boon and hinder (they last and change the dice, see spell_effects.py),
utility (the engine spends the slot and the DM narrates the effect).
"""

import re
from dataclasses import dataclass, replace
from functools import cache

from app.rules import srd
from app.rules.spell_effects import CHOICES, EFFECTS, SUSTAINED
from app.rules.srd import key_for

# These bring a creature into play, so they are cast from the Companions panel.
SUMMONING_SPELLS = ("find_familiar", "find_steed", "animate_dead", "conjure_animals")
_CLASS_CODES = {
    "B": "bard", "C": "cleric", "D": "druid", "P": "paladin", "R": "ranger",
    "S": "sorcerer", "K": "warlock", "W": "wizard",
}


@dataclass(frozen=True)
class Spell:
    key: str
    name: str
    level: int  # 0 is a cantrip
    classes: tuple[str, ...]
    kind: str = "utility"
    dice: str = ""
    per_extra_slot: str = ""
    save_ability: str = ""
    half_on_save: bool = False
    area: bool = False  # all living enemies, or the whole party for healing
    add_ability_modifier: bool = False
    damage_type: str = ""
    description: str = ""
    # For spells that last: who they are cast on, what they do, and whether a bonus action
    # is enough.
    aim: str = ""  # self | ally | other | enemy | any
    effect: str = ""
    bonus_action: bool = False
    reaction: bool = False  # cast by the server when it helps, never as an action
    # Where the caster chooses: each option's key, label, aim and effect.
    choices: tuple[dict[str, str], ...] = ()


def _spell(level: int, name: str, codes: str, kind: str = "utility", dice: str = "",
           up: str = "", save: str = "", half: bool = False, area: bool = False,
           mod: bool = False) -> Spell:
    key = name.lower().replace("'", "").replace(" ", "_")
    return Spell(key, name, level, tuple(_CLASS_CODES[c] for c in codes), kind, dice, up,
                 save, half, area, mod)


@cache
def _schools() -> dict[str, str]:
    return {key_for(r["name"]): r["school"]["index"] for r in srd.load("Spells")}


def school(key: str) -> str:
    """The school of magic, or "" for a spell the rulebook data does not have."""
    return _schools().get(key, "")


SPELLS: dict[str, Spell] = {s.key: s for s in (
    # Cantrips
    _spell(0, "Acid Splash", "SW", "save", "1d6", save="dex", area=True),
    _spell(0, "Chill Touch", "SKW", "attack", "1d10"),
    _spell(0, "Eldritch Blast", "K", "attack", "1d10"),
    _spell(0, "Fire Bolt", "SW", "attack", "1d10"),
    _spell(0, "Poison Spray", "DSKW", "attack", "1d12"),
    _spell(0, "Produce Flame", "D", "attack", "1d8"),
    _spell(0, "Ray of Frost", "SW", "attack", "1d8"),
    _spell(0, "Sacred Flame", "C", "save", "1d8", save="dex"),
    _spell(0, "Shocking Grasp", "SW", "attack", "1d8"),
    _spell(0, "Starry Wisp", "BD", "attack", "1d8"),
    _spell(0, "Vicious Mockery", "B", "save", "1d6", save="wis"),
    _spell(0, "Druidcraft", "D"),
    _spell(0, "Guidance", "CD"),
    _spell(0, "Light", "BCSW"),
    _spell(0, "Mage Hand", "BSKW"),
    _spell(0, "Mending", "BCDSW"),
    _spell(0, "Minor Illusion", "BSKW"),
    _spell(0, "Prestidigitation", "BSKW"),
    _spell(0, "Spare the Dying", "CD", "stabilize"),
    _spell(0, "Thaumaturgy", "C"),
    # Level 1
    _spell(1, "Burning Hands", "SW", "save", "3d6", "1d6", "dex", True, True),
    _spell(1, "Chromatic Orb", "SW", "attack", "3d8", "1d8"),
    _spell(1, "Cure Wounds", "BCDPR", "heal", "2d8", "2d8", mod=True),
    _spell(1, "Dissonant Whispers", "B", "save", "3d6", "1d6", "wis", True),
    _spell(1, "Guiding Bolt", "C", "attack", "4d6", "1d6"),
    _spell(1, "Hail of Thorns", "R", "save", "1d10", "1d10", "dex", True, True),
    _spell(1, "Healing Word", "BCD", "heal", "2d4", "2d4", mod=True),
    _spell(1, "Hellish Rebuke", "K", "save", "2d10", "1d10", "dex", True),
    _spell(1, "Ice Knife", "DSW", "save", "2d6", "1d6", "dex", False, True),
    _spell(1, "Inflict Wounds", "C", "save", "2d10", "1d10", "con", True),
    _spell(1, "Magic Missile", "SW", "auto", "3d4+3", "1d4+1"),
    _spell(1, "Searing Smite", "P", "attack", "2d6", "1d6"),
    _spell(1, "Thunderwave", "BDSW", "save", "2d8", "1d8", "con", True, True),
    _spell(1, "Witch Bolt", "SKW", "attack", "2d12", "1d12"),
    _spell(1, "Absorb Elements", "DRSW"),
    _spell(1, "Armor of Agathys", "K"),
    _spell(1, "Bless", "CP"),
    _spell(1, "Charm Person", "BDSKW"),
    _spell(1, "Command", "BCP"),
    _spell(1, "Detect Magic", "BCDPRSKW"),
    _spell(1, "Disguise Self", "BSW"),
    _spell(1, "Divine Favor", "P"),
    _spell(1, "Entangle", "DR"),
    _spell(1, "Faerie Fire", "BD"),
    _spell(1, "Feather Fall", "BSW"),
    _spell(1, "Goodberry", "DR"),
    _spell(1, "Hex", "K"),
    _spell(1, "Hunter's Mark", "R"),
    _spell(1, "Longstrider", "BDRW"),
    _spell(1, "Mage Armor", "SW"),
    _spell(1, "Protection from Evil", "CPKW"),
    _spell(1, "Shield", "SW"),
    _spell(1, "Shield of Faith", "CP"),
    _spell(1, "Sleep", "BSW"),
    _spell(1, "Speak with Animals", "BDRK"),
    # Level 2
    _spell(2, "Heat Metal", "BD", "auto", "2d8", "1d8"),
    _spell(2, "Moonbeam", "D", "save", "2d10", "1d10", "con", True),
    _spell(2, "Prayer of Healing", "CP", "heal", "2d8", "1d8", area=True),
    _spell(2, "Scorching Ray", "SW", "attack", "6d6", "2d6"),
    _spell(2, "Shatter", "BSKW", "save", "3d8", "1d8", "con", True, True),
    _spell(2, "Spiritual Weapon", "C", "attack", "1d8", "1d8", mod=True),
    _spell(2, "Flaming Sphere", "DW", "save", "2d6", "1d6", "dex", True),
    _spell(2, "Flame Blade", "D", "attack", "3d6"),
    _spell(2, "Aid", "CPR"),
    _spell(2, "Darkness", "SKW"),
    _spell(2, "Hold Person", "BCDSKW"),
    _spell(2, "Invisibility", "BSKW"),
    _spell(2, "Lesser Restoration", "BCDPR"),
    _spell(2, "Misty Step", "SKW"),
    _spell(2, "Pass without Trace", "DR"),
    _spell(2, "Spike Growth", "DR"),
    _spell(2, "Suggestion", "BSKW"),
    # Level 3
    _spell(3, "Call Lightning", "D", "save", "3d10", "1d10", "dex", True),
    _spell(3, "Fireball", "SW", "save", "8d6", "1d6", "dex", True, True),
    _spell(3, "Hunger of Hadar", "K", "save", "4d6", "1d6", "dex", True, True),
    _spell(3, "Lightning Bolt", "SW", "save", "8d6", "1d6", "dex", True, True),
    _spell(3, "Mass Healing Word", "BC", "heal", "2d4", "1d4", area=True, mod=True),
    _spell(3, "Spirit Guardians", "C", "save", "3d8", "1d8", "wis", True, True),
    _spell(3, "Counterspell", "SKW"),
    _spell(3, "Dispel Magic", "BCDPSKW"),
    _spell(3, "Fly", "SKW"),
    _spell(3, "Haste", "SW"),
    _spell(3, "Hypnotic Pattern", "BSKW"),
    _spell(3, "Plant Growth", "BDR"),
    _spell(3, "Revivify", "CP", "revive"),
    # Not real spells: what a Wand of Paralysis and a Ring of the Ram do. No class learns them.
    _spell(1, "Paralyzing Ray", ""),
    _spell(1, "Spectral Ram", "", "attack", "2d10", "2d10"),
    # Only creatures cast these.
    _spell(4, "Blight", "", "save", "8d8", "1d8", "con", True),
    _spell(4, "Greater Invisibility", ""),
    _spell(4, "Ice Storm", "", "save", "2d8+4d6", "1d8", "dex", True, True),
    _spell(5, "Cone of Cold", "", "save", "8d8", "1d8", "con", True, True),
    _spell(5, "Flame Strike", "", "save", "4d6+4d6", "1d6", "dex", True, True),
)}

MAX_LISTED_LEVEL = 3
# Data names for spells already listed above under another name.
_SAME_SPELL = {"protection_from_evil_and_good": "protection_from_evil"}
# Damage types of listed spells that the SRD data lacks. (Chromatic Orb's is the
# caster's choice, which the app does not ask for, so it stays untyped.)
_DAMAGE_TYPES = {
    "starry_wisp": "radiant", "dissonant_whispers": "psychic", "hail_of_thorns": "piercing",
    "ice_knife": "cold", "searing_smite": "fire", "witch_bolt": "lightning",
    "hunger_of_hadar": "cold", "spectral_ram": "force",
}
# Spells with two kinds of damage count as the larger one, and guardian spirits as good.
_MAIN_DAMAGE = {"ice_storm": "cold", "flame_strike": "fire", "spirit_guardians": "radiant"}
# They deal damage only later, or when something sets them off.
_STORY_ONLY = {"glyph_of_warding"}
_DICE = re.compile(r"(\d+)d(\d+)(\+\d+)?")


def _combat_effect(record: dict) -> dict:
    """How the engine can play an SRD spell: an attack, a save, or only in the story."""
    damage = record.get("damage", {})
    table = damage.get("damage_at_slot_level") or damage.get("damage_at_character_level")
    level = record["level"]
    if not table or key_for(record["name"]) in _STORY_ONLY:
        return {}
    base = _DICE.fullmatch(table.get(str(level or 1), "").replace(" ", ""))
    if not base:
        return {}
    if "attack_type" in record:
        effect = {"kind": "attack"}
    elif "dc" in record:
        effect = {
            "kind": "save",
            "save_ability": record["dc"]["dc_type"]["index"],
            "half_on_save": record["dc"].get("dc_success") == "half",
            "area": "area_of_effect" in record,
        }
    else:
        return {}
    higher = _DICE.fullmatch(table.get(str(level + 1), "").replace(" ", ""))
    if level and higher and higher[2] == base[2] and int(higher[1]) > int(base[1]):
        effect["per_extra_slot"] = f"{int(higher[1]) - int(base[1])}d{base[2]}"
    return effect | {"dice": base[0]}


def spell_facts(record: dict) -> list[str]:
    """A spell's school, timing and requirements, from the SRD data."""
    school = record["school"]["name"]
    level = f"Level {record['level']}" if record["level"] else "Cantrip"
    ritual = " (ritual)" if record.get("ritual") else ""
    components = ", ".join(record["components"])
    if record.get("material"):
        components += f" ({record['material'].rstrip('.')})"
    concentration = "Concentration, " if record.get("concentration") else ""
    facts = [
        ("School", f"{school}, {level.lower()}{ritual}"),
        ("Casting time", record["casting_time"]),
        ("Range", record["range"]),
        ("Components", components),
        ("Duration", f"{concentration}{record['duration']}"),
    ]
    if "area_of_effect" in record:
        area = record["area_of_effect"]
        facts.append(("Area", f"{area['size']}-foot {area['type']}"))
    return [f"**{label}:** {value}" for label, value in facts]


def _add_srd_spells() -> None:
    """Complete the list from the SRD data and note what damage each spell deals."""
    for key, damage_type in _DAMAGE_TYPES.items():
        SPELLS[key] = replace(SPELLS[key], damage_type=damage_type)
    for record in srd.load("Spells"):
        key = key_for(record["name"])
        key = _SAME_SPELL.get(key, key)
        if record["level"] > MAX_LISTED_LEVEL and key not in SPELLS:
            continue
        if key not in SPELLS:
            classes = tuple(c["index"] for c in record["classes"])
            SPELLS[key] = Spell(
                key, record["name"], record["level"], classes, **_combat_effect(record)
            )
        text = [
            *(fact.replace("**", "") for fact in spell_facts(record)),
            srd.text(record), *record.get("higher_level", []),
        ]
        damage_type = _MAIN_DAMAGE.get(key) or (
            record.get("damage", {}).get("damage_type", {}).get("index", ""))
        SPELLS[key] = replace(
            SPELLS[key], damage_type=damage_type, description="\n".join(text),
            # What stays in the story may as well take the action.
            bonus_action=record["casting_time"] == "1 bonus action"
            and SPELLS[key].kind != "utility",
        )
    for key, effect in EFFECTS.items():
        SPELLS[key] = replace(
            SPELLS[key], kind="hinder" if effect.aim == "enemy" else "boon",
            area=effect.count == 0, aim=effect.aim, effect=effect.about,
            save_ability=effect.save, bonus_action=effect.bonus_action,
            reaction=effect.reaction,
            choices=tuple(
                {"key": option, "label": label, "aim": chosen.aim, "effect": chosen.about}
                for option, (label, chosen) in CHOICES.get(key, {}).items()
            ),
        )
    SPELLS["hellish_rebuke"] = replace(SPELLS["hellish_rebuke"], reaction=True)
    for key, effect in SUSTAINED.items():
        # Who it is cast at follows from its kind, unless casting alone harms nobody.
        SPELLS[key] = replace(
            SPELLS[key], aim="self" if effect.waits else "", effect=effect.about)


_add_srd_spells()
