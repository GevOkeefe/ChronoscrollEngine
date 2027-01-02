"""What the lasting spells do to the dice: pure data, read by `game/magic.py`.

Concentration, casting time and saving throw follow the 2014 SRD (a test compares them
with the data). Hex and Armor of Agathys are not in the SRD data, so their lines follow
the published rules. Web lasts as long as a fight here, not an hour.
"""

from dataclasses import dataclass, replace
from typing import Literal

from app.rules.lures import BEASTS

OTHERWORLDLY = frozenset({"aberration", "celestial", "elemental", "fey", "fiend", "undead"})
CURABLE = ("blinded", "deafened", "paralyzed", "poisoned")  # by Lesser Restoration


@dataclass(frozen=True)
class SpellEffect:
    # other: an ally, not the caster; any: friend or foe.
    aim: Literal["self", "ally", "other", "enemy", "any"]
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
    adept: str = ""  # advantage on checks with this ability
    strength: int = 0  # the score, unless the natural one is higher
    # Extra damage: on the target's weapon hits, or for a mark on the caster's hits.
    extra_damage: str = ""
    damage_type: str = ""  # "" is the weapon's own
    mark: bool = False
    haunts: bool = False  # like a mark, on every hit and harmful spell, but it stays put
    weapon_only: bool = True
    # Armor class.
    ac: int = 0
    ac_floor: int = 0
    unarmored_base: int = 0
    # Attacks against the target.
    veiled: bool = False  # disadvantage
    veiled_from: frozenset[str] = frozenset()  # only from these kinds (empty: everyone)
    unseen: bool = False  # advantage on its own attacks, whatever it does
    hidden: bool = False  # advantage on its own attacks; attacking or casting ends the spell
    sees: bool = False  # the invisible is plain to see
    images: int = 0  # attacks may strike one of these instead
    misty: bool = False  # half damage from what is not magical; no attacks, spells or items
    turns_away: bool = False  # attackers must save or choose another target
    thorns: bool = False  # cold damage to melee attackers while its temporary HP last
    halves: bool = False  # resistance to all damage
    resists: str = ""  # half damage of this kind
    shares_damage: bool = False  # the caster takes the same damage
    # Health.
    turn_temp_hp: bool = False  # as each of the target's turns begins
    temp_dice: str = ""  # temporary hit points, once
    antidote: bool = False  # advantage on saves against poison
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
    weak_save: str = ""  # disadvantage on saves with this ability, or several ("str con")
    averse: bool = False  # disadvantage on attacks against the caster
    shrunk: bool = False  # 1d4 less damage with its attacks
    loses_turn: bool = False
    helpless: bool = False  # fails STR and DEX saves; melee hits are critical
    wakes: bool = False  # damage ends it
    shakes_off: bool = False  # damage allows a new saving throw, with advantage
    topples: bool = False  # it falls prone
    slick: bool = False  # it saves or falls prone, at once and at the end of its turns
    start_save: bool = False  # it saves as each turn starts, or loses that turn
    one_attack: bool = False
    enfeebled: bool = False  # its melee attacks deal half damage
    breaks_focus: bool = False  # it saves with CON or loses its concentration, every turn
    # A creature that will not fight, see `game/calming.py`.
    calms: bool = False  # until somebody harms it
    wary: bool = False  # advantage on the save: it is in a fight with the caster
    tames: bool = False  # only creatures with an Intelligence of 3 or less
    living: bool = False  # not the undead
    obeys: bool = False  # it loses a turn, but not its concentration
    silenced: bool = False  # no spells with words; over once it has walked out of it
    # Spells that strike more than once, see `game/sustained.py`.
    again: Literal["", "action", "bonus"] = ""  # what each further strike takes
    again_dice: str = ""  # if they are not the spell's own; then they never miss
    waits: bool = False  # casting it does no harm yet
    bound: bool = False  # it goes on hurting the same creature
    touch: bool = False  # struck hand to hand
    drains: bool = False  # the caster regains half of what it takes
    guards: bool = False  # whoever fights hand to hand saves as their turn begins
    spikes: str = ""  # damage to each creature that closes in
    # Sight, see `game/fields.py`.
    veils: Literal["", "dark", "mist"] = ""  # nobody sees anybody
    night_eyes: bool = False  # sees in the dark
    # Getting about.
    stealth: int = 0  # added to Stealth checks
    blinks: bool = False  # may be gone between two of its turns
    staff: bool = False  # a club or staff strikes with the magic of its wielder
    beast: str = ""  # a hero in the hybrid form of this lycanthrope, see `game/beast.py`
    flies: bool = False  # see `game/aloft.py`
    lifts: bool = False  # a creature that hangs in the air and reaches nobody


