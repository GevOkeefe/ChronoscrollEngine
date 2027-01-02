"""Creatures that a reply speaks of although the engine knows of none.

A small model sometimes writes "two ghouls leap out" without calling spawn_enemy; then no
encounter exists and no initiative is ever rolled. These are checks of words, not of meaning:
they only point out likely creatures, and the engine still decides who may join.
"""

import re

from app.game.ambush import named
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from app.rules.monsters import find_monster

# A player who goes for a fight in their own words.
FIGHTING = re.compile(
    r"\b(?:attack|strik|fight|charg|slash|stab|shoot|swing|hit|kill|ambush|engage|battle(?!field)|"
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
NO_FOES = frozenset({
    "guard", "commoner", "noble", "knight", "priest", "acolyte", "druid", "scout", "veteran",
    "gladiator", "spy", "mage", "archmage", "tribal-warrior", "shadow", "mastiff", "warhorse",
    "riding-horse", "draft-horse", "pony", "mule", "camel", "elephant", "pegasus", "unicorn",
})
WORTHY_XP = 25  # a rat that snaps at a boot is no fight
_MOST_KINDS = 3
# What a story calls each creature, and its key: a werewolf is the one in human form.
_CALLED = tuple(
    (name, key) for key, monster in MONSTERS.items() for name in monster.called
    if find_monster(name) is monster)
_FEW = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}
_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
# Between a number and its creatures: "two hungry wolves", but not "two steps from wolves".
_ADJECTIVES = (
    r"(?:of the\s+)?"
    r"(?:(?!(?:from|to|towards?|at|by|in|on|of|with|wearing|behind|before|between|against|for|"
    r"and|or|that|who|an?|the|your|his|her|their|its|my|our)\b)[a-z-]+,?\s+){0,2}?"
)
_VAGUE = {"some": 2, "both": 2, "several": 3, "many": 6, "dozens of": 6, "all of the": 6}
# What stands there like a thing, and the creature it turns out to be.
OBJECTS = (
    (r"(?:statues?|(?:stone|granite|marble) (?:figure|guardian|warrior|sentinel|giant)s?)",
     "gargoyle"),
    (r"(?:suits? of )?(?:plate )?armou?r", "animated-armor"),
    (r"swords?", "flying-sword"),
    (r"chests?", "mimic"),
    (r"trees?", "awakened-tree"),
)
# What a story calls them once it has named them: "the empty metal shells".
_STAND_INS = r"(?:shell|suit|figure|sentinel|guardian|effigie?|carving)s?"
_TAKEN_UP = frozenset({"animated-armor", "flying-sword"})
_ALIVE = (
    r"(?:(?:is |are )?com(?:e|es|ing) alive|[a-z]+ (?:in)?to life\b|"
    r"(?:begins?|starts?) to (?:twitch|stir|move|shift|rise|march)\b|"
    r"(?:awakens?|animates?)(?=\s*(?:$|[,;]|with\b|and\b|before\b))|"
    r"(?:opens?|blinks?) (?:its|their) (?:[a-z]+ )?eyes|"
    r"(?:detach|free|tear|wrench|pull|peel)(?:s|es)? (?:itself|themselves)\b|"
    r"(?:raises?|lifts?) (?:its|their) (?:[a-z]+ )?heads?\b|"
    r"(?:[a-z]+ly )?turns? (?:its|their) (?:[a-z]+ )?(?:heads?|gazes?|eyes|faces?) "
    r"(?:to|towards?|on)\b|"
    r"steps? (?:down |heavily )?(?:from|off) (?:its|their|the) (?:plinth|pedestal|base|stand)s?|"
    r"[a-z]+ (?:[a-z]+ ){0,4}?(?:on its own|by itself|of its own accord|by themselves)\b)"
)
_STRIKES = (
    r"(?:attacks|attacking|(?:charg|lung)(?:e|es|ing) (?:at|towards?|forward)|"
    r"(?:leap|rush|swing|lash|strik|slash|snap|claw|swoop|div)(?:e?s|ing)? (?:out )?"
    r"(?:at|toward|towards))\b"
)
# "The man in the armor", "your own sword": nobody but its bearer moves there.
_BEARER = re.compile(
    r"\b(?:in|with|wearing|holding|wielding|behind|from|of|off|under|by|near|past|at|and)\s*$",
    re.IGNORECASE)
