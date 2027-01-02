"""Chance meetings: now and then the server itself lets creatures cross the party's path.

Small models seldom bring in a creature unless a player goes for a fight. So while the party
travels, a hidden roll decides whether somebody comes; the place decides who, and the official
difficulty how many. What follows is an ordinary fight (see `game/ambush.py`).
"""

import re

from app.game.state import (
    ENEMY_XP_PER_LEVEL, INCAPACITATING, LOOTING, SHOPPING, GameState,
)
from app.game.told import FIGHTING
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from app.rules.habitats import (
    DIFFICULTY, HABITATS, OPEN_COUNTRY, ROAD, SAFE, SETTLEMENT, WORDS,
)
from app.rules.monsters import max_challenge

OFF, SOMETIMES, OFTEN = "off", "sometimes", "often"
# A meeting comes on a d20 roll at or below this, once the pause is over.
COMES_ON = {SOMETIMES: 2, OFTEN: 4}
# Travelling actions without any roll, at the start and after a fight, and one more for
# each character. Alone that is a meeting in about 16 travelling actions, or about 11.
PAUSE = 5
# What a d6 makes of it: an index into a row of DIFFICULTY.
HOW_HARD = (0, 0, 1, 1, 1, 2)
# At most so many creatures: seven rats are worth little, but not against a single hero.
CROWD_BASE, CROWD_EACH = 1, 2

_ONWARD = (
    r"(?:into|through|along|down|up|across|over|past|inside|outside|deeper|further|farther|"
    r"onwards?|forwards?|ahead|on|north\w*|south\w*|east\w*|west\w*|towards?|to the|"
    r"out of|from|between|beyond|under|around)"
)
_TRAVEL = re.compile(
    r"\b(?:travel|journey|trek|hike|hiking|march|wander|ventur|explor|descend|set (?:off|out)|"
    r"(?:press|push) on|continue (?:on|our|my|the|down|up|along|north|south|east|west)|"
    r"(?:make|making) (?:my|our) way|"
    r"follow (?:the|a|this|that|its|their) (?:\w+ ){0,2}?"
    r"(?:trail|path|road|track|river|stream|tunnel|corridor|passage|footprint|coast|shore)|"
    r"(?:go|goes|going|walk|head|climb|ride|riding|move|moving|cross|creep|sneak|sail|row|"
    r"swim|crawl|proceed|hurry|run|running|step|enter|return|leave|leaving)(?:s|es|ing)?\b"
    rf"(?: \w+){{0,2}}? {_ONWARD}\b|"
    r"(?:enter|cross|leave)(?:s|es|ing)? (?:the|a|an|this|that)\b)",
    re.IGNORECASE)
# Words, sleep and doubts: no travelling, even if somebody walks over for it.
_STAYS = re.compile(
    r"[\"“”]|\b(?:ask|talk|speak|say|tell|greet|chat|sleep|rest|camp|wait|stay|don't|do not|"
    r"won't|never)(?:s|ing)?\b", re.IGNORECASE)
_LEFT_BEHIND = re.compile(
    r"\b(?:leav(?:e|es|ing)|exit(?:s|ing)?|out of|away from|from|behind)\s+"
    rf"(?:(?:the|this|our|my|that)\s+)?(?:\w+\s+){{0,2}}?(?:{SAFE})\b", re.IGNORECASE)
_LOST = re.compile(
    r"\b(?:ruined|abandoned|deserted|forsaken|forgotten|haunted|sunken|drowned|burned|burnt|"
    rf"fallen)\s+(?:\w+\s+)?(?:{SAFE}|keep|tower|fort|fortress)\b", re.IGNORECASE)
_PLACES = {place: re.compile(rf"\b(?:{words})\b", re.IGNORECASE)
           for place, words in WORDS.items()}
_SAFE = re.compile(rf"\b(?:{SAFE})\b", re.IGNORECASE)
_OPEN = re.compile(rf"\b(?:{OPEN_COUNTRY})\b", re.IGNORECASE)


