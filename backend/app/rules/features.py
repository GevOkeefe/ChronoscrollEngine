"""Class features of levels 1-5 (2014 rules): what each class gains, and what its player chooses.

Pure data and questions about it. Choices are checked and made in `choosing.py`; what the
features do in play is in `game/talents.py` and where the dice are rolled.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Feature:
    key: str
    class_name: str
    level: int
    name: str
    text: str
    subclass: str = ""


FEATURES: dict[str, Feature] = {f.key: f for f in (
    Feature("reckless", "barbarian", 2, "Reckless Attack",
            "Advantage on your Strength attacks this turn, and on attacks against you until "
            "your next."),
    Feature("danger_sense", "barbarian", 2, "Danger Sense",
            "Advantage on Dexterity saves, unless you are blinded or cannot act."),
    Feature("fast_movement", "barbarian", 5, "Fast Movement", "Your speed is 10 feet higher."),
    Feature("frenzy", "barbarian", 3, "Frenzy",
            "In a rage, one more melee attack as a bonus action each turn; afterwards you are "
            "exhausted.", "berserker"),
    Feature("jack", "bard", 2, "Jack of All Trades",
            "Half your proficiency bonus on checks you are not proficient in, initiative too."),
    Feature("song_of_rest", "bard", 2, "Song of Rest",
            "Everyone who spends hit dice on a short rest regains 1d6 more hit points."),
    Feature("cutting_words", "bard", 3, "Cutting Words",
            "As a reaction, an inspiration die is taken off a creature's attack roll.", "lore"),
    Feature("destroy_undead", "cleric", 5, "Destroy Undead",
            "Undead of challenge 1/2 or less that fail to resist Turn Undead are destroyed."),
    Feature("disciple", "cleric", 1, "Disciple of Life",
            "Your healing spells heal 2 and the spell's level more.", "life"),
    Feature("preserve_life", "cleric", 2, "Preserve Life",
            "Channel Divinity heals the party by five times your level, up to half of "
            "someone's maximum.", "life"),
    Feature("natural_recovery", "druid", 2, "Natural Recovery",
            "Once a day, recover spell slots outside a fight.", "land"),
    Feature("martial_arts", "monk", 1, "Martial Arts",
            "Dexterity for fists and monk weapons, and one unarmed strike more as your bonus "
            "action, without armor or shield."),
    Feature("deflect_missiles", "monk", 3, "Deflect Missiles",
            "As a reaction, a ranged weapon hit deals 1d10 + Dexterity + level less."),
    Feature("stunning_strike", "monk", 5, "Stunning Strike",
            "For 1 ki a hit stuns unless the target makes a Constitution save."),
    Feature("open_hand", "monk", 3, "Open Hand Technique",
            "A Flurry of Blows hit knocks the target down unless it makes a Dexterity save.",
            "open_hand"),
    Feature("sacred_weapon", "paladin", 3, "Sacred Weapon",
            "Channel Divinity adds your Charisma modifier to weapon attacks for a fight.",
            "devotion"),
    Feature("turn_unholy", "paladin", 3, "Turn the Unholy",
            "Channel Divinity turns fiends and undead.", "devotion"),
    Feature("hide", "rogue", 2, "Cunning Action",
            "Hide as a bonus action: your next attack has advantage."),
    Feature("uncanny_dodge", "rogue", 5, "Uncanny Dodge",
            "As a reaction, an attack that hits you deals half its damage."),
    Feature("fast_hands", "rogue", 3, "Fast Hands",
            "Drink or give a potion as a bonus action.", "thief"),
    Feature("draconic_resilience", "sorcerer", 1, "Draconic Resilience",
            "One more hit point each level, and Armor Class 13 + Dexterity without armor.",
            "draconic"),
    Feature("dark_blessing", "warlock", 1, "Dark One's Blessing",
            "Bringing down an enemy gives temporary hit points: Charisma modifier + level.",
            "fiend"),
    Feature("evocation_savant", "wizard", 2, "Evocation Savant",
            "Copying an evocation spell into your spellbook costs half.", "evoker"),
)}


@dataclass(frozen=True)
class Option:
    key: str
    label: str
    text: str = ""


@dataclass(frozen=True)
class Choice:
    """Something a player picks once. `gained` maps a class, or a class and its subclass
    as "ranger/hunter", to (level, how many in all by then)."""

    key: str
    label: str
    about: str
    gained: dict[str, tuple[tuple[int, int], ...]]
    options: tuple[Option, ...] = ()  # none: they depend on the character


def _plain(*labels: str) -> tuple[Option, ...]:
    return tuple(Option(label.lower().replace(" ", "_"), label) for label in labels)


STYLES = (
    Option("archery", "Archery", "+2 to hit with ranged weapons."),
    Option("defense", "Defense", "+1 Armor Class while you wear armor."),
    Option("dueling", "Dueling",
           "+2 damage with a melee weapon in one hand and no second weapon."),
    Option("great_weapon", "Great Weapon Fighting",
           "With a melee weapon in two hands, damage dice that show 1 or 2 are rolled again."),
    Option("protection", "Protection",
           "With a shield: your reaction gives an attack on someone else disadvantage."),
    Option("two_weapon", "Two-Weapon Fighting",
           "The second strike of a Nick weapon you have mastered adds your ability modifier."),
)
STYLES_OF = {
    "fighter": {s.key for s in STYLES},
    "paladin": {"defense", "dueling", "great_weapon", "protection"},
    "ranger": {"archery", "defense", "dueling", "two_weapon"},
}
# Spells an invocation lets a warlock cast at will, without a slot.
AT_WILL = {
    "armor_of_shadows": "mage_armor", "fiendish_vigor": "false_life",
    "eldritch_sight": "detect_magic", "mask_of_many_faces": "disguise_self",
    "misty_visions": "silent_image", "beast_speech": "speak_with_animals",
}
# Spells an invocation lets a warlock cast once a day, with a slot.
DAILY = {
    "thief_of_five_fates": "bane", "mire_the_mind": "slow", "sign_of_ill_omen": "bestow_curse",
}
BEGUILING = ("deception", "persuasion")
METAMAGIC_COST = {"empowered": 1, "heightened": 3, "quickened": 2}  # twinned: the spell's level
_COLORS = {
    "Black": "acid", "Blue": "lightning", "Brass": "fire", "Bronze": "lightning",
    "Copper": "acid", "Gold": "fire", "Green": "poison", "Red": "fire", "Silver": "cold",
    "White": "cold",
}

# In the order they are asked: a boon opens an invocation, the book its cantrips.
CHOICES: dict[str, Choice] = {c.key: c for c in (
    Choice("style", "Fighting Style", "How you fight.",
           {"fighter": ((1, 1),), "paladin": ((2, 1),), "ranger": ((2, 1),)}, STYLES),
    Choice("expertise", "Expertise", "Your proficiency bonus counts twice for these skills.",
           {"rogue": ((1, 2),), "bard": ((3, 2),)}),
    Choice("favored_enemy", "Favored enemy",
           "You know how to track these creatures and what is told of them. The Dungeon "
           "Master can give you advantage for it.",
           {"ranger": ((1, 1),)},
           _plain("Aberrations", "Beasts", "Celestials", "Constructs", "Dragons", "Elementals",
                  "Fey", "Fiends", "Giants", "Monstrosities", "Oozes", "Plants", "Undead",
                  "Humanoids")),
    Choice("favored_terrain", "Favored terrain",
           "The land you know best. The Dungeon Master can give you advantage for it.",
           {"ranger": ((1, 1),)},
           _plain("Arctic", "Coast", "Desert", "Forest", "Grassland", "Mountain", "Swamp",
                  "Underdark")),
    Choice("prey", "Hunter's Prey", "How you hunt.", {"ranger/hunter": ((3, 1),)}, (
        Option("colossus_slayer", "Colossus Slayer",
               "Once a turn, 1d8 more damage to a creature that is already hurt."),
        Option("horde_breaker", "Horde Breaker",
               "Once a turn, one more attack with the same weapon on another creature."),
        Option("giant_killer", "Giant Killer",
               "When a Large or bigger creature attacks you hand to hand, you strike back as "
               "your reaction."),
    )),
    Choice("land_cantrip", "Circle cantrip", "One more druid cantrip.",
           {"druid/land": ((2, 1),)}),
    Choice("land", "Circle land", "The land that made you a druid gives you spells of its own.",
           {"druid/land": ((3, 1),)},
           _plain("Arctic", "Coast", "Desert", "Forest", "Grassland", "Mountain", "Swamp")),
    Choice("ancestor", "Dragon ancestor",
           "The dragon in your blood. The Dungeon Master knows of it, and you speak Draconic.",
           {"sorcerer/draconic": ((1, 1),)},
           tuple(Option(color.lower(), f"{color} dragon", f"{kind.capitalize()}.")
                 for color, kind in _COLORS.items())),
    Choice("metamagic", "Metamagic", "Ways to bend a spell, one for each casting.",
           {"sorcerer": ((3, 2),)}, (
        Option("empowered", "Empowered Spell",
               "1 point: roll low damage dice again, as many as your Charisma modifier."),
        Option("heightened", "Heightened Spell",
               "3 points: one target has disadvantage on its first save."),
        Option("quickened", "Quickened Spell",
               "2 points: in a fight, the spell takes your bonus action."),
        Option("twinned", "Twinned Spell",
               "The spell's level in points (1 for a cantrip): a spell for one target reaches "
               "a second."),
    )),
    Choice("boon", "Pact Boon", "A gift from your patron.", {"warlock": ((3, 1),)}, (
        Option("blade", "Pact of the Blade",
               "You can use any melee weapon, and in your hands it is magical."),
        Option("chain", "Pact of the Chain",
               "You know Find Familiar, and can call an imp, quasit, pseudodragon or sprite."),
        Option("tome", "Pact of the Tome", "Three cantrips from any class."),
    )),
    Choice("tome_cantrips", "Book of Shadows", "Cantrips from any class.",
           {"warlock": ((3, 3),)}),
    Choice("invocations", "Eldritch Invocations", "Fragments of forbidden knowledge.",
           {"warlock": ((2, 2), (5, 3))}, (
        Option("agonizing_blast", "Agonizing Blast",
               "Each beam of Eldritch Blast adds your Charisma modifier to its damage."),
        Option("armor_of_shadows", "Armor of Shadows", "Mage Armor on yourself at will."),
        Option("beast_speech", "Beast Speech", "Speak with Animals at will."),
        Option("beguiling_influence", "Beguiling Influence",
               "Proficiency in Deception and Persuasion."),
        Option("devils_sight", "Devil's Sight", "You see in darkness, magical or not."),
        Option("eldritch_sight", "Eldritch Sight", "Detect Magic at will."),
        Option("fiendish_vigor", "Fiendish Vigor", "False Life on yourself at will."),
        Option("mask_of_many_faces", "Mask of Many Faces", "Disguise Self at will."),
        Option("mire_the_mind", "Mire the Mind", "Slow once a day, with a spell slot."),
        Option("misty_visions", "Misty Visions", "Silent Image at will."),
        Option("sign_of_ill_omen", "Sign of Ill Omen",
               "Bestow Curse once a day, with a spell slot."),
        Option("thief_of_five_fates", "Thief of Five Fates",
               "Bane once a day, with a spell slot."),
        Option("thirsting_blade", "Thirsting Blade", "Two attacks with a melee weapon."),
    )),
)}

# Circle spells by land and druid level; only spells this game has.
LAND_SPELLS: dict[str, dict[int, tuple[str, ...]]] = {
    "arctic": {3: ("hold_person", "spike_growth"), 5: ("sleet_storm", "slow")},
    "coast": {3: ("mirror_image", "misty_step"), 5: ("water_breathing", "water_walk")},
    "desert": {3: ("blur", "silence"),
               5: ("create_food_and_water", "protection_from_energy")},
    "forest": {3: ("barkskin", "spider_climb"), 5: ("call_lightning", "plant_growth")},
    "grassland": {3: ("invisibility", "pass_without_trace"), 5: ("daylight", "haste")},
    "mountain": {3: ("spider_climb", "spike_growth"),
                 5: ("lightning_bolt", "meld_into_stone")},
    "swamp": {3: ("acid_arrow", "darkness"), 5: ("water_walk", "stinking_cloud")},
}


def has(character, key: str) -> bool:
    """Whether the character's class and subclass have given them this feature."""
    feature = FEATURES[key]
    return (
        character.class_name == feature.class_name and character.level >= feature.level
        and feature.subclass in ("", character.subclass)
    )


