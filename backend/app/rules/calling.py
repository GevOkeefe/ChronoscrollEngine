"""Magic items that call creatures to fight for the party: pure data, by the item's name.

Called creatures stay until the fight ends or the party rests. What the rules let return at
dawn or after some days returns on a long rest.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # characters know their gear, and gear is described with this
    from app.rules.character import Character


@dataclass(frozen=True)
class Call:
    creatures: tuple[str, ...]  # one kind, or a table to roll on
    count: str = "1"  # a number or dice
    held: bool = False  # only as long as the caller concentrates
    needs: str = ""  # "simple", "medium" or "martial" training, or they attack the caller
    itself: bool = False  # the item becomes the creature, and is lost if it dies
    moody: bool = False  # the first time, a d100 decides what it has in mind


GRAY = ("weasel", "giant-rat", "badger", "boar", "panther", "giant-badger", "dire-wolf",
        "giant-elk")
RUST = ("rat", "owl", "mastiff", "goat", "giant-goat", "giant-boar", "lion", "brown-bear")
TAN = ("jackal", "ape", "baboon", "axe-beak", "black-bear", "giant-weasel", "giant-hyena",
       "tiger")
_WARRIORS = ("berserker",)
# Not among the creatures of the SRD data, only in the text of its figurine.
GIANT_FLY = {
    "index": "giant-fly", "name": "Giant Fly", "size": "Large", "type": "beast",
    "alignment": "unaligned", "armor_class": [{"type": "dex", "value": 11}], "hit_points": 19,
    "speed": {"walk": "30 ft.", "fly": "60 ft."}, "strength": 14, "dexterity": 13,
    "constitution": 13, "intelligence": 2, "wisdom": 10, "charisma": 3,
    "damage_vulnerabilities": [], "damage_resistances": [], "damage_immunities": [],
    "condition_immunities": [], "senses": {"darkvision": "60 ft.", "passive_perception": 10},
    "languages": "", "challenge_rating": 0, "xp": 0,
}
CARRIES = frozenset({"giant-fly"})  # its owner through the air
_FIGURINES = {
    "ebony fly": Call(("giant-fly",)), "bronze griffon": Call(("griffon",)),
    "golden lions": Call(("lion",), "2"),
    "ivory goats": Call(("giant-goat",)), "marble elephant": Call(("elephant",)),
    "obsidian steed": Call(("nightmare",)), "onyx dog": Call(("mastiff",)),
    "serpentine owl": Call(("giant-owl",)), "silver raven": Call(("raven",)),
}
BAGS = {"gray bag of tricks": Call(GRAY), "rust bag of tricks": Call(RUST),
        "tan bag of tricks": Call(TAN)}
GEMS = {f"{kind} elemental gem": Call((f"{kind}-elemental",), held=True)
        for kind in ("air", "earth", "fire", "water")}
DAILY: dict[str, Call] = {
    **{f"{name} figurine of wondrous power": call for name, call in _FIGURINES.items()},
    "bowl of commanding water elementals": Call(("water-elemental",), held=True),
    "brazier of commanding fire elementals": Call(("fire-elemental",), held=True),
    "censer of controlling air elementals": Call(("air-elemental",), held=True),
    "stone of controlling earth elementals": Call(("earth-elemental",), held=True),
    "silver horn of valhalla": Call(_WARRIORS, "2d4+2"),
    "brass horn of valhalla": Call(_WARRIORS, "3d4+3", needs="simple"),
    "bronze horn of valhalla": Call(_WARRIORS, "4d4+4", needs="medium"),
    "iron horn of valhalla": Call(_WARRIORS, "5d4+5", needs="martial"),
    "ring of djinni summoning": Call(("djinni",), held=True),
    "staff of the python": Call(("giant-constrictor-snake",), itself=True),
}
BOTTLE = {"efreeti bottle": Call(("efreeti",), moody=True)}
# These classes know only some of the simple weapons.
_FEW_WEAPONS = frozenset({"druid", "sorcerer", "wizard"})
TRAINING = {"simple": "all simple weapons", "medium": "medium armor",
            "martial": "all martial weapons"}


def obeyed(character: "Character", call: Call) -> bool:
    """Whether the called creatures follow this character, or turn on them."""
    if call.needs == "simple":
        return character.class_name not in _FEW_WEAPONS
    if call.needs == "medium":
        return "medium" in character.armor_training
    return call.needs != "martial" or character.rules.martial == "all"


def in_words(call: Call) -> str:
    """What the item does, for the players."""
    name = call.creatures[0].replace("-", " ")
    if len(call.creatures) > 1:
        who = f"one of {len(call.creatures)} beasts, rolled by the server"
    elif call.count == "1":
        who = f"{'an' if name[0] in 'aeiou' else 'a'} {name}"
    else:
        who = f"{call.count} {name}s"
    does = ("carry you through the air" if call.creatures[0] in CARRIES else "fight for you")
    line = f"calls {who} to {does} until the fight ends or the party rests"
    if call.held:
        line += ", while you concentrate"
    if call.needs:
        line += f"; without training in {TRAINING[call.needs]} they attack you"
    if call.moody:
        line += ("; the first time a d100 decides: on 1-10 it attacks you for five rounds, on "
                 "91-100 it grants wishes in the story, and either way the bottle is empty")
    if call.itself:
        line += "; if it dies, the staff is destroyed"
    return line
