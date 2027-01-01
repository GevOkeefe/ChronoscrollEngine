"""Classes, subclasses and spell slots (levels 1-5).

Class features are simplified to what the engine can resolve. SRD-style options
are topped up with original subclasses so every class has a choice. Monsters come
from the SRD data (see ``monsters.py``).
"""

from dataclasses import dataclass

from app.rules.monsters import MONSTERS as MONSTERS
from app.rules.monsters import Monster as Monster
from app.rules.spells import SPELLS

ABILITIES = ("str", "dex", "con", "int", "wis", "cha")

SKILLS: dict[str, str] = {
    "acrobatics": "dex",
    "animal_handling": "wis",
    "arcana": "int",
    "athletics": "str",
    "deception": "cha",
    "history": "int",
    "insight": "wis",
    "intimidation": "cha",
    "investigation": "int",
    "medicine": "wis",
    "nature": "int",
    "perception": "wis",
    "performance": "cha",
    "persuasion": "cha",
    "religion": "int",
    "sleight_of_hand": "dex",
    "stealth": "dex",
    "survival": "wis",
}

CONDITIONS = (
    "blinded",
    "charmed",
    "frightened",
    "grappled",
    "incapacitated",
    "paralyzed",
    "petrified",
    "poisoned",
    "prone",
    "restrained",
    "stunned",
    "unconscious",
)

MAX_LEVEL = 5

# Spell slots {spell level: count}, listed for character levels 1-5.
_SLOTS: dict[str, tuple[dict[int, int], ...]] = {
    "full": ({1: 2}, {1: 3}, {1: 4, 2: 2}, {1: 4, 2: 3}, {1: 4, 2: 3, 3: 2}),
    "half": ({1: 2}, {1: 2}, {1: 3}, {1: 3}, {1: 4, 2: 2}),
    # Pact magic: few slots, all the same level, restored by any rest.
    "pact": ({1: 1}, {1: 2}, {2: 2}, {2: 2}, {3: 2}),
}


def spell_slots(caster: str, level: int) -> dict[int, int]:
    return dict(_SLOTS[caster][level - 1]) if caster else {}


def max_spell_level(caster: str, level: int) -> int:
    return max(spell_slots(caster, level), default=0)


@dataclass(frozen=True)
class ClassRules:
    key: str
    label: str
    hit_die: int
    saving_throws: tuple[str, str]
    skill_count: int
    skill_options: tuple[str, ...]
    armor: tuple[str, ...] = ()  # light | medium | heavy | shield
    martial: str = "none"  # none | all | light | finesse_or_light
    caster: str = ""  # "" | full | half | pact
    caster_ability: str | None = None
    cantrips: tuple[int, ...] = (0, 0, 0, 0, 0)
    prepared: tuple[int, ...] = (0, 0, 0, 0, 0)
    mastery_count: int = 0
    languages: tuple[str, ...] = ()
    unarmored_ability: str = ""
    extra_attack: bool = False
    summary: str = ""

    def is_proficient(self, weapon: dict) -> bool:
        """Weapons without a category (granted in play) count as usable by anyone."""
        if weapon.get("category", "simple") == "simple" or self.martial == "all":
            return True
        light = bool(weapon.get("light"))
        if self.martial == "light":
            return light
        return self.martial == "finesse_or_light" and (
            light or weapon.get("ability") == "finesse"
        )


_ALL_SKILLS = tuple(SKILLS)
_ARMORED = ("light", "medium", "heavy", "shield")

