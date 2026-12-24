"""Suggested picks for each class, offered by the character creator.

The first two abilities follow the "Quick Build" advice of the 2014 Basic Rules; the rest
of the order, and all skills, spells and gear, are this game's own suggestions.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Preset:
    abilities: tuple[str, ...]  # best roll first
    skills: tuple[str, ...]
    gear: dict[str, int]  # shop key -> quantity, within the starting budget
    masteries: tuple[str, ...] = ()
    cantrips: tuple[str, ...] = ()
    # By spell level, so that a higher level takes its share of stronger spells.
    spells: tuple[str, ...] = ()


PRESETS = {
    "barbarian": Preset(
        ("str", "con", "dex", "wis", "cha", "int"),
        ("athletics", "perception", "survival", "intimidation"),
        {"greataxe": 1, "handaxe": 2, "explorers_pack": 1},
        masteries=("greataxe", "handaxe"),
    ),
    "bard": Preset(
        ("cha", "dex", "con", "wis", "int", "str"),
        ("persuasion", "performance", "perception", "deception", "insight"),
        {"leather_armor": 1, "dagger": 2, "lute": 1},
        cantrips=("vicious_mockery", "dancing_lights", "minor_illusion"),
        spells=("healing_word", "thunderwave", "charm_person", "detect_magic",
                "shatter", "hold_person", "invisibility",
                "hypnotic_pattern", "mass_healing_word"),
    ),
    "cleric": Preset(
        ("wis", "con", "str", "cha", "dex", "int"),
        ("religion", "insight", "medicine", "persuasion"),
        {"mace": 1, "hide_armor": 1, "shield": 1, "holy_symbol": 1, "explorers_pack": 1,
         "healers_kit": 1},
        cantrips=("sacred_flame", "guidance", "light", "thaumaturgy"),
        spells=("cure_wounds", "guiding_bolt", "bless", "healing_word",
                "spiritual_weapon", "aid", "lesser_restoration",
                "spirit_guardians", "revivify"),
    ),
    "druid": Preset(
        ("wis", "con", "dex", "int", "cha", "str"),
        ("nature", "perception", "survival", "animal_handling"),
        {"quarterstaff": 1, "leather_armor": 1, "shield": 1, "explorers_pack": 1,
         "healers_kit": 1},
        cantrips=("produce_flame", "guidance", "druidcraft"),
        spells=("cure_wounds", "entangle", "faerie_fire", "healing_word",
                "moonbeam", "pass_without_trace", "lesser_restoration",
                "call_lightning", "dispel_magic"),
    ),
    "fighter": Preset(
        ("str", "con", "dex", "wis", "cha", "int"),
        ("athletics", "perception", "intimidation", "survival"),
        {"ring_mail": 1, "shield": 1, "battleaxe": 1},
        masteries=("battleaxe", "javelin", "longsword"),
    ),
    "monk": Preset(
        ("dex", "wis", "con", "str", "int", "cha"),
        ("acrobatics", "stealth", "insight", "athletics"),
        {"shortsword": 1, "spear": 1, "dart": 10, "explorers_pack": 1},
    ),
    "paladin": Preset(
        ("str", "cha", "con", "wis", "dex", "int"),
        ("persuasion", "religion", "athletics", "insight"),
        {"ring_mail": 1, "shield": 1, "war_pick": 1, "holy_symbol": 1},
        masteries=("war_pick", "javelin"),
        spells=("cure_wounds", "bless", "shield_of_faith", "divine_favor",
                "aid", "lesser_restoration"),
    ),
    "ranger": Preset(
        ("dex", "wis", "con", "str", "int", "cha"),
        ("perception", "survival", "stealth", "nature", "athletics"),
        {"leather_armor": 1, "shortbow": 1, "shortsword": 1, "rope": 1, "waterskin": 1},
        masteries=("shortbow", "shortsword"),
        spells=("hunters_mark", "cure_wounds", "entangle", "goodberry",
                "pass_without_trace", "spike_growth"),
    ),
    "rogue": Preset(
        ("dex", "int", "con", "cha", "wis", "str"),
        ("stealth", "sleight_of_hand", "investigation", "perception", "acrobatics",
         "deception"),
        {"leather_armor": 1, "shortsword": 1, "dagger": 2, "thieves_tools": 1},
        masteries=("shortsword", "dagger"),
    ),
    "sorcerer": Preset(
        ("cha", "con", "dex", "wis", "int", "str"),
        ("arcana", "persuasion", "deception", "insight"),
        {"light_crossbow": 1, "dagger": 2, "arcane_focus": 1, "explorers_pack": 1},
        cantrips=("ray_of_frost", "shocking_grasp", "light", "prestidigitation", "fire_bolt"),
        spells=("magic_missile", "shield", "mage_armor", "burning_hands",
                "scorching_ray", "misty_step", "web",
                "fireball", "counterspell"),
    ),
    "warlock": Preset(
        ("cha", "con", "dex", "wis", "int", "str"),
        ("arcana", "deception", "intimidation", "investigation"),
        {"leather_armor": 1, "light_crossbow": 1, "dagger": 2, "arcane_focus": 1},
        cantrips=("eldritch_blast", "chill_touch", "minor_illusion"),
        spells=("hex", "witch_bolt", "charm_person",
                "misty_step", "hold_person",
                "counterspell"),
    ),
    "wizard": Preset(
        ("int", "con", "dex", "wis", "cha", "str"),
        ("arcana", "investigation", "history", "insight"),
        {"quarterstaff": 1, "dagger": 1, "light_crossbow": 1, "arcane_focus": 1,
         "explorers_pack": 1},
        cantrips=("ray_of_frost", "light", "mage_hand", "fire_bolt"),
        spells=("magic_missile", "mage_armor", "sleep", "burning_hands",
                "scorching_ray", "misty_step", "web",
                "fireball", "counterspell"),
    ),
}