_ENHANCED = SpellEffect(
    "ally", "enhanced", "advantage on checks with one ability", lasts="hour", more_per_slot=1)
_ENLARGED = SpellEffect(
    "ally", "enlarged", "+1d4 weapon damage, advantage on STR checks and saves",
    save="con", extra_damage="1d4", advantage_on=("str",), adept="str")
_FLOATING = SpellEffect(
    "ally", "floating",
    "creatures that can neither fly nor shoot attack at a disadvantage; striking hand to hand "
    "brings the floater down until their next turn", flies=True)
_INSULATED = SpellEffect(
    "ally", "insulated", "half damage from one kind of energy", lasts="hour")
_CURSED = SpellEffect("enemy", "cursed", "a curse of your choice", save="wis")
# It does nothing at all, which is what `loses_turn` says to everything else.
_PEACEFUL = {"concentration": False, "save": "wis", "condition": "charmed", "loses_turn": True,
             "calms": True, "wakes": True}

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
    "enhance_ability": _ENHANCED,
    "enlarge_reduce": _ENLARGED,
    "see_invisibility": SpellEffect(
        "self", "sees the invisible",
        "sees invisible creatures and points them out; they have no advantage on the caster",
        lasts="hour", concentration=False, sees=True),
    # The party's defence
    "protection_from_energy": _INSULATED,
    "protection_from_poison": SpellEffect(
        "ally", "safe from poison",
        "ends poisoning; advantage on saves against poison, and half its damage",
        lasts="hour", concentration=False, resists="poison", antidote=True),
    "gaseous_form": SpellEffect(
        "ally", "a cloud of mist",
        "half damage from what is not magical, advantage on STR, DEX and CON saves; "
        "cannot attack, cast or use things",
        lasts="hour", advantage_on=("str", "dex", "con"), misty=True),
    "shield": SpellEffect(
        "self", "behind a shield", "+5 to armor class until your next turn",
        rounds=1, concentration=False, reaction=True, ac=5),
    "absorb_elements": SpellEffect(  # see `game/retorts.py`
        "self", "charged", "half damage of one kind until your next turn, when your first "
        "melee hit deals more of it", rounds=2, concentration=False, reaction=True),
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
    "greater_invisibility": SpellEffect(  # only creatures cast it
        "self", "invisible",
        "attacks with advantage and is attacked with disadvantage; its spells cannot be countered",
        veiled=True, unseen=True),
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
    "remove_curse": SpellEffect(
        "ally", "free of curses", "ends every curse; a cursed item comes off",
        lasts="instant", concentration=False),
    # One enemy
    "bestow_curse": _CURSED,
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
    "sleet_storm": SpellEffect(
        "enemy", "in a storm of sleet",
        "they save or fall prone, every turn, and may lose their concentration",
        count=0, save="dex", condition="prone", slick=True, breaks_focus=True),
    "silence": SpellEffect(
        "enemy", "silenced", "it casts no spells before the end of its next turn, or as long "
        "as something holds it", silenced=True),
    "command": SpellEffect(
        "enemy", "under command", "it loses its next turn", rounds=1, concentration=False,
        more_per_slot=1, save="wis", minded=True, living=True, loses_turn=True, obeys=True),
    # Creatures that stop fighting
    "charm_person": SpellEffect(
        "enemy", "charmed", "a humanoid stops fighting until somebody harms it; it saves with "
        "advantage", lasts="hour", more_per_slot=1, only="humanoid", wary=True, **_PEACEFUL),
    "animal_friendship": SpellEffect(
        "enemy", "friendly", "a beast stops fighting until somebody harms it", lasts="day",
        more_per_slot=1, only="beast", tames=True, **_PEACEFUL),
    "calm_emotions": SpellEffect(
        "enemy", "calm", "humanoids stop fighting until somebody harms them", count=0,
        only="humanoid", **_PEACEFUL | {"save": "cha", "concentration": True, "condition": ""}),
    "suggestion": SpellEffect(
        "enemy", "persuaded", "it stops fighting until somebody harms it", lasts="day",
        minded=True, **_PEACEFUL | {"concentration": True}),
    # Sight
    "darkness": SpellEffect(
        "self", "in magical darkness",
        "nobody sees anybody: no advantage or disadvantage from sight, except for those "
        "whom no darkness blinds", veils="dark"),
    "fog_cloud": SpellEffect(
        "self", "in the fog", "nobody sees anybody: no advantage or disadvantage from sight",
        lasts="hour", veils="mist"),
    "daylight": SpellEffect(
        "self", "in daylight", "bright light: nobody is in the dark, magical or not",
        lasts="hour", concentration=False),
    "darkvision": SpellEffect(
        "ally", "sees in the dark", "sees in the dark", lasts="day", concentration=False,
        night_eyes=True),
    # Getting about
    "pass_without_trace": SpellEffect(
        "ally", "without a trace", "+10 to Stealth checks, for everybody", lasts="hour",
        count=0, stealth=10),
    "blink": SpellEffect(
        "self", "blinking",
        "at the end of each of your turns, 11 or more on a d20 takes you out of reach until "
        "the next", concentration=False, blinks=True),
    "misty_step": SpellEffect(
        "self", "elsewhere", "you step out of a grip, a web or whatever else holds you",
        lasts="instant", concentration=False, bonus_action=True),
    "fly": SpellEffect(
        "ally", "flying",
        "creatures that can neither fly nor shoot attack at a disadvantage; striking hand to "
        "hand brings the flyer down until their next turn, losing the spell makes them fall",
        more_per_slot=1, flies=True),
    "levitate": _FLOATING,
    # Things and ground
    "spike_growth": SpellEffect(
        "self", "behind spikes",
        "4d4 piercing damage to each creature that closes in to fight hand to hand",
        spikes="4d4"),
    "shillelagh": SpellEffect(
        "self", "armed with a living staff",
        "your club or quarterstaff deals 1d8, counts as magical and strikes with your "
        "spellcasting ability", concentration=False, bonus_action=True, staff=True),
    "goodberry": SpellEffect(
        "self", "a gatherer", "ten berries that give back 1 hit point each, until your next "
        "long rest", lasts="instant", concentration=False),
    "dispel_magic": SpellEffect(
        "any", "free of magic",
        "ends the spells on an enemy, or those of creatures on a friend; above the level of "
        "your slot it takes a check", lasts="instant", concentration=False),
}