def travels(action: str) -> bool:
    """Whether the action moves the story to another place, and does nothing else."""
    return bool(_TRAVEL.search(action)) and not any(
        other.search(action) for other in (_STAYS, FIGHTING, SHOPPING, LOOTING))


def named_place(text: str) -> str | None:
    """The wild place a text speaks of last, or the open road."""
    last = {place: max((m.start() for m in words.finditer(text)), default=-1)
            for place, words in _PLACES.items()}
    place = max(last, key=lambda p: last[p])
    if last[place] >= 0:
        return place
    return ROAD if _OPEN.search(text) else None


def where(action: str, replies: list[str], remembered: str = "") -> str | None:
    """The kind of place the party is in; None where nothing should jump out at it.

    The player's words count first: they say where the party is going. Then the place the
    game remembers; without one, the latest reply that names a place at all.
    """
    action = _LOST.sub("ruins", _LEFT_BEHIND.sub(" ", action))
    if _SAFE.search(action):
        return None
    if place := named_place(action):
        return place
    if remembered:
        return None if remembered == SETTLEMENT else remembered
    for reply in reversed(replies):
        reply = _LOST.sub("ruins", _LEFT_BEHIND.sub(" ", reply))
        if _SAFE.search(reply):
            return None
        if place := named_place(reply):
            return place
    return ROAD


def fit_to_travel(state: GameState) -> bool:
    """Nobody is down, and the party has at least half of its hit points."""
    party = [c for c in state.characters.values() if c.status != "dead"]
    return bool(party) and all(
        c.status == "ok" and not INCAPACITATING & set(c.conditions) for c in party
    ) and 2 * sum(c.hp for c in party) >= sum(c.max_hp for c in party)


class WanderingMixin:
    """The part of TurnContext that lets creatures cross the party's path."""

    def chance_meeting(
        self, action: str, how_often: str, replies: list[str], remembered: str = "",
    ) -> str:
        """Who comes, for the Dungeon Master to tell; empty when nobody does."""
        if how_often not in COMES_ON or self.living_enemies() or not travels(action):
            return ""
        place = where(action, replies, remembered)
        return self.met_on_the_way(place, how_often) if place else ""

    def met_on_the_way(self, place: str, how_often: str) -> str:
        """Who comes on one stage of the way through such a place; mostly nobody."""
        encounter = self.state.encounter
        if how_often not in COMES_ON or self.living_enemies():
            return ""
        encounter.quiet += 1
        if encounter.quiet <= len(self.state.characters) + PAUSE:
            return ""
        if not fit_to_travel(self.state) or self.die(20) > COMES_ON[how_often]:
            return ""
        return self.cross_paths(place)

    def cross_paths(self, place: str) -> str:
        """Creatures of this place join the story, as many as the difficulty allows."""
        party = [c for c in self.state.characters.values() if c.status != "dead"]
        hard = HOW_HARD[self.die(6) - 1]
        least, most = (sum(DIFFICULTY[c.level][n] for c in party) for n in (hard, hard + 1))
        most = min(most - 1, sum(ENEMY_XP_PER_LEVEL[c.level] for c in party))
        limit = max_challenge(max(c.level for c in party))
        fitting = {
            key: count for key in HABITATS[place]
            if MONSTERS[key].challenge <= limit
            and not self._made_up(MONSTERS[key])
            and (count := min(
                self._room_for(MONSTERS[key].xp, most), CROWD_BASE + CROWD_EACH * len(party)))
        }
        # Two rats are no match for heroes of the fifth level, so they come if nobody else does.
        worthy = [k for k, n in fitting.items() if self.adjusted([MONSTERS[k].xp] * n) >= least]
        choices = worthy or list(fitting)
        if not choices:
            return ""
        key = choices[self.die(len(choices)) - 1]
        try:
            self.bring_in(key, count=fitting[key])
        except RuleError:
            return ""
        self.met_by_chance = True
        count, kind = len(self.living_enemies()), MONSTERS[key].called[0]
        return f"{count} x {kind}" if count > 1 else f"one {kind}"
