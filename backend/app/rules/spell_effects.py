"""What the lasting spells do to the dice: pure data, read by `game/magic.py`.

Concentration, casting time and saving throw follow the 2014 SRD (a test compares them
with the data). Hex is not in the SRD data, so its line follows the published rules.
"""

from dataclasses import dataclass
from typing import Literal

OTHERWORLDLY = frozenset({"aberration", "celestial", "elemental", "fey", "fiend", "undead"})
CURABLE = ("blinded", "deafened", "paralyzed", "poisoned")  # by Lesser Restoration


@dataclass(frozen=True)
class SpellEffect:
    aim: Literal["self", "ally", "enemy"]
    tag: str  # one word for whoever is under it
    about: str  # what it does, for the players and the Dungeon Master
    # minutes: ten rounds or the end of the fight; hour: any rest; day: a long rest.
    lasts: Literal["instant", "minutes", "hour", "day"] = "minutes"
    concentration: bool = True
    bonus_action: bool = False
    count: int = 1  # how many it reaches; 0 is everyone on that side
    more_per_slot: int = 0  # further targets for each slot level above the spell's own
    # On the target's own rolls.
    roll_die: str = ""  # attack rolls and saving throws
    roll_sign: int = 1
    check_die: str = ""  # one ability check, which ends the spell
    weapon_bonus: int = 0  # to hit and to damage
    advantage_on: tuple[str, ...] = ()  # saving throws
    extra_strikes: int = 0
    # Extra damage: on the target's weapon hits, or for a mark on the caster's hits.
    extra_damage: str = ""
    damage_type: str = ""  # "" is the weapon's own
    mark: bool = False
    weapon_only: bool = True
    # Armor class.
    ac: int = 0
    ac_floor: int = 0
    unarmored_base: int = 0
    # Attacks against the target.
    veiled: bool = False  # disadvantage
    veiled_from: frozenset[str] = frozenset()  # only from these kinds (empty: everyone)
    hidden: bool = False  # advantage on its own attacks; attacking or casting ends the spell
    # What a creature suffers.
    save: str = ""
    saves_again: bool = False  # at the end of each of its turns
    condition: str = ""  # creatures immune to it are not affected
    only: str = ""  # a creature type
    exposed: bool = False  # attacks against it have advantage
    hampered: bool = False  # its attacks have disadvantage
    snared: bool = False  # disadvantage on Dexterity saves
    loses_turn: bool = False
    helpless: bool = False  # fails STR and DEX saves; melee hits are critical
    wakes: bool = False  # damage ends it


EFFECTS: dict[str, SpellEffect] = {
    # The party's rolls
    "bless": SpellEffect(
        "ally", "blessed", "+1d4 to attack rolls and saving throws, for up to three",
        count=3, more_per_slot=1, roll_die="1d4"),
    "guidance": SpellEffect("ally", "guided", "+1d4 to the next ability check", check_die="1d4"),
    "magic_weapon": SpellEffect(
        "ally", "armed", "+1 to hit and damage with weapons, which count as magical",
        lasts="hour", bonus_action=True, weapon_bonus=1),
    "divine_favor": SpellEffect(
        "self", "favored", "+1d4 radiant damage on weapon hits",
        bonus_action=True, extra_damage="1d4", damage_type="radiant"),
    # The party's defence
    "shield_of_faith": SpellEffect(
        "ally", "shielded", "+2 to armor class", bonus_action=True, ac=2),
    "mage_armor": SpellEffect(
        "ally", "warded", "armor class 13 + DEX while wearing no armor",
        lasts="day", concentration=False, unarmored_base=13),
    "barkskin": SpellEffect(
        "ally", "barkskinned", "armor class is at least 16", lasts="hour", ac_floor=16),
    "blur": SpellEffect("self", "blurred", "attacks against you have disadvantage", veiled=True),
    "protection_from_evil": SpellEffect(
        "ally", "protected",
        "aberrations, celestials, elementals, fey, fiends and undead attack with disadvantage",
        veiled=True, veiled_from=OTHERWORLDLY),
    "haste": SpellEffect(
        "ally", "hasted", "+2 to armor class, advantage on DEX saves, one more attack",
        ac=2, advantage_on=("dex",), extra_strikes=1),
    "invisibility": SpellEffect(
        "ally", "invisible",
        "attacks with advantage, is attacked with disadvantage; attacking or casting ends it",
        lasts="hour", more_per_slot=1, veiled=True, hidden=True),
    # The party's health
    "aid": SpellEffect(
        "ally", "aided", "+5 current and maximum hit points, for up to three",
        lasts="day", concentration=False, count=3),
    "false_life": SpellEffect(
        "self", "bolstered", "1d4+4 temporary hit points",
        lasts="instant", concentration=False),
    "lesser_restoration": SpellEffect(
        "ally", "restored", "ends blindness, deafness, paralysis or poisoning",
        lasts="instant", concentration=False),
    # One enemy
    "hunters_mark": SpellEffect(
        "enemy", "marked", "+1d6 damage on your weapon hits against it",
        lasts="hour", bonus_action=True, mark=True, extra_damage="1d6"),
    "hex": SpellEffect(
        "enemy", "hexed", "+1d6 necrotic damage on your hits against it",
        lasts="hour", bonus_action=True, mark=True, weapon_only=False,
        extra_damage="1d6", damage_type="necrotic"),
    "hold_person": SpellEffect(
        "enemy", "held", "a humanoid loses its turns, and melee hits on it are critical",
        more_per_slot=1, save="wis", saves_again=True, condition="paralyzed", only="humanoid",
        exposed=True, loses_turn=True, helpless=True),
    "blindness_deafness": SpellEffect(
        "enemy", "blinded", "it attacks with disadvantage and is attacked with advantage",
        concentration=False, more_per_slot=1, save="con", saves_again=True,
        condition="blinded", exposed=True, hampered=True),
    # Several enemies
    "bane": SpellEffect(
        "enemy", "baned", "-1d4 to attack rolls and saving throws, for up to three",
        count=3, more_per_slot=1, save="cha", roll_die="1d4", roll_sign=-1),
    "entangle": SpellEffect(
        "enemy", "entangled", "they attack with disadvantage and are attacked with advantage",
        count=0, save="str", condition="restrained", exposed=True, hampered=True, snared=True),
    "faerie_fire": SpellEffect(
        "enemy", "outlined", "attacks against them have advantage",
        count=0, save="dex", exposed=True),
    "hypnotic_pattern": SpellEffect(
        "enemy", "entranced", "they lose their turns until harmed",
        count=0, save="wis", condition="charmed", loses_turn=True, wakes=True),
    "sleep": SpellEffect(
        "enemy", "asleep", "sleep until harmed; takes 5d8 hit points of creatures, weakest first",
        concentration=False, count=0, condition="charmed", exposed=True, loses_turn=True,
        helpless=True, wakes=True),
}