_HELD = re.compile(r"\bin (?:your|his|her|their|\w+['’]s) (?:hands?|grip|grasp|fists?)\b",
                   re.IGNORECASE)
_NOT_REAL = re.compile(
    r"\b(?:paint\w*|tapestry|murals?|stor(?:y|ies)|tales?|legends?|songs?|rumou?rs?|dream\w*|"
    r"would|could|if|once|ago|says?|said|tells?|told|as though|almost|seems?)\b", re.IGNORECASE)

# "It doesn't just react; it lunges": small models love this, and it denies nothing.
_NOT_JUST = re.compile(
    r"\b(?:it|they|[a-z]+) (?:do|does)(?:n['’]t| not) (?:just|simply|merely|only) [^;,.]*[;,] "
    r"(it|they)\b", re.IGNORECASE)


THREAT = re.compile(rf"\b{_THREAT}", re.IGNORECASE)
# Words with which a reply may bring somebody in: a creature, figures, or a thing that could
# come alive. Without one of them nobody needs to be asked.
_SOMEBODY = re.compile(
    r"\b(?:" + "|".join((
        rf"(?:{_NAMELESS}|shape|silhouette)s?", "m[ae]n", "wom[ae]n", r"skelet\w+", "corpses?",
        r"undead|spirits?|apparitions?|robbers?|raiders?|brigands?|cutthroats?|outlaws?",
        OBJECTS[0][0], r"suits? of (?:[a-z]+ )?armou?r", *sorted({named(n) for n, _ in _CALLED}),
    )) + r")\b", re.IGNORECASE)
# Trees, swords and chests are everywhere. They count if something in the sentence stirs.
_THINGS = re.compile(
    rf"\b(?:some(?:thing|one)|{'|'.join(words for words, _ in OBJECTS)})\b", re.IGNORECASE)
_STIRS = re.compile(
    r"\b(?:alive|life|awak\w+|stir\w*|twitch\w*|shudder\w*|trembl\w*|quiver\w*|creak\w*|"
    r"groan\w*|ris(?:e|es|ing)|lift(?:s|ing)?|turn(?:s|ing)?|mov(?:e|es|ing)|step(?:s|ping)?|"
    r"march\w*|lung\w+|swing\w*|snap\w*|lash\w*|attack\w*|animat\w+|hover\w*|float\w*|"
    r"sits? up|reach\w*|crawl\w*)\b",
    re.IGNORECASE)


def names_something(narrative: str) -> bool:
    return bool(_SOMEBODY.search(narrative)) or any(
        _THINGS.search(s) and _STIRS.search(s) for s in _sentences(narrative))


def _sentences(narrative: str) -> list[str]:
    """What the narrator says, without the words of the people in the story."""
    told = _NOT_JUST.sub(r"\1", _SPOKEN.sub(" ", narrative))
    return [s for s in re.split(r"[.!?\n]+", told) if s.strip()]


