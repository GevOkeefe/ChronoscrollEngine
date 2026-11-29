"""Spots players speaking of things the story never established.

Small models tend to agree with "I see a pile of gold and grab it". This is a plain
word check, made before the model is asked: it looks at what the player claims to
see, find or take, and whether the Dungeon Master or the game ever mentioned it.
It errs towards leaving players alone, and cannot judge logic: that is the prompt's job.
"""

import re
from dataclasses import dataclass

from app.game.engine import GameState

_TAKING = (
    r"grabs?|takes?|picks? up|pockets?|collects?|snatch(?:es)?|scoops? up|"
    r"pulls? out|takes? out|draws?|loots?"
)
_CLAIM = re.compile(
    rf"\b(?P<verb>{_TAKING}|sees?|notices?|spots?|finds?|found|discovers?)\s+"
    r"(?P<object>[^.,;:!?\n]+)", re.IGNORECASE)
_TAKES = re.compile(rf"\b(?:{_TAKING})\b", re.IGNORECASE)
# "A troll appears", "two guards are waiting", "there is an altar": players announcing
# who or what is present.
_ARRIVALS = re.compile(
    r"(?:^|[.,;:!?]\s*|\band\s+|\bwhere\s+|\bsuddenly\s+)"
    r"(?P<object>(?:a|an|the|some|two|three|four|five|six|many|several)\s+[^.,;:!?]*?)\s+"
    r"(?:(?:is|are)\s+)?(?:appears?|appearing|waits?|waiting|attacks?|attacking|arrives?|"
    r"arriving|emerges?|emerging|jumps? out|shows? up)\b", re.IGNORECASE)
_PRESENCE = re.compile(r"\bthere(?:'s| is| are)\s+(?P<object>[^.,;:!?\n]+)", re.IGNORECASE)
# Where the thing claimed ends.
_END = re.compile(
    r"\b(?:and|then|to|from|in|into|on|onto|at|with|without|under|behind|near|beside|"
    r"off|out|before|after|while|so|but|for|as|that|which|who|if|across|through|over|"
    r"toward|towards|past|along|inside|outside|above|below|between|around|ahead)\b",
    re.IGNORECASE)
_QUESTION = re.compile(r"^(?:if|what|whether|how|where|who|why|that)\b", re.IGNORECASE)
# Words that name no object in the world.
_IGNORED = frozenset("""
a an the my your his her their our its this that these those some any all every each
it them him me us you one ones thing things something anything everything nothing
someone anyone everyone more other another same rest half bit lot pair couple
way path route look cover time breath position lead care step steps advantage moment
point turn aim chance note place spot hold shot view deep few closer around up down
back away here there again first
""".split())


@dataclass(frozen=True)
class Ruling:
    unknown: tuple[str, ...]  # things claimed that were never established
    taking: bool  # the player is trying to get hold of something


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z]+", text.lower())}


def _established(state: GameState, told: list[str]) -> set[str]:
    """Everything the story or the game has put into the world."""
    texts = [*told]
    texts += [i.name for c in state.characters.values() for i in c.items]
    texts += [c.name for c in state.characters.values()]
    texts += [c.name for c in state.companions]
    texts += [e.name for e in state.encounter.enemies]
    texts += [i.name for i in state.loot.items]
    texts += [r.name for r in state.loot.remains]
    if state.loot.gold_cp:
        texts.append("gold coins money")
    return _words(" ".join(texts))


def _nouns(phrase: str) -> list[str]:
    """The last word of each part: "a huge pile of gold" names a pile and gold."""
    found = []
    for part in re.split(r"\bof\b", phrase, flags=re.IGNORECASE):
        words = [w for w in re.findall(r"[a-z]+", part.lower()) if w not in _IGNORED]
        if words and len(words[-1]) > 2:
            found.append(words[-1])
    return found


def judge(action: str, state: GameState, told: list[str]) -> Ruling:
    """`told` is what the Dungeon Master and the engine have said lately."""
    known = _established(state, told)
    unknown: list[str] = []
    claims = [
        claim for pattern in (_CLAIM, _ARRIVALS, _PRESENCE)
        for claim in pattern.finditer(action)
    ]
    for claim in sorted(claims, key=lambda found: found.start("object")):
        phrase = claim["object"].strip()
        if _QUESTION.match(phrase):
            continue
        end = _END.search(phrase)
        phrase = phrase[: end.start()] if end else phrase
        for noun in _nouns(phrase):
            stem = _stem(noun)
            # "sword" is established by a longsword.
            if stem in known or (len(stem) > 3 and any(stem in word for word in known)):
                continue
            unknown.append(noun)
    return Ruling(tuple(dict.fromkeys(unknown)), bool(_TAKES.search(action)))
