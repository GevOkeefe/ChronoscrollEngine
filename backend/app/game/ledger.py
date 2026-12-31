"""Applies money and items that the story handed over without a tool call.

Small models narrate "he gives you 20 gold" and never call a tool. After the reply, the
model is asked a second, narrow question: which exact sentences moved money or objects?
It answers in a fixed JSON shape, and every entry is checked here before the engine
applies it through the same limited operations the DM's tools use.
"""

import asyncio
import json
import logging
import re
from collections.abc import Callable

from app.game.engine import TurnContext
from app.llm.base import LLMError, Provider
from app.rules.character import Character, Item, RuleError

logger = logging.getLogger("chronoscroll.llm")

TIMEOUT_SECONDS = 90
MAX_ENTRIES = 6
FAILED_NOTICE = "The story could not be checked for money or items."

SYSTEM_PROMPT = """You keep the party's ledger. For every mention of money or an object \
in the narration, copy the exact sentence, then classify it.
status:
 "done" = it has now physically moved into or out of the character's possession.
 "offer" = promised, offered, priced, asked for, or planned. Not yet handed over.
 "scenery" = only seen, described or talked about.
direction (from the character's side): "in" = the character now has it; "out" = the \
character no longer has it.
In a purchase there are two entries: the money goes "out" and the goods come "in"."""

_FIELDS = ("quote", "status", "direction", "what", "gold", "quantity")
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["entries"],
    "properties": {"entries": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": list(_FIELDS),
        "properties": {
            "quote": {"type": "string"},
            "status": {"type": "string", "enum": ["done", "offer", "scenery"]},
            "direction": {"type": "string", "enum": ["in", "out"]},
            "what": {"type": "string"},
            "gold": {"type": "integer"},
            "quantity": {"type": "integer"},
        },
    }}},
}


def _example(narration: str, *rows: tuple) -> list[tuple[str, str]]:
    entries = [dict(zip(_FIELDS, row, strict=True)) for row in rows]
    return [("user", narration), ("assistant", json.dumps({"entries": entries}))]


_TOLL = "The guard says the toll is 3 gold pieces."
_SPEAR = "A fine spear leans on the wall."
_BAKER = "You pay the baker 2 gold pieces and she passes you a warm loaf."
_NOD = "The captain nods and hands you a torch."
_PROMISE = '"Here are your 4 gold pieces," the captain says.'
_PASSED = "He drops the coins into your palm."
EXAMPLES = [
    *_example(_NOD, (_NOD, "done", "in", "torch", 0, 1)),
    *_example(f"{_PROMISE} {_PASSED}", (_PASSED, "done", "in", "gold", 4, 0)),
    *_example(f"{_TOLL} {_SPEAR}",
              (_TOLL, "offer", "out", "gold", 3, 0),
              (_SPEAR, "scenery", "in", "spear", 0, 1)),
    *_example(_BAKER,
              (_BAKER, "done", "out", "gold", 2, 0),
              (_BAKER, "done", "in", "loaf", 0, 1)),
]

# Words that can mean something changed hands. Without one the question is not asked,
# and an entry's own sentence must contain one to be believed.
_GAIN = re.compile(
    r"\b(accept|add|award|bestow|buy|bought|claim|collect|count|earn|find|found|"
    r"gain|gather|get|give|given|gave|grab|grant|hand|obtain|pass|pay|paid|"
    r"pick|place|pocket|present|press|pry|prie|purchase|receive|retrieve|reward|"
    r"slip|slid|take|taken|took|toss)(s|d|es|ed|ing|ped|bed)?\b", re.IGNORECASE)
_LOSS = re.compile(
    r"\b(break|broke|burn|burnt|consume|count|cost|cut|drink|drank|drop|eat|ate|"
    r"give|given|gave|hand|lose|lost|pay|paid|part|pass|relieve|rob|sell|sold|"
    r"slide|slid|snatch|spend|spent|steal|stole|stolen|surrender|take|taken|took|"
    r"toss|trade|vanish)(s|d|es|ed|ing|ped|bed)?\b", re.IGNORECASE)
_MONEY = re.compile(r"\b(gold|gp|coins?|purse|pouch|money|payment)\b", re.IGNORECASE)
_SMALL_COIN = re.compile(r"\b(silver|copper|platinum|electrum)\s+(pieces?|coins?)\b", re.I)
# Models sometimes report the giver's side of "he hands it to you".
_TO_YOU = re.compile(
    r"\b(to you|into your|(hands|gives|passes|tosses|pays|presents|awards) you)\b", re.I)
# "You count out 5 gold and he hands you a rope" is still a payment.
_YOU_PAY = re.compile(
    r"\byou (pay|count|give|hand|drop|spend|surrender|toss|pass|slide)", re.I)
_SENTENCE_END =re.compile(r"(?<=[.!?])[\"']?\s+")
_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
    "eighty": 80, "ninety": 90, "hundred": 100,
}


def _plain(text: str) -> str:
    """Comparable form of a sentence: case, spacing and punctuation do not matter."""
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def _states_number(text: str, number: int) -> bool:
    words = set(_plain(text).split())
    return str(number) in words or any(_NUMBERS.get(w) == number for w in words)