def awakened(narrative: str) -> dict[str, int]:
    """Objects that come alive in the reply, as the creatures they are, and how many."""
    found: dict[str, int] = {}
    # "The empty armor": there it does not mean that nobody is about.
    sentences = [re.sub(r"\bempty,? ", "", s, flags=re.IGNORECASE) for s in _sentences(narrative)]
    named_here = next((key for words, key in OBJECTS
                       if re.search(rf"\b{words}\b", narrative, re.IGNORECASE)), None)
    objects = (*OBJECTS, (_STAND_INS, named_here)) if named_here else OBJECTS
    for index, sentence in enumerate(sentences):
        if any(out.search(sentence) for out in (_ABSENT, _NOT_REAL, _HELD)):
            continue
        following = sentences[index + 1] if index + 1 < len(sentences) else ""
        if not re.match(r"\s*(?:it|its|they|the figures?)\b", following, re.IGNORECASE) or any(
            out.search(following) for out in (_ABSENT, _NOT_REAL, _HELD)
        ):
            following = ""
        for words, key in objects:
            there = re.search(
                rf"\b(a|an|another|one of the|{'|'.join((*_VAGUE, *_NUMBERS))}|the)\s+"
                rf"{_ADJECTIVES}{words}\b", sentence, re.IGNORECASE)
            if not there or _BEARER.search(sentence[:there.start()]):
                continue
            # It has to move itself: "the statue by the door, grey and cold, comes alive".
            moves = re.match(
                rf"(?:\s+(?:[a-z]+ly|then|now|there|here)\b|,[^,]*,|"
                rf"\s+(?:in|on|by|near|beside|against|at|along) (?:the|its|a) "
                rf"(?:[a-z]+ )?[a-z]+\b)*\s*"
                rf"(?:\w+(?:s|es)? and )?(?:{_ALIVE}|{_STRIKES})",
                sentence[there.end():], re.IGNORECASE)
            # "You lift the sword. It awakens with a hum": magic that the hero holds.
            does = _STRIKES if key in _TAKEN_UP else rf"(?:{_ALIVE}|{_STRIKES})"
            goes_on = re.match(
                rf"\s*(?:(?:it|they)\s+(?:[a-z]+ly\s+)?{does}|"
                rf"the figures?\s+(?:[a-z]+ly\s+)?(?:{_ALIVE}|{_STRIKES}))",
                following, re.IGNORECASE)
            if moves or goes_on:
                count = {**_VAGUE, **_NUMBERS}.get(there[1].lower(), 1)
                found.setdefault(MONSTERS[key].name, count)
    return found


def number_told(
    narrative: str, kinds: tuple[str, ...], names: tuple[str, ...] = (),
) -> tuple[int, bool]:
    """How many of a creature the reply counts here and now, and whether it says "more".
    0 if it gives no number. `names` are what the model calls these ("Crypt Guard")."""
    most, more = 0, False
    numbers = "|".join((*_NUMBERS, *(str(n) for n in _NUMBERS.values())))
    sentences = _sentences(narrative.replace("*", ""))
    for index, sentence in enumerate(sentences):
        if _ABSENT.search(sentence) or _ELSEWHERE.search(sentence):
            continue
        # "Three figures shamble closer. They are ghouls."
        figures = re.search(
            rf"\b({numbers})\s+{_ADJECTIVES}(?:{_NAMELESS}|shape|form)s\b", sentence,
            re.IGNORECASE)
        if figures:
            rest = sentence[figures.end():] + " " + " ".join(sentences[index + 1:index + 2])
            if any(re.search(rf"\b{re.escape(many(k.split()[-1]))}\b", rest, re.IGNORECASE)
                   for k in kinds):
                most = max(most, _NUMBERS.get(figures[1].lower()) or int(figures[1]))
        for kind in kinds:
            last = kind.lower().split()[-1]
            for there in re.finditer(
                rf"\b({numbers})\s+({_ADJECTIVES})({named(last)})\b", sentence, re.IGNORECASE
            ):
                if there[3].lower() == last:  # "two goblin arrows"
                    continue
                count = _NUMBERS.get(there[1].lower()) or int(there[1])
                if count > most:
                    most, more = count, bool(re.search(r"\bmore\b", there[2], re.IGNORECASE))
        for name in names:  # small models forget the plural: "three Crypt Guard"
            there = re.search(
                rf"\b({numbers})\s+{_ADJECTIVES}{re.escape(name)}(?:e?s)?\b", sentence,
                re.IGNORECASE)
            if there:
                most = max(most, _NUMBERS.get(there[1].lower()) or int(there[1]))
    return most, more