# Spells that harm more than once. Creatures that cast them strike once.
SUSTAINED: dict[str, SpellEffect] = {
    "spiritual_weapon": SpellEffect(
        "self", "wielding a spiritual weapon", "it strikes again as a bonus action",
        concentration=False, bonus_action=True, again="bonus"),
    "flaming_sphere": SpellEffect(
        "self", "steering a flaming sphere", "it rolls on as a bonus action", save="dex",
        again="bonus"),
    "heat_metal": SpellEffect(
        "enemy", "in burning metal", "it burns on as a bonus action, always the same creature",
        again="bonus", bound=True),
    "moonbeam": SpellEffect(
        "self", "guiding a moonbeam", "it strikes again as an action", save="con",
        again="action"),
    "call_lightning": SpellEffect(
        "self", "under a storm cloud",
        "another bolt as an action, at one creature and another one beside it", count=2,
        again="action"),
    "witch_bolt": SpellEffect(
        "enemy", "caught in a witch bolt",
        "1d12 more damage as an action, always the same creature and without a roll",
        again="action", again_dice="1d12", bound=True),
    "vampiric_touch": SpellEffect(
        "self", "hungry for life",
        "another touch as an action; you regain half of the damage", again="action",
        touch=True, drains=True),
    "flame_blade": SpellEffect(
        "self", "holding a blade of fire", "it strikes as an action", bonus_action=True,
        again="action", waits=True, touch=True),
    "spirit_guardians": SpellEffect(
        "self", "among guardian spirits",
        "each creature that fights hand to hand saves as its turn begins", waits=True,
        guards=True),
}

# Not spells: what magic weapons leave behind, and the hold over a called elemental.
COMMAND = "elemental_command"
# What somebody holds ready, see `game/readied.py`: a strike, or a spell.
READIED = {
    "ready_attack": SpellEffect(
        "self", "ready", "one strike as a reaction when the moment comes, before your next turn",
        rounds=1, concentration=False),
    "ready_spell": SpellEffect(
        "self", "ready", "a spell that goes off when the moment comes, before your next turn",
        rounds=1),
}

