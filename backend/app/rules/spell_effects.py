"""What the lasting spells do to the dice: pure data, read by `game/magic.py`.

Concentration, casting time and saving throw follow the 2014 SRD (a test compares them
with the data). Hex and Armor of Agathys are not in the SRD data, so their lines follow
the published rules. Web lasts as long as a fight here, not an hour.
"""

from dataclasses import dataclass
from typing import Literal

OTHERWORLDLY = frozenset({"aberration", "celestial", "elemental", "fey", "fiend", "undead"})
CURABLE = ("blinded", "deafened", "paralyzed", "poisoned")  # by Lesser Restoration


@dataclass(frozen=True)
class SpellEffect:
    aim: Literal["self", "ally", "other", "enemy"]  # other: an ally, not the caster
    tag: str  # one word for whoever is under it
    about: str  # what it does, for the players and the Dungeon Master
    # minutes: ten rounds or the end of the fight; hour: any rest; day: a long rest.
    lasts: Literal["instant", "minutes", "hour", "day"] = "minutes"
    rounds: int = 10  # for minutes: ends as the caster's turn begins for this many times
    concentration: bool = True
    bonus_action: bool = False
    reaction: bool = False  # never cast as an action
    count: int = 1  # how many it reaches; 0 is everyone on that side
    more_per_slot: int = 0  # further targets for each slot level above the spell's own
    # On the target's own rolls.
    roll_die: str = ""  # attack rolls and saving throws
    roll_sign: int = 1
    check_die: str = ""  # one ability check, which ends the spell
    weapon_bonus: int = 0  # to hit and to damage
    advantage_on: tuple[str, ...] = ()  # saving throws; "death" for death saves
    save_die: str = ""  # one saving throw, which ends the spell
    save_bonus: int = 0
    save_only: str = ""  # the bonus counts for this ability alone
    aims: bool = False  # advantage on one attack, which ends the spell
    extra_strikes: int = 0
    mighty: bool = False  # advantage on Strength checks
    strength: int = 0  # the score, unless the natural one is higher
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
    images: int = 0  # attacks may strike one of these instead
    turns_away: bool = False  # attackers must save or choose another target
    thorns: bool = False  # cold damage to melee attackers while its temporary HP last
    halves: bool = False  # resistance to all damage
    resists: str = ""  # half damage of this kind
    shares_damage: bool = False  # the caster takes the same damage
    # Health.
    turn_temp_hp: bool = False  # as each of the target's turns begins
    fearless: bool = False
    best_healing: bool = False  # healing dice count as their maximum
    # What a creature suffers.
    save: str = ""
    spell_attack: bool = False  # an attack roll decides instead of a first save
    pool: tuple[int, int] = ()  # so many dice of hit points of creatures, two more per slot
    saves_again: bool = False  # at the end of each of its turns
    condition: str = ""  # creatures immune to it are not affected
    only: str = ""  # a creature type
    minded: bool = False  # not for those with an Intelligence of 4 or less
    exposed: bool = False  # attacks against it have advantage
    hampered: bool = False  # its attacks have disadvantage
    snared: bool = False  # disadvantage on Dexterity saves
    loses_turn: bool = False
    helpless: bool = False  # fails STR and DEX saves; melee hits are critical
    wakes: bool = False  # damage ends it
    shakes_off: bool = False  # damage allows a new saving throw, with advantage
    topples: bool = False  # it falls prone
    slick: bool = False  # it saves or falls prone, at once and at the end of its turns
    start_save: bool = False  # it saves as each turn starts, or loses that turn
    one_attack: bool = False
    enfeebled: bool = False  # its melee attacks deal half damage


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
    "resistance": SpellEffect(
        "ally", "resistant", "+1d4 to the next saving throw", save_die="1d4"),
    "true_strike": SpellEffect(
        "self", "sure of aim", "advantage on your next attack", rounds=2, aims=True),
    # The party's defence
    "shield": SpellEffect(
        "self", "behind a shield", "+5 to armor class until your next turn",
        rounds=1, concentration=False, reaction=True, ac=5),
    "mirror_image": SpellEffect(
        "self", "mirrored", "attacks may strike one of three images instead",
        concentration=False, images=3),
    "sanctuary": SpellEffect(
        "ally", "in sanctuary",
        "attackers must save or choose someone else; attacking or harmful spells end it",
        concentration=False, bonus_action=True, save="wis", turns_away=True),
    "warding_bond": SpellEffect(
        "other", "bonded", "+1 to armor class and saves, half damage; the caster takes as much",
        lasts="hour", concentration=False, ac=1, save_bonus=1, halves=True, shares_damage=True),
    "armor_of_agathys": SpellEffect(
        "self", "frosted",
        "5 temporary hit points per slot level; melee attackers take as much cold damage",
        lasts="hour", concentration=False, thorns=True),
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
    "heroism": SpellEffect(
        "ally", "heroic", "temporary hit points every turn, and no fear",
        turn_temp_hp=True, fearless=True),
    "beacon_of_hope": SpellEffect(
        "ally", "hopeful", "advantage on WIS and death saves, and healing gives its maximum",
        count=0, advantage_on=("wis", "death"), best_healing=True),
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
    "paralyzing_ray": SpellEffect(  # a Wand of Paralysis
        "enemy", "held", "it loses its turns, and melee hits on it are critical",
        concentration=False, save="con", saves_again=True, condition="paralyzed",
        exposed=True, loses_turn=True, helpless=True),
    "blindness_deafness": SpellEffect(
        "enemy", "blinded", "it attacks with disadvantage and is attacked with advantage",
        concentration=False, more_per_slot=1, save="con", saves_again=True,
        condition="blinded", exposed=True, hampered=True),
    "hideous_laughter": SpellEffect(
        "enemy", "helpless with laughter", "it falls prone and loses its turns",
        save="wis", saves_again=True, minded=True, loses_turn=True, shakes_off=True,
        topples=True),
    "ray_of_enfeeblement": SpellEffect(
        "enemy", "enfeebled", "its melee attacks deal half damage",
        save="con", spell_attack=True, saves_again=True, enfeebled=True),
    # Several enemies
    "slow": SpellEffect(
        "enemy", "slowed", "-2 to armor class and DEX saves, one attack a turn, for up to six",
        count=6, save="wis", saves_again=True, ac=-2, save_bonus=-2, save_only="dex",
        one_attack=True),
    "fear": SpellEffect(
        "enemy", "frightened", "they lose their turns running away",
        count=0, save="wis", saves_again=True, condition="frightened", loses_turn=True),
    "web": SpellEffect(
        "enemy", "webbed", "they attack with disadvantage and are attacked with advantage",
        count=0, save="dex", condition="restrained", exposed=True, hampered=True, snared=True),
    "grease": SpellEffect(
        "enemy", "on slippery ground", "they save or fall prone, every turn",
        concentration=False, count=0, save="dex", condition="prone", slick=True),
    "stinking_cloud": SpellEffect(
        "enemy", "in the stinking cloud", "they save or lose their turn, every turn",
        count=0, save="con", condition="poisoned", start_save=True),
    "color_spray": SpellEffect(
        "enemy", "dazzled",
        "blinded for a round; takes 6d10 hit points of creatures, weakest first",
        rounds=1, concentration=False, count=0, pool=(6, 10), condition="blinded",
        exposed=True, hampered=True),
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
        concentration=False, count=0, pool=(5, 8), condition="charmed", exposed=True,
        loses_turn=True, helpless=True, wakes=True),
}