CLASSES: dict[str, ClassRules] = {c.key: c for c in (
    ClassRules(
        "barbarian", "Barbarian", 12, ("str", "con"), 2,
        ("animal_handling", "athletics", "intimidation", "nature", "perception", "survival"),
        ("light", "medium", "shield"), "all", mastery_count=2, unarmored_ability="con",
        extra_attack=True, summary="Rage adds 2 damage to Strength attacks.",
    ),
    ClassRules(
        "bard", "Bard", 8, ("dex", "cha"), 3, _ALL_SKILLS, ("light",), "none",
        "full", "cha", (2, 2, 2, 3, 3), (4, 5, 6, 7, 9), summary="Magic through performance.",
    ),
    ClassRules(
        "cleric", "Cleric", 8, ("wis", "cha"), 2,
        ("history", "insight", "medicine", "persuasion", "religion"),
        ("light", "medium", "shield"), "none", "full", "wis",
        (3, 3, 3, 4, 4), (4, 5, 6, 7, 9), summary="Divine magic and healing.",
    ),
    ClassRules(
        "druid", "Druid", 8, ("int", "wis"), 2,
        ("animal_handling", "arcana", "insight", "medicine", "nature", "perception",
         "religion", "survival"),
        ("light", "shield"), "none", "full", "wis", (2, 2, 2, 3, 3), (4, 5, 6, 7, 9),
        languages=("druidic",), summary="Nature magic.",
    ),
    ClassRules(
        "fighter", "Fighter", 10, ("str", "con"), 2,
        ("acrobatics", "animal_handling", "athletics", "history", "insight",
         "intimidation", "perception", "survival"),
        _ARMORED, "all", mastery_count=3, extra_attack=True,
        summary="Master of arms; two attacks at level 5.",
    ),
    ClassRules(
        "monk", "Monk", 8, ("str", "dex"), 2,
        ("acrobatics", "athletics", "history", "insight", "religion", "stealth"),
        (), "light", unarmored_ability="wis", extra_attack=True,
        summary="Strikes twice when unarmed; no armor needed.",
    ),
    ClassRules(
        "paladin", "Paladin", 10, ("wis", "cha"), 2,
        ("athletics", "insight", "intimidation", "medicine", "persuasion", "religion"),
        _ARMORED, "all", "half", "cha", prepared=(2, 3, 4, 5, 6), mastery_count=2,
        extra_attack=True, summary="Holy warrior.",
    ),
    ClassRules(
        "ranger", "Ranger", 10, ("str", "dex"), 3,
        ("animal_handling", "athletics", "insight", "investigation", "nature",
         "perception", "stealth", "survival"),
        ("light", "medium", "shield"), "all", "half", "wis", prepared=(2, 3, 4, 5, 6),
        mastery_count=2, extra_attack=True, summary="Hunter of the wilds.",
    ),
    ClassRules(
        "rogue", "Rogue", 8, ("dex", "int"), 4,
        ("acrobatics", "athletics", "deception", "insight", "intimidation",
         "investigation", "perception", "persuasion", "sleight_of_hand", "stealth"),
        ("light",), "finesse_or_light", mastery_count=2, languages=("thieves_cant",),
        summary="Sneak attack when attacking with advantage.",
    ),
    ClassRules(
        "sorcerer", "Sorcerer", 6, ("con", "cha"), 2,
        ("arcana", "deception", "insight", "intimidation", "persuasion", "religion"),
        (), "none", "full", "cha", (4, 4, 4, 5, 5), (2, 4, 6, 7, 9),
        summary="Innate arcane power.",
    ),
    ClassRules(
        "warlock", "Warlock", 8, ("wis", "cha"), 2,
        ("arcana", "deception", "history", "intimidation", "investigation", "nature",
         "religion"),
        ("light",), "none", "pact", "cha", (2, 2, 2, 3, 3), (2, 3, 4, 5, 6),
        summary="Pact magic: slots return on a short rest.",
    ),
    ClassRules(
        "wizard", "Wizard", 6, ("int", "wis"), 2,
        ("arcana", "history", "insight", "investigation", "medicine", "religion"),
        (), "none", "full", "int", (3, 3, 3, 4, 4), (4, 5, 6, 7, 9),
        summary="Studied arcane magic.",
    ),
)}


@dataclass(frozen=True)
class Subclass:
    key: str
    label: str
    class_name: str
    feature: str
    damage_bonus: int = 0  # added to weapon damage
    crit_range: int = 20  # lowest natural roll that is a critical hit
    hp_per_level: int = 0
    ac_bonus: int = 0
    healing_bonus: int = 0  # added to healing spells
    spell_damage_bonus: int = 0
    skills: tuple[str, ...] = ()
    spells: tuple[str, ...] = ()  # as soon as the character can cast them
    # Domain, circle and oath spells: each level of the class that brings some.
    spells_at: tuple[tuple[int, tuple[str, ...]], ...] = ()
    armor: tuple[str, ...] = ()  # training besides what the class gives
    # The level whose real features (`features.py`) take the place of the bonuses to damage
    # and healing, and of `spells`.
    until: int = 99

    def known_spells(self, level: int, highest: int) -> list[str]:
        """What the subclass teaches by this level, if the best slot is `highest`."""
        early = self.spells if level < self.until else ()
        return [
            *(s for s in early if SPELLS[s].level <= highest),
            *(s for gained, spells in self.spells_at if level >= gained for s in spells),
        ]