DEEDS: dict[str, SpellEffect] = {
    "dread": SpellEffect(  # until the end of the wielder's next turn
        "enemy", "frightened", "it attacks with disadvantage", rounds=2, concentration=False,
        condition="frightened", hampered=True),
    "withered": SpellEffect(
        "enemy", "withered", "disadvantage on STR and CON saves", lasts="hour",
        concentration=False, weak_save="str con"),
    "envenomed": SpellEffect(
        "enemy", "poisoned", "it attacks with disadvantage", concentration=False,
        condition="poisoned", hampered=True),
    "wings": SpellEffect(
        "self", "flying", "creatures that can neither fly nor shoot attack at a disadvantage",
        lasts="hour", concentration=False, flies=True),
    COMMAND: SpellEffect(
        "self", "in command", "an elemental obeys, as long as its caller concentrates",
        lasts="hour"),
}


def _beast(ability: str, tag: str, more: str = "", **effect) -> SpellEffect:
    about = f"advantage on {ability.upper()} checks{more}"
    return replace(_ENHANCED, tag=tag, about=about, adept=ability, **effect)


_ABILITIES = {
    "str": "Strength", "dex": "Dexterity", "con": "Constitution", "int": "Intelligence",
    "wis": "Wisdom", "cha": "Charisma",
}
# Spells whose caster chooses the effect: {spell: {choice: (label, effect)}}. The choice
# decides everything, also whom the spell is cast on.
# A cursed hero's other shape: no spell, but it lasts like one.
BEASTLY = {
    kind: SpellEffect(
        "self", f"in the shape of a {kind}",
        f"{beast.attack.lower()} ({beast.dice}), half damage from weapons without magic"
        + (f", {beast.ac:+d} to armor class" if beast.ac else ""),
        lasts="minutes", concentration=False, strength=beast.strength, ac=beast.ac, beast=kind)
    for kind, beast in BEASTS.items()
}
CHOICES: dict[str, dict[str, tuple[str, SpellEffect]]] = {
    "enhance_ability": {
        "bear": ("Bear's Endurance (Constitution)", _beast(
            "con", "as hardy as a bear", ", and 2d6 temporary hit points", temp_dice="2d6")),
        "bull": ("Bull's Strength", _beast("str", "as strong as a bull")),
        "cat": ("Cat's Grace (Dexterity)", _beast("dex", "as nimble as a cat")),
        "eagle": ("Eagle's Splendor (Charisma)", _beast("cha", "as splendid as an eagle")),
        "fox": ("Fox's Cunning (Intelligence)", _beast("int", "as cunning as a fox")),
        "owl": ("Owl's Wisdom", _beast("wis", "as wise as an owl")),
    },
    "enlarge_reduce": {
        "enlarge": ("Enlarge an ally", _ENLARGED),
        "reduce": ("Reduce an enemy", SpellEffect(
            "enemy", "reduced", "1d4 less damage with its attacks, disadvantage on STR saves",
            save="con", weak_save="str", shrunk=True)),
    },
    "levitate": {
        "ally": ("Lift yourself or an ally", _FLOATING),
        "enemy": ("Lift an enemy", SpellEffect(
            "enemy", "hanging in the air", "it can only shoot or cast; no large creatures",
            save="con", saves_again=True, lifts=True)),
    },
    "protection_from_energy": {
        kind: (kind.capitalize(), replace(
            _INSULATED, tag=f"insulated against {kind}", about=f"half {kind} damage",
            resists=kind))
        for kind in ("acid", "cold", "fire", "lightning", "thunder")
    },
    "bestow_curse": {
        **{key: (f"Weak {name} saves", replace(
            _CURSED, about=f"disadvantage on {key.upper()} saves", weak_save=key))
           for key, name in _ABILITIES.items()},
        "attacks": ("Clumsy attacks on you", replace(
            _CURSED, about="disadvantage on attacks against the caster", averse=True)),
        "turns": ("Wasted turns", replace(
            _CURSED, about="it saves as each turn starts, or wastes it", start_save=True)),
        "harm": ("More harm from you", replace(
            _CURSED, about="+1d8 necrotic damage from the caster's hits and spells",
            haunts=True, weapon_only=False, extra_damage="1d8", damage_type="necrotic")),
    },
}