def _owner(turn: TurnContext, quote: str) -> Character:
    """The acting character, unless the sentence names only someone else in the party."""
    named = [
        c for c in turn.state.characters.values()
        if re.search(rf"\b{re.escape(c.name)}\b", quote, re.IGNORECASE)
    ]
    return named[0] if len(named) == 1 else turn.actor


def _held(character: Character, name: str) -> Item | None:
    """The one item the story means: an exact name, or the only partial match."""
    wanted = _plain(name)
    exact = [i for i in character.items if _plain(i.name) == wanted]
    partial = [i for i in character.items if f" {wanted} " in f" {_plain(i.name)} "]
    matches = exact or partial
    return matches[0] if len(matches) == 1 else None


class _Ledger:
    def __init__(self, turn: TurnContext, narrative: str, earlier: list[str]):
        self.turn = turn
        # The only places an amount of money may be read from.
        self.money_talk = [s for s in _SENTENCE_END.split(narrative) if _MONEY.search(s)]
        self.story = _plain(narrative)
        self.earlier = [_plain(text) for text in earlier]
        # What the engine or the DM's tools already did this turn is not done twice.
        self.already = _plain(" ".join(turn.log))
        self.paid: set[str] = set()
        self.moved: set[tuple[str, str]] = set()

    def apply(self, entry: dict) -> None:
        quote, what = entry["quote"], entry["what"].strip()
        inbound = entry["direction"] == "in" or bool(
            _TO_YOU.search(quote) and not _YOU_PAY.search(quote))
        said = _plain(quote)
        if entry["status"] != "done" or not said or said not in self.story:
            return
        if any(said in text for text in self.earlier):
            return  # a repeated sentence is not a second payment
        if not (_GAIN if inbound else _LOSS).search(quote):
            return
        target = _owner(self.turn, quote)
        if entry["gold"] > 0 or _MONEY.search(what):
            self._money(target, quote, inbound, entry["gold"] or entry["quantity"])
        elif what and _plain(what) in said:
            self._item(target, quote, what, inbound, max(1, entry["quantity"]))

    def _money(self, target: Character, quote: str, inbound: bool, amount: int) -> None:
        if target.id in self.paid or amount <= 0:
            return
        # "He hands it to you" may follow the sentence that named the sum. Never
        # accept an amount that no sentence about money states.
        if not any(
            _states_number(s, amount) and not _SMALL_COIN.search(s)
            for s in self.money_talk
        ):
            return
        self.paid.add(target.id)
        change = amount if inbound else -amount
        self.turn.atomically(
            lambda: self.turn.change_gold(target.id, change, "from the story"))

    def _item(
        self, target: Character, quote: str, what: str, inbound: bool, quantity: int
    ) -> None:
        key = (target.id, _plain(what))
        if key in self.moved or _plain(what) in self.already:
            return
        self.moved.add(key)
        held = _held(target, what)
        if inbound:
            # "You draw your sword" is not a new sword.
            if held and f"your {_plain(what)}" in _plain(quote):
                return
            name = held.name if held else what[:1].upper() + what[1:]
            kind = held.item_type if held else (
                "potion" if "potion" in what.lower() else "gear")
            self.turn.atomically(
                lambda: self.turn.grant_item(target.id, name, quantity, kind))
        elif held and held.worn and held.gear.curse:
            self.turn.atomically(lambda: str(self.turn.clings(held)))
        elif held:
            self.turn.atomically(lambda: self.turn.take_item(
                target.id, held.id, min(quantity, held.quantity)))


def _well_formed(entry: object) -> bool:
    return (
        isinstance(entry, dict)
        and all(isinstance(entry.get(name), str) for name in _FIELDS[:4])
        and all(type(entry.get(name)) is int for name in _FIELDS[4:])
    )


async def apply_story_changes(
    provider: Provider, model: str, turn: TurnContext, narrative: str, earlier: list[str],
    on_usage: Callable[[int, int], None] | None = None,
) -> list[str]:
    """Bring purses and packs in line with the narration. Returns notices for players.

    A failure here never costs the turn: the story stands and the players are told.
    """
    if not (_GAIN.search(narrative) or _LOSS.search(narrative)):
        return []
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            reply = await provider.read_json(
                model, SYSTEM_PROMPT, [*EXAMPLES, ("user", narrative)], SCHEMA)
    except (LLMError, TimeoutError):
        return [FAILED_NOTICE]
    if on_usage:
        on_usage(reply.input_tokens, reply.output_tokens)
    logger.info(json.dumps({
        "provider": provider.id, "model": model, "kind": "ledger", "calls": 1,
        "input_tokens": reply.input_tokens, "output_tokens": reply.output_tokens,
    }))

    entries = reply.data.get("entries")
    if not isinstance(entries, list):
        return [FAILED_NOTICE]
    ledger = _Ledger(turn, narrative, earlier)
    notices = []
    for entry in [e for e in entries if _well_formed(e)][:MAX_ENTRIES]:
        try:
            ledger.apply(entry)
        except RuleError as exc:
            notices.append(f"A change in the story was not applied: {exc}")
    return notices