SUBCLASSES: dict[str, Subclass] = {s.key: s for s in (
    Subclass("berserker", "Path of the Berserker", "barbarian",
             "+2 weapon damage; from level 3 Frenzy, an extra attack each turn of a rage.",
             damage_bonus=2, until=3),
    Subclass("stoneblood", "Path of the Stoneblood", "barbarian", "+1 HP per level.",
             hp_per_level=1),
    Subclass("lore", "College of Lore", "bard",
             "Extra knowledge skills; from level 3 Cutting Words spoil a creature's attack.",
             skills=("arcana", "history", "investigation")),
    Subclass("emberchord", "College of Emberchord", "bard", "+2 spell damage.",
             spell_damage_bonus=2),
    Subclass("life", "Life Domain", "cleric",
             "Stronger healing spells, heavy armor and domain spells; from level 2 Preserve "
             "Life heals the whole party.", armor=("heavy",),
             spells_at=((1, ("bless", "cure_wounds")),
                        (3, ("lesser_restoration", "spiritual_weapon")),
                        (5, ("beacon_of_hope", "revivify")))),
    Subclass("tides", "Tide Domain", "cleric", "Storm spells: Thunderwave, Shatter.",
             spells=("thunderwave", "shatter")),
    Subclass("land", "Circle of the Land", "druid",
             "The Sleep spell; from level 2 a cantrip and Natural Recovery, from level 3 the "
             "spells of a land you choose.", spells=("sleep",), until=2),
    Subclass("thornwarden", "Circle of Thorns", "druid", "+1 Armor Class.", ac_bonus=1),
    Subclass("champion", "Champion", "fighter", "Critical hits on 19-20.", crit_range=19),
    Subclass("bulwark", "Bulwark", "fighter", "+1 Armor Class.", ac_bonus=1),
    Subclass("open_hand", "Warrior of the Open Hand", "monk",
             "+2 damage; from level 3 a Flurry of Blows knocks enemies down.",
             damage_bonus=2, until=3),
    Subclass("still_water", "Warrior of Still Water", "monk", "+1 Armor Class.",
             ac_bonus=1),
    Subclass("devotion", "Oath of Devotion", "paladin",
             "+2 to healing spells; from level 3 Sacred Weapon, Turn the Unholy and oath spells.",
             healing_bonus=2, until=3,
             spells_at=((3, ("protection_from_evil", "sanctuary")),
                        (5, ("lesser_restoration", "zone_of_truth")))),
    Subclass("ashen_vow", "Oath of the Ashen Vow", "paladin", "+2 weapon damage.",
             damage_bonus=2),
    Subclass("hunter", "Hunter", "ranger",
             "+2 weapon damage; from level 3 Colossus Slayer or Horde Breaker.",
             damage_bonus=2, until=3),
    Subclass("pathfinder", "Pathfinder", "ranger", "Extra wilderness skills.",
             skills=("perception", "stealth", "survival")),
    Subclass("thief", "Thief", "rogue",
             "Extra larceny skills; from level 3 Fast Hands give potions as a bonus action.",
             skills=("investigation", "sleight_of_hand")),
    Subclass("duskblade", "Duskblade", "rogue", "Critical hits on 19-20.", crit_range=19),
    Subclass("draconic", "Draconic Sorcery", "sorcerer",
             "+1 HP per level, Armor Class 13 + Dexterity without armor, a dragon ancestor.",
             hp_per_level=1),
    Subclass("stormborn", "Stormborn Sorcery", "sorcerer", "+2 spell damage.",
             spell_damage_bonus=2),
    Subclass("fiend", "Fiend Patron", "warlock",
             "Fire spells: Burning Hands, Scorching Ray. Temporary HP for each enemy you fell.",
             spells=("burning_hands", "scorching_ray")),
    Subclass("veiled_moon", "Patron of the Veiled Moon", "warlock",
             "Moon spells: Faerie Fire, Moonbeam.", spells=("faerie_fire", "moonbeam")),
    Subclass("evoker", "Evoker", "wizard",
             "+2 spell damage; from level 2 evocation spells are copied at half the cost.",
             spell_damage_bonus=2),
    Subclass("warding", "School of Warding", "wizard", "+1 Armor Class.", ac_bonus=1),
)}


