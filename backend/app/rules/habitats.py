"""Where creatures live and how hard a meeting is: data for chance meetings on the road.

The free rules have no lists of creatures by place, so these are this game's own. Left out
are good creatures, harmless ones, those that cannot leave the water, and those that pass
for people. A lycanthrope comes as the animal it passes for.
"""

from app.rules.data import MONSTERS
from app.rules.monsters import max_challenge

# Words that name a place. A word that fits several places is left out.
WORDS: dict[str, str] = {
    "forest": r"forests?|woods|woodlands?|jungles?|groves?|thickets?|glades?|treeline",
    "underground": r"caves?|caverns?|mines?|mineshafts?|tunnels?|sewers?|dungeons?|"
                   r"underground|grottos?|grottoes|lairs?|corridors?|shafts?|vaults?",
    "ruins": r"ruins?|ruined|crypts?|tombs?|graves?|graveyards?|cemetery|cemeteries|barrows?|"
             r"catacombs?|mausoleums?|necropolis|battlefields?",
    "mountains": r"mountains?|mountainside|cliffs?|peaks?|crags?|ridges?|gorges?|canyons?|"
                 r"ravines?|hills?|hillsides?|foothills?",
    "swamp": r"swamps?|marsh|marshes|marshland|bogs?|fens?|mires?|wetlands?",
    "water": r"rivers?|riverbanks?|lakes?|lakeshore|sea|seas|ocean|coast|coastline|beach|"
             r"beaches|shores?|shoreline",
    "desert": r"deserts?|dunes?|oasis|wastelands?|badlands",
    "snow": r"snow|snowy|snowfields?|glaciers?|tundra|blizzards?|"
            r"frozen (?:lake|river|waste|north|peak|ground|plain)s?",
}
# Named on the way to almost anywhere, so any other place goes first.
OPEN_COUNTRY = (
    r"roads?|highways?|plains?|meadows?|fields?|farmlands?|grasslands?|steppes?|moors?"
)
SAFE = (
    r"villages?|towns?|city|cities|hamlets?|taverns?|inn|inns|taproom|common room|shops?|"
    r"stores?|markets?|marketplace|temples?|church|churches|chapels?|monastery|palace|castle|"
    r"barracks|guildhall|library|streets?|alleys?|alleyways?|home|houses?|farmhouse|smithy|"
    r"blacksmith|merchants?|stables|harbou?rs?|docks|sanctuary"
)
ROAD = "road"  # wherever no other place was named
SETTLEMENT = "settlement"  # among people: nobody jumps out at the party, and it has no list

HABITATS: dict[str, tuple[str, ...]] = {
    "forest": (
        "stirge", "bandit", "wolf", "goblin", "giant-wolf-spider", "boar", "orc", "hobgoblin",
        "worg", "black-bear", "bugbear", "dire-wolf", "giant-spider", "brown-bear", "ettercap",
        "ogre", "bandit-captain", "owlbear", "green-hag", "werewolf-wolf", "wereboar-boar",
        "troll",
    ),
    "underground": (
        "kobold", "giant-rat", "goblin", "skeleton", "grimlock", "giant-centipede",
        "swarm-of-bats", "orc", "hobgoblin", "gray-ooze", "darkmantle", "duergar",
        "giant-spider", "bugbear", "ghoul", "gelatinous-cube", "ochre-jelly", "grick",
        "wererat-rat",
        "minotaur", "phase-spider", "troll",
    ),
    "ruins": (
        "giant-rat", "cultist", "skeleton", "zombie", "flying-sword",
        "swarm-of-rats", "shadow", "ghoul", "specter", "animated-armor", "gargoyle", "ghast",
        "ogre-zombie", "minotaur-skeleton", "cult-fanatic", "mummy", "wight",
    ),
    "mountains": (
        "blood-hawk", "kobold", "goblin", "wolf", "orc", "hobgoblin", "worg", "harpy", "lion",
        "brown-bear", "ogre", "gargoyle", "griffon", "manticore", "hell-hound", "ettin",
        "hill-giant",
    ),
    "swamp": (
        "stirge", "poisonous-snake", "giant-frog", "constrictor-snake", "giant-lizard",
        "zombie", "lizardfolk", "crocodile", "swarm-of-insects", "giant-toad", "ghoul",
        "will-o-wisp", "green-hag", "troll", "shambling-mound",
    ),
    "water": (
        "giant-crab", "bandit", "giant-frog", "giant-lizard", "constrictor-snake", "sahuagin",
        "lizardfolk", "crocodile", "harpy", "giant-toad", "merrow", "sea-hag",
        "giant-crocodile",
    ),
    "desert": (
        "poisonous-snake", "bandit", "giant-centipede", "giant-lizard", "gnoll",
        "hobgoblin", "dust-mephit", "giant-hyena", "death-dog", "giant-vulture",
        "bandit-captain", "giant-scorpion", "lamia",
    ),
    "snow": (
        "blood-hawk", "bandit", "wolf", "orc", "ice-mephit", "dire-wolf", "brown-bear",
        "berserker", "ogre", "polar-bear", "saber-toothed-tiger", "winter-wolf", "troll",
    ),
    ROAD: (
        "bandit", "kobold", "stirge", "wolf", "goblin", "giant-weasel", "orc", "gnoll",
        "hobgoblin", "thug", "worg", "bugbear", "dire-wolf", "giant-hyena", "ogre",
        "bandit-captain", "manticore", "hill-giant",
    ),
}
assert all(key in MONSTERS for keys in HABITATS.values() for key in keys)


def residents(place: str, level: int, most_xp: float) -> list[str]:
    """Creatures that live there, within a party's challenge limit and worth no more than
    this. Empty for a settlement, or while the place is unknown."""
    return [key for key in HABITATS.get(place, ())
            if MONSTERS[key].challenge <= max_challenge(level) and MONSTERS[key].xp <= most_xp]

# Experience per character at which a fight counts as easy, medium, hard and deadly
# (2014 Basic Rules, Building Combat Encounters).
DIFFICULTY: dict[int, tuple[int, int, int, int]] = {
    1: (25, 50, 75, 100),
    2: (50, 100, 150, 200),
    3: (75, 150, 225, 400),
    4: (125, 250, 375, 500),
    5: (250, 500, 750, 1100),
}