def chosen(character, choice: str) -> list[str]:
    return character.features.get(choice, [])


def described(character) -> list[str]:
    """The features at work, for the sheet."""
    lines = [f"{f.name}: {f.text}" for f in FEATURES.values() if has(character, f.key)]
    if doubled := chosen(character, "expertise"):
        names = ", ".join(skill.replace("_", " ") for skill in doubled)
        lines.append(f"Expertise: your proficiency bonus counts twice for {names}")
    for choice in CHOICES.values():
        for option in choice.options:
            if option.key in chosen(character, choice.key):
                text = f": {option.text}" if option.text else ""
                lines.append(f"{choice.label}, {option.label}{text}")
    return lines


def told(character) -> list[str]:
    """What the story should know, for the Dungeon Master model."""
    lines = []
    for key, words in (
        ("favored_enemy", "favored enemy: {} (advantage to track them or recall lore)"),
        ("favored_terrain", "favored terrain: {} (advantage to find the way or food there)"),
        ("ancestor", "descends from a {} dragon"),
        ("boon", "warlock pact of the {}"),
    ):
        lines += [words.format(pick.replace("_", " ")) for pick in chosen(character, key)]
    if "devils_sight" in chosen(character, "invocations"):
        lines.append("sees in any darkness")
    return lines
