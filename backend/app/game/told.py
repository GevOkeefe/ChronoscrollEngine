"""Creatures that a reply speaks of although the engine knows of none.

A small model sometimes writes "two ghouls leap out" without calling spawn_enemy; then no
encounter exists and no initiative is ever rolled. These are checks of words, not of meaning:
they only point out likely creatures, and the engine still decides who may join.
"""

import re

from app.game.ambush import named
from app.rules.data import MONSTERS
from app.rules.monsters import find_monster

# A player who goes for a fight in their own words.
FIGHTING = re.compile(
    r"\b(?:attack|strik|fight|charg|slash|stab|shoot|swing|hit|kill|ambush|engage|battle|"
    r"combat|brawl|draw (?:my|his|her|their) \w+|prepare for)", re.IGNORECASE)
_BEFORE = (
    r"(?:\b(?:a|an|the|two|three|four|five|six|some|several|many|more|pair of|pack of|"
    r"group of|are|were|is|was)\s+(?:[a-z-]+\s+){0,2}?)"
)
# "A small creature, vaguely reptilian": someone is there, but the reply does not say who.
_NAMELESS = "creature|beast|monster|being|figure|thing|animal"
# In a sentence about a creature: it is not there, or no threat any more.
_ABSENT = re.compile(
    r"\b(?:no|not|never|none|nobody|nothing|nowhere|gone|empty|dead|corpse|lifeless|imagin\w*|"
    r"might|vanish\w*|fle[de]|flees|escapes?)\b|n't\b", re.IGNORECASE)
_WEAPON = (
    r"(?:weapons?|blades?|swords?|scimitars?|axes?|greataxes?|clubs?|greatclubs?|spears?|"
    r"javelins?|bows?|shortbows?|crossbows?|daggers?|knives|maces?|morningstars?|claws?|"
    r"fangs?|teeth|jaws?)"
)
_THREAT = (
    r"(?:attack(?:s|ing)?|charg(?:e|es|ing)|lung(?:e|es|ing)|leap(?:s|ing)?|"
    r"pounc(?:e|es|ing)|ambush(?:es|ing)?|rush(?:es|ing)? (?:at|toward|towards|you|forward)|"
    r"spring(?:s|ing)? (?:at|from|out|forward)|burst(?:s|ing)? (?:from|out)|snarl(?:s|ing)?|"
    r"growl(?:s|ing)?|hiss(?:es|ing)? at|snap(?:s|ping)? at|surround(?:s|ing)?|"
    r"encircl(?:e|es|ing)|circl(?:e|es|ing) you|clos(?:e|es|ing) in|advanc(?:e|es|ing) on|"
    r"(?:block|bar)(?:s|ring|ing)? (?:your|the|our|their) (?:[a-z-]+ ){0,2}?"
    r"(?:paths?|ways?|roads?|trail|passage|exits?|entrance|bridge|door|doorway|tunnel)|"
    r"threaten(?:s|ing)?|menac(?:e|es|ing)|"
    rf"(?:rais|bar|draw|brandish|level|ready|swing)(?:e|es|s|ing|ies)? (?:its|their|his|her|a) "
    rf"(?:[a-z-]+ ){{0,2}}?{_WEAPON}|"
    rf"{_WEAPON} (?:drawn|raised|bared|ready|at the ready|level(?:l?ed)))"
)
# Somewhere else, harmless, or only spoken of.
_ELSEWHERE = re.compile(
    r"\b(?:far|distan\w+|faint\w*|asleep|sleep\w*|snor\w+|unaware|paint\w*|tapestry|"
    r"statues?|carv\w+|murals?|stor(?:y|ies)|tales?|legends?|songs?|rumou?rs?|memor\w+|"
    r"remember\w*|dream\w*|would|could|if|once|ago|says?|said|tells?|told|warns?|warned|"
    r"playful\w*|friendly|tame|leash\w*|cages?|caged|chained)\b", re.IGNORECASE)
_SPOKEN = re.compile(r"[\"“][^\"“”]*[\"”]")
# People who may only be doing their duty, tame animals, and the word "shadow".
_NO_FOES = frozenset({
    "guard", "commoner", "noble", "knight", "priest", "acolyte", "druid", "scout", "veteran",
    "gladiator", "spy", "mage", "archmage", "tribal-warrior", "shadow", "mastiff", "warhorse",
    "riding-horse", "draft-horse", "pony", "mule", "camel", "elephant", "pegasus", "unicorn",
})
_WORTHY_XP = 25  # a rat that snaps at a boot is no fight
_MOST_KINDS = 3
# What a story calls each creature, and its key: a werewolf is the one in human form.
_CALLED = tuple(
    (name, key) for key, monster in MONSTERS.items() for name in monster.called
    if find_monster(name) is monster)