def many(kind: str) -> str:
    """The plural of a creature's name, as a story writes it: wolves, will-o'-wisps."""
    kind = kind.lower()
    if kind.endswith("f"):
        return kind[:-1] + "ves"
    return kind + ("es" if kind.endswith(("s", "x", "ch", "sh")) else "s")


def threatens(narrative: str, kind: str, allies: set[str]) -> bool:
    """Whether the reply has this creature go for the party, here and now."""
    monster = find_monster(kind)
    key = monster.key
    if key in NO_FOES or monster.xp < WORTHY_XP:
        return False
    ours = "|".join(re.escape(name) for name in ("you", "I", "your", *sorted(allies)))
    # "You leap past a goblin": that is no threat by the goblin.
    threat = re.compile(rf"\b{_THREAT}\b", re.IGNORECASE)
    by_party = re.compile(rf"\b(?:{ours})\s+(?:[a-z]+ly\s+)?{_THREAT}\b", re.IGNORECASE)
    about = re.compile(rf"{_BEFORE}{named(kind)}\b", re.IGNORECASE)
    goes_on = re.compile(
        rf"\s*(?:they|it|its|their|one|both|the {named(kind.split()[-1])})\b",
        re.IGNORECASE)
    sentences = _sentences(narrative)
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
    if not found:  # with others about, "the figures" are those
        found = [name for name in awakened(narrative)
                 if not {find_monster(name).key, name.lower()} & (known | imagined)]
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
    if alive := awakened(narrative).get(kind):
        return alive
    meant = re.search(rf"\b{named(kind)}\b", action, re.IGNORECASE)
    if not (meant and _stands_there(narrative, kind) or threatens(narrative, kind, allies)):
        return 0
    several = re.search(
        rf"\b({'|'.join(_NUMBERS)})\s+(?:[a-z-]+\s+){{0,2}}?{named(kind.split()[-1])}\b",
        narrative, re.IGNORECASE)
    return _NUMBERS[several[1].lower()] if several else 1


def fill_ranks(
    turn, narrative: str, before: set[str], counted: dict[str, int] | None = None,
) -> tuple[bool, str]:
    """Creatures that the reply counts higher than the model did: three ghouls, one joined.

    The missing ones come too, as far as the party can face them. `counted` is what the model
    said when it was asked for threats. Returns whether any came, and what the story says of
    those that did not.
    """
    if turn.met_by_chance:  # the server has set that number itself
        return False, ""
    grown, held_back, alive = False, [], awakened(narrative)
    joined = [e for e in turn.living_enemies() if e.id not in before]
    for key in dict.fromkeys(e.monster for e in joined):
        kind = MONSTERS[key].called[0]
        given = {re.sub(r"[ (]*\d+\)*$", "", e.name) for e in joined if e.monster == key}
        called = MONSTERS[key].called
        told, more = number_told(narrative, called, tuple(given - set(called)))
        told = max(told, alive.get(MONSTERS[key].name, 0), (counted or {}).get(key, 0))
        fellows = [e for e in (joined if more else turn.living_enemies()) if e.monster == key]
        missing = told - len(fellows)
        if missing < 1:
            continue
        known = {e.id for e in turn.living_enemies()}
        try:
            turn.atomically(lambda: turn.spawn_group(key, None, missing))
        except RuleError:
            pass  # the fight is as large as it may be
        fresh = [e.id for e in turn.living_enemies() if e.id not in known]
        encounter = turn.state.encounter
        if {e.id for e in fellows} & set(encounter.surprised):
            encounter.surprised = [*encounter.surprised, *fresh]
        grown = grown or bool(fresh)
        if len(fresh) < missing:
            came = len(fellows) + len(fresh)
            held_back.append(
                f"Only {_FEW.get(came, came)} of the {many(kind)} "
                f"{'comes' if came == 1 else 'come'} closer; the others hang back.")
    return grown, " ".join(held_back)
