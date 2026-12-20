"""Money and items handed over in the narration, without a tool call."""

import asyncio

from app.game.engine import GameState, TurnContext
from app.game.ledger import FAILED_NOTICE, apply_story_changes
from app.llm.base import LLMError, Step
from app.rules.creation import Choices, create_character
from tests.conftest import FakeProvider, ScriptedRng, auto_choices
from tests.test_game import client, fake, host_game  # noqa: F401  (pytest fixtures)

ADVANCE = "He hands you a pouch holding 20 gold pieces."


def entry(quote, what="gold", gold=0, direction="in", status="done", quantity=0):
    return {"quote": quote, "status": status, "direction": direction, "what": what,
            "gold": gold, "quantity": quantity}


def table(*names):
    characters = {}
    for number, name in enumerate(names or ("Ada",), start=1):
        character = create_character(
            character_id=f"c{number}", player_id=f"p{number}", name=name,
            choices=Choices(**auto_choices()), rolled=[12] * 6)
        character.gold_cp = 1000
        characters[character.id] = character
    return TurnContext(GameState(characters=characters), "c1", ScriptedRng())


def settle(turn, narrative, entries, earlier=()):
    provider = FakeProvider()
    provider.ledger = entries
    notices = asyncio.run(
        apply_story_changes(provider, "one", turn, narrative, list(earlier)))
    return notices, provider


def test_gold_handed_over_in_the_story_reaches_the_purse():
    turn = table()
    assert settle(turn, ADVANCE, [entry(ADVANCE, gold=20)])[0] == []
    assert turn.actor.gold_cp == 3000
    assert turn.log == ["Ada gains 20 gp (from the story)"]


def test_offers_scenery_and_invented_sentences_change_nothing():
    turn = table()
    offer = "I will give you 20 gold when you return."
    settle(turn, offer, [
        entry(offer, gold=20, status="offer"),
        entry(offer, gold=20, status="scenery"),
        entry("He hands you 20 gold pieces.", gold=20),
    ])
    assert turn.actor.gold_cp == 1000 and turn.log == []


def test_an_amount_the_story_never_states_is_not_applied():
    turn = table()
    settle(turn, ADVANCE, [entry(ADVANCE, gold=90)])
    silver = "He hands you 20 silver pieces."
    settle(turn, silver, [entry(silver, gold=20)])
    assert turn.actor.gold_cp == 1000


def test_the_sum_may_be_named_in_the_sentence_before_the_handover():
    turn = table()
    story = "I shall give you an advance of 20 gold pieces. He hands it over to you."
    # The model reports the giver's side; "to you" settles the direction.
    settle(turn, story, [
        entry("He hands it over to you", what="pouch", gold=20, direction="out")])
    assert turn.actor.gold_cp == 3000


def test_spelled_numbers_count_and_a_purchase_moves_both_ways():
    turn = table()
    line = "You pay five gold coins and the smith hands you a lantern."
    settle(turn, line, [
        entry(line, gold=5, direction="out"),
        entry(line, what="lantern", quantity=1),
    ])
    assert turn.actor.gold_cp == 500
    assert turn.actor.find_item("Lantern").quantity == 1


def test_a_repeated_sentence_does_not_pay_twice():
    turn = table()
    settle(turn, ADVANCE, [entry(ADVANCE, gold=20)], earlier=[f"Well. {ADVANCE}"])
    assert turn.actor.gold_cp == 1000


def test_what_a_tool_already_did_is_not_done_again():
    turn = table()
    turn.grant_item("c1", "Silver key", 1, "gear")
    line = "You find a silver key."
    settle(turn, line, [entry(line, what="silver key", quantity=1)])
    assert turn.actor.find_item("silver key").quantity == 1


def test_the_named_party_member_receives_it():
    turn = table("Ada", "Bo")
    line = "The mayor hands Bo a bag of 30 gold."
    settle(turn, line, [entry(line, gold=30)])
    assert [c.gold_cp for c in turn.state.characters.values()] == [1000, 4000]


def test_only_a_loss_removes_an_item():
    turn = table()
    turn.actor.add_item("Silver key")
    swing = "You raise your silver key to the light."
    settle(turn, swing, [entry(swing, what="silver key", direction="out", quantity=1)])
    assert turn.actor.find_item("silver key")
    given = "You give the silver key to the porter."
    settle(turn, given, [entry(given, what="silver key", direction="out", quantity=1)])
    assert not any(i.name == "Silver key" for i in turn.actor.items)


def test_impossible_changes_are_reported_not_applied():
    turn = table()
    fortune = "He hands you 100000 gold."
    notices, _ = settle(turn, fortune, [entry(fortune, gold=100000)])
    assert "not applied" in notices[0] and turn.actor.gold_cp == 1000


def test_quiet_narration_asks_nothing_and_failures_keep_the_turn():
    turn = table()
    _, provider = settle(turn, "Water drips in the dark.", [])
    assert provider.ledger_questions == []
    assert settle(turn, ADVANCE, LLMError("offline"))[0] == [FAILED_NOTICE]
    assert settle(turn, ADVANCE, [{"quote": ADVANCE}, "nonsense"])[0] == []


def test_a_narrated_payment_is_saved_with_the_turn(client, fake):  # noqa: F811
    host = host_game(client)
    before = host.character()["gold_cp"]
    fake.script = [Step(text=ADVANCE)]
    fake.ledger = [entry(ADVANCE, gold=20)]
    assert host.act().status_code == 200
    assert host.character()["gold_cp"] == before + 2000


def test_the_ledger_reports_what_it_used():
    seen = []
    provider = FakeProvider()
    asyncio.run(apply_story_changes(
        provider, "one", table(), ADVANCE, [], lambda i, o: seen.append((i, o))))
    assert seen == [(0, 0)]
