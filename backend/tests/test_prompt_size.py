"""How big is what the DM is sent? Run with `-s` to print the sizes.

Tokens are estimated as characters / 4, which is close enough to compare changes without
a tokenizer. The budgets are ceilings: they fail when a change makes prompts bigger, and
should be tightened when one makes them smaller.
"""

import json

from app.game.dm import DMContext, HistoryEntry, prompt_for
from app.game.engine import GameState, TurnContext
from app.game.prompt_state import state_json
from app.game.journal import Entry, Journal
from tests.conftest import FakeProvider, ScriptedRng
from tests.test_rules import hero

REPLY = (
    "The passage narrows and the torchlight gutters against a damp wind. Somewhere ahead, "
    "water drips onto stone in a slow, patient rhythm.\n\n"
    "Brenna runs a hand along the wall and finds fresh scratches, deep and recent. The air "
    "smells of wet fur and old smoke, and the dripping stops all at once.\n\n"
    "Two pale eyes catch the light from the dark beyond the next turn. Whatever is there "
    "has been waiting for the party to come closer."
)
ACTION = "I creep forward with my shield raised and listen for anything moving ahead."


def party(size: int = 4) -> dict:
    classes = ["fighter", "wizard", "cleric", "rogue"]
    members = {}
    for index in range(size):
        member = hero(classes[index % len(classes)], character_id=f"c{index + 1}")
        member.name = ["Ada", "Brenna", "Corin", "Dara"][index]
        members[member.id] = member
    return members


def full_journal() -> dict:
    entries = [Entry(name=f"Someone Notable {n}", note="b" * 78) for n in range(6)]
    return Journal(
        summary="c" * 500, people=entries, places=entries, quests=entries).model_dump()


def context(fight: bool, history_turns: int = 8, journal: dict | None = None) -> DMContext:
    turn = TurnContext(GameState(characters=party()), "c1", ScriptedRng())
    if fight:
        turn.spawn_group("goblin", None, 3)
    turn.record("Ada attacks Goblin 1: 14 vs AC 15, miss")
    return DMContext(
        provider=FakeProvider(), model="one", turn=turn, title="The Sunken Vault",
        journal=journal or {},
        history=[HistoryEntry("Brenna", ACTION, REPLY)] * history_turns,
    )


def sizes(fight: bool, journal: dict | None = None) -> dict:
    system, user, tools = prompt_for(context(fight, journal=journal), ACTION)
    schemas = sum(len(t.name) + len(t.description) + len(json.dumps(t.schema)) for t in tools)
    total = len(system) + len(user) + schemas
    state = len(state_json(context(fight).turn))
    return {"system": len(system), "user": len(user), "state_in_user": state, "tools": schemas,
            "total_chars": total, "approx_tokens": total // 4}


def test_prompt_sizes_are_within_budget(capsys):
    quiet, fighting = sizes(fight=False), sizes(fight=True)
    remembering = sizes(fight=False, journal=full_journal())
    with capsys.disabled():
        print(f"\nprompt size, exploring: {quiet}")
        print(f"prompt size, fighting:  {fighting}")
        print(f"prompt size, full journal: {remembering}")
    # Ceilings in approximate tokens; see docs/TODO.md for the measured history.
    # Measured 2026-12-17: before the history/hint trimming 3223 and 3360; after 2970 and 3050.
    assert quiet["approx_tokens"] <= 3100
    assert fighting["approx_tokens"] <= 3200
    assert 200 < remembering["approx_tokens"] - quiet["approx_tokens"] <= 450
