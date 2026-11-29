"""Races, subraces, backgrounds, languages and alignments.

SRD-based options are topped up with original ones so every race has a choice.
"""

from dataclasses import dataclass, field

LANGUAGES: dict[str, str] = {
    "common": "Common", "dwarvish": "Dwarvish", "elvish": "Elvish", "giant": "Giant",
    "gnomish": "Gnomish", "goblin": "Goblin", "halfling": "Halfling", "orc": "Orcish",
    "abyssal": "Abyssal", "celestial": "Celestial", "draconic": "Draconic",
    "deep_speech": "Deep Speech", "infernal": "Infernal", "primordial": "Primordial",
    "sylvan": "Sylvan", "undercommon": "Undercommon",
    "druidic": "Druidic", "thieves_cant": "Thieves' Cant",
}
SECRET_LANGUAGES = {"druidic", "thieves_cant"}  # granted by class, never picked

ALIGNMENTS: dict[str, str] = {
    "lawful_good": "Lawful Good", "neutral_good": "Neutral Good",
    "chaotic_good": "Chaotic Good", "lawful_neutral": "Lawful Neutral", "neutral": "Neutral",
    "chaotic_neutral": "Chaotic Neutral", "lawful_evil": "Lawful Evil",
    "neutral_evil": "Neutral Evil", "chaotic_evil": "Chaotic Evil",
}


@dataclass(frozen=True)
class Subrace:
    key: str
    label: str
    bonuses: dict[str, int]
    trait: str
    skills: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()
    extra_languages: int = 0
    hp_per_level: int = 0


@dataclass(frozen=True)
class Race:
    key: str
    label: str
    bonuses: dict[str, int]
    languages: tuple[str, ...]
    trait: str
    subraces: dict[str, Subrace] = field(default_factory=dict)
    skills: tuple[str, ...] = ()
    extra_languages: int = 0


def _race(key, label, bonuses, languages, trait, *subraces, **kwargs) -> Race:
    return Race(key, label, bonuses, languages, trait, {s.key: s for s in subraces}, **kwargs)


RACES: dict[str, Race] = {r.key: r for r in (
    _race(
        "human", "Human", {"str": 1, "dex": 1, "con": 1}, ("common",), "Adaptable.",
        Subrace("heartlander", "Heartlander", {"int": 1, "cha": 1}, "At home in towns.",
                skills=("persuasion",)),
        Subrace("northfolk", "Northfolk", {"wis": 2}, "Hardened by long winters.",
                skills=("survival",)),
        extra_languages=1,
    ),
    _race(
        "elf", "Elf", {"dex": 2}, ("common", "elvish"),
        "Darkvision. Meditates in a trance instead of sleeping.",
        Subrace("high_elf", "High Elf", {"int": 1}, "Schooled in lore.", extra_languages=1),
        Subrace("wood_elf", "Wood Elf", {"wis": 1}, "Swift and hidden in the wild.",
                skills=("stealth",)),
        Subrace("drow", "Drow", {"cha": 1}, "Superior darkvision; uneasy in sunlight.",
                languages=("undercommon",)),
        skills=("perception",),
    ),
    _race(
        "dwarf", "Dwarf", {"con": 2}, ("common", "dwarvish"),
        "Darkvision. Resilient against poison.",
        Subrace("hill_dwarf", "Hill Dwarf", {"wis": 1}, "Tough and keen.", hp_per_level=1),
        Subrace("mountain_dwarf", "Mountain Dwarf", {"str": 2}, "Raised among forges."),
    ),
    _race(
        "halfling", "Halfling", {"dex": 2}, ("common", "halfling"), "Small, lucky and brave.",
        Subrace("lightfoot", "Lightfoot", {"cha": 1}, "Slips behind larger folk.",
                skills=("stealth",)),
        Subrace("stout", "Stout", {"con": 1}, "Resilient against poison."),
    ),
    _race(
        "gnome", "Gnome", {"int": 2}, ("common", "gnomish"), "Darkvision. Gnomish cunning.",
        Subrace("rock_gnome", "Rock Gnome", {"con": 1}, "A tinkerer."),
        Subrace("forest_gnome", "Forest Gnome", {"dex": 1}, "Speaks with small beasts.",
                languages=("sylvan",)),
    ),
    _race(
        "half_elf", "Half-Elf", {"cha": 2}, ("common", "elvish"),
        "Darkvision. Walks between two peoples.",
        Subrace("sunblooded", "Sun-blooded", {"int": 1, "wis": 1}, "High elf heritage.",
                skills=("insight",)),
        Subrace("greenblooded", "Green-blooded", {"dex": 1, "con": 1}, "Wood elf heritage.",
                skills=("perception",)),
        extra_languages=1,
    ),
    _race(
        "half_orc", "Half-Orc", {"str": 2}, ("common", "orc"),
        "Darkvision. Relentless endurance.",
        Subrace("ironhide", "Ironhide", {"con": 1}, "Shrugs off wounds.", hp_per_level=1),
        Subrace("wanderer", "Wanderer", {"wis": 1}, "Raised on the road.",
                skills=("survival",)),
        skills=("intimidation",),
    ),
    _race(
        "orc", "Orc", {"str": 2, "con": 1}, ("common", "orc"),
        "Darkvision. Powerful and aggressive.",
        Subrace("mountain_orc", "Mountain Orc", {"con": 1}, "Bred for harsh peaks.",
                hp_per_level=1, languages=("giant",)),
        Subrace("steppe_orc", "Steppe Orc", {"dex": 1}, "A rider of the open plains.",
                skills=("animal_handling",)),
    ),
    _race(
        "dragonborn", "Dragonborn", {"str": 2, "cha": 1}, ("common", "draconic"),
        "A breath weapon and resistance matching their ancestry.",
        Subrace("red", "Red Ancestry", {"con": 1}, "Fire."),
        Subrace("blue", "Blue Ancestry", {"dex": 1}, "Lightning."),
        Subrace("green", "Green Ancestry", {"wis": 1}, "Poison."),
        Subrace("white", "White Ancestry", {"con": 1}, "Cold."),
        Subrace("black", "Black Ancestry", {"int": 1}, "Acid."),
    ),
    _race(
        "tiefling", "Tiefling", {"cha": 2}, ("common", "infernal"),
        "Darkvision. Resistance to fire.",
        Subrace("infernal_line", "Infernal Line", {"int": 1}, "Marked by the Hells."),
        Subrace("abyssal_line", "Abyssal Line", {"con": 1}, "Marked by the Abyss.",
                languages=("abyssal",)),
    ),
)}