_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}


def threatens(narrative: str, kind: str, allies: set[str]) -> bool:
    """Whether the reply has this creature go for the party, here and now."""
    monster = find_monster(kind)
    key = monster.key
    if key in _NO_FOES or monster.xp < _WORTHY_XP:
        return False
    ours = "|".join(re.escape(name) for name in ("you", "I", "your", *sorted(allies)))
    # "You leap past a goblin": that is no threat by the goblin.
    threat = re.compile(rf"\b{_THREAT}\b", re.IGNORECASE)
    by_party = re.compile(rf"\b(?:{ours})\s+(?:[a-z]+ly\s+)?{_THREAT}\b", re.IGNORECASE)
    about = re.compile(rf"{_BEFORE}{named(kind)}\b", re.IGNORECASE)
    goes_on = re.compile(
        rf"\s*(?:they|it|its|their|one|both|the {named(kind.split()[-1])})\b",
        re.IGNORECASE)
    sentences = [s for s in re.split(r"[.!?\n]+", _SPOKEN.sub(" ", narrative)) if s.strip()]
    for index, sentence in enumerate(sentences):
        if not about.search(sentence):
            continue
        following = sentences[index + 1] if index + 1 < len(sentences) else ""
        for part in (sentence, following if goes_on.match(following) else ""):
            if threat.search(by_party.sub(" ", part)) and not any(
                out.search(text) for out in (_ABSENT, _ELSEWHERE) for text in (sentence, part)
            ):
                return True
    return False


def missing_creatures(
    narrative: str, action: str, known: set[str], imagined: set[str], allies: set[str],
) -> list[str]:
    """SRD creatures the reply brought in and the engine does not know of.

    If the player went for a fight, every creature in the reply counts; otherwise only one
    that threatens the party, so a passing mention ("a wolf howls far away") is left alone.
    If the reply only speaks of "a creature", or of "a bear", it is the one the player
    named. That one goes first: "the shadow" in a reply is rarely the undead.
    """
    fighting = bool(FIGHTING.search(action))
    spoken = f"{narrative} {action}".lower().replace("’", "'")
    found: list[str] = []
    meant: list[str] = []
    for name, key in _CALLED:
        kind = name.lower()
        if key in known or kind.split()[-1] in imagined or key in imagined:
            continue
        if kind.split()[-1][:-1] not in spoken and not re.search(_NAMELESS, spoken):
            continue  # spares hundreds of searches
        pattern = named(kind)
        if re.search(_BEFORE + pattern + r"\b", narrative, re.IGNORECASE) and (
            fighting or threatens(narrative, name, allies)
        ):
            found.append(name)
        if fighting and re.search(rf"\b{pattern}\b", action, re.IGNORECASE) and any(
            not {"no", "not", "never"} & set(there[0].lower().split())
            for there in re.finditer(
                rf"{_BEFORE}(?:{_NAMELESS}|{re.escape(kind.split()[-1])})s?\b",
                narrative, re.IGNORECASE)
        ):
            meant.append(name)
    # "A dire wolf" is no wolf as well.
    whole = [k for k in found if not any(
        k != other and f" {k.lower()} " in f" {other.lower()} " for other in found)]
    return (meant or whole)[:_MOST_KINDS]


def _stands_there(narrative: str, kind: str) -> bool:
    """Whether some sentence speaks of the creature, and none says that it is not there."""
    about = re.compile(rf"\b(?:{named(kind.split()[-1])}|(?:{_NAMELESS})s?)\b", re.IGNORECASE)
    sentences = [s for s in re.split(r"[.!?\n]+", narrative) if about.search(s)]
    return bool(sentences) and not any(_ABSENT.search(s) for s in sentences)


def how_many(narrative: str, action: str, kind: str, allies: set[str]) -> int:
    """How many of them the server adds by itself; 0 if the words leave any doubt."""
    meant = re.search(rf"\b{named(kind)}\b", action, re.IGNORECASE)
    if not (meant and _stands_there(narrative, kind) or threatens(narrative, kind, allies)):
        return 0
    several = re.search(
        rf"\b({'|'.join(_NUMBERS)})\s+(?:[a-z-]+\s+){{0,2}}?{named(kind.split()[-1])}\b",
        narrative, re.IGNORECASE)
    return _NUMBERS[several[1].lower()] if several else 1