@dataclass(frozen=True)
class Feat:
    """An origin feat, granted by a background."""

    key: str
    label: str
    description: str
    spell_list: str = ""  # class whose list the feat's spells come from
    cantrips: int = 0
    level_one_spells: int = 0
    skill_picks: int = 0


# Magic Initiate lets the player pick which of these abilities powers the spells.
FEAT_ABILITIES = ("int", "wis", "cha")


def _magic_initiate(spell_list: str) -> Feat:
    name = spell_list.capitalize()
    return Feat(
        f"magic_initiate_{spell_list}", f"Magic Initiate ({name})",
        f"Two {name} cantrips and one level 1 {name} spell, which can be cast once per "
        "long rest without a spell slot, or with any slot.",
        spell_list, cantrips=2, level_one_spells=1,
    )


FEATS: dict[str, Feat] = {f.key: f for f in (
    Feat("alert", "Alert",
         "Adds the proficiency bonus when listening for attackers during a rest."),
    Feat("savage_attacker", "Savage Attacker",
         "Once per turn, a weapon hit rolls the weapon's damage dice twice and uses "
         "the better roll."),
    Feat("skilled", "Skilled", "Proficiency in three more skills.", skill_picks=3),
    _magic_initiate("cleric"),
    _magic_initiate("druid"),
    _magic_initiate("wizard"),
)}


@dataclass(frozen=True)
class Background:
    key: str
    label: str
    skills: tuple[str, str]
    extra_languages: int
    feature: str
    feat: str


# Acolyte, Criminal, Sage and Soldier grant the feats listed in the D&D Beyond free
# rules. The other six are not in those rules; their feats are this game's choice.
BACKGROUNDS: dict[str, Background] = {b.key: b for b in (
    Background("acolyte", "Acolyte", ("insight", "religion"), 2, "Shelter at temples.",
               "magic_initiate_cleric"),
    Background("criminal", "Criminal", ("deception", "stealth"), 0,
               "Knows a contact in the underworld.", "alert"),
    Background("sage", "Sage", ("arcana", "history"), 2, "Knows where lore can be found.",
               "magic_initiate_wizard"),
    Background("soldier", "Soldier", ("athletics", "intimidation"), 0,
               "Soldiers recognise their former rank.", "savage_attacker"),
    Background("folk_hero", "Folk Hero", ("animal_handling", "survival"), 0,
               "Common folk will hide and feed them.", "savage_attacker"),
    Background("outlander", "Outlander", ("athletics", "survival"), 1,
               "Can always find food and the way.", "magic_initiate_druid"),
    Background("sailor", "Sailor", ("athletics", "perception"), 0,
               "Can secure passage on ships.", "alert"),
    Background("merchant", "Merchant", ("insight", "persuasion"), 1,
               "Knows what things are truly worth.", "skilled"),
    Background("entertainer", "Entertainer", ("acrobatics", "performance"), 0,
               "Earns lodging by performing.", "skilled"),
    Background("noble", "Noble", ("history", "persuasion"), 1,
               "Welcomed in high society.", "skilled"),
)}
