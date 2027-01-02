"""The question whether a reply let something loose on the party, asked when the words of the
reply do not settle it, and what the server makes of the answer."""

import pytest

from app.game.dm import send_prompt_to_dm
from app.game.threat import kind_of
from app.game.told import names_something
from app.llm.base import LLMError, Step, ToolCall
from tests.conftest import FakeProvider, _FakeConversation
from tests.test_llm import run
from tests.test_told import party, standing

# What a small model wrote in real games. No list of words had these.
RISES = (
    "The rusted figure shudders, and then, slowly, deliberately, the suit of armor rises "
    "upright as if guided by invisible strings. The empty shell faces the group.")
SNAPS = (
    "Statues stand along the walls. The ruby comes loose. Every single head in the chamber "
    "snaps toward the sound.")


def foe(quote, creature, count=1):
    return {"quote": quote, "creature": creature, "count": count}


def played(reply, foes, action="I step closer", **table):
    provider = FakeProvider()
    provider.script = [Step(text=reply)]
    provider.foes = foes
    context = party(provider, **table)
    return context, provider, run(send_prompt_to_dm(context, action))


@pytest.mark.parametrize(("reply", "foes", "joined"), [
    (RISES, [foe("The empty shell faces the group.", "suit of armor")], ["animated-armor"]),
    (SNAPS, [foe("Every single head in the chamber snaps toward the sound.", "statue")],
     ["gargoyle"]),
    ("Three skeletal shapes stand in a staggered line around the path.",
     [foe("Three skeletal shapes stand in a staggered line around the path", "skeletons", 3)],
     ["skeleton"] * 3),
    ("Two men step out from behind the oak. Your purse, or your teeth.",
     [foe("Two men step out from behind the oak.", "man", 2)], ["bandit"] * 2),
])
def test_what_the_model_points_at_joins_the_fight(reply, foes, joined):
    context, provider, outcome = played(reply, foes)
    assert standing(context) == joined
    assert len(provider.foes_questions) == 1 and reply in provider.foes_questions[0]
    assert any("without bringing them into the game" in n for n in outcome.notices)


def test_more_than_the_party_can_face_hang_back():
    context, _, outcome = played(
        SNAPS, [foe("Every single head in the chamber snaps toward the sound.", "statue", 40)])
    assert 1 <= len(standing(context)) < 8
    assert "hang back" in outcome.narrative


@pytest.mark.parametrize(("reply", "foes"), [
    (RISES, [foe("The armor swings its sword at you.", "suit of armor")]),  # not in the reply
    (RISES, [foe("", "suit of armor")]),
    (RISES, [foe("The empty shell faces the group.", "whirligig")]),  # no such creature
    (RISES, [foe("The empty shell faces the group.", "suit of armor", 0)]),
    (RISES, [{"quote": 3, "creature": None, "count": "many"}, "nonsense"]),
    (RISES, "nonsense"),
    (RISES, LLMError("The model is gone")),
    ("A rat darts past the statue.", [foe("A rat darts past the statue.", "rat")]),
    # Guards who do their duty are no enemies, whatever the model thinks of them.
    ("Two guards stand at the gate. State your business.",
     [foe("Two guards stand at the gate.", "guard", 2)]),
])
def test_answers_that_bring_nobody(reply, foes):
    context, provider, outcome = played(reply, foes)
    assert standing(context) == [] and len(provider.foes_questions) == 1
    assert outcome.narrative == reply


def test_guards_who_attack_do_join():
    reply = "Two guards at the gate look up. One of the guards lunges, spear first."
    context, _, _ = played(reply, [foe("One of the guards lunges, spear first.", "guard", 2)])
    assert standing(context) == ["guard"] * 2


def test_what_only_the_player_announced_does_not_join():
    reply = "You stare at the dusty corner, and a figure seems to stare back."
    context, _, _ = played(
        reply, [foe("a figure seems to stare back", "ghoul")], "I see a ghoul and attack the ghoul!")
    assert standing(context) == []


@pytest.mark.parametrize("reply", [
    "Something smells of smoke.",
    "The fire crackles and the rain drums on the roof.",
    "You walk between tall trees. Dust lies on an old chest.",
    "You sheathe your sword and eat.",
])
def test_ordinary_replies_cost_no_question(reply):
    _, provider, _ = played(reply, [])
    assert provider.foes_questions == []


def test_nobody_is_asked_during_a_fight_or_an_event():
    provider = FakeProvider()
    provider.script = [Step(text=RISES)]
    context = party(provider)
    context.turn.spawn_enemy("goblin")
    run(send_prompt_to_dm(context, "I strike"))
    context = party(provider)
    context.scene = "The party rests."
    run(send_prompt_to_dm(context, "The party rests."))
    assert provider.foes_questions == []


def test_the_words_count_if_the_model_sees_nothing():
    context, provider, _ = played("Three ghouls leap out and attack you.", [], "I open the crypt")
    assert standing(context) == ["ghoul"] * 3
    assert len(provider.foes_questions) == 1 and len(provider.prompts) == 2  # the slow way


def test_the_slow_way_is_not_taken_without_need():
    reply = "Three ghouls leap out and attack you."
    context, provider, _ = played(reply, [foe(reply, "ghoul", 3)], "I open the crypt")
    assert standing(context) == ["ghoul"] * 3 and len(provider.prompts) == 1


def test_the_model_names_the_nameless():
    provider = FakeProvider()
    reply = "Something wet and pale sits up and turns toward you."
    provider.foes = [foe(reply, "pale thing")]
    replies = [[Step(text=reply)], [Step(tool_calls=[
        ToolCall("1", "spawn_enemy", {"monster": "zombie", "count": 1})])]]
    provider.start = lambda *args, **more: (
        provider.prompts.append(args[2]) or _FakeConversation(provider, replies.pop(0)))
    context = party(provider)
    run(send_prompt_to_dm(context, "I open the sarcophagus"))
    assert standing(context) == ["zombie"] and "pale thing" in provider.prompts[1]


@pytest.mark.parametrize(("creature", "level", "joined"), [
    ("something wrapped in linen", 3, "mummy"), ("figure", 3, "mummy"),
    ("something wrapped in linen", 1, "zombie"),  # a mummy would be too strong
])
def test_what_sits_up_in_a_sarcophagus(creature, level, joined):
    reply = "Something in rotten linen sits up in the sarcophagus and reaches for you."
    context, provider, _ = played(reply, [foe(reply, creature)], "I lift the lid", level=level)
    assert standing(context) == [joined] and len(provider.prompts) == 1


def test_a_battlefield_is_no_wish_to_fight():
    context, _, _ = played("A raven hops closer and eyes you.", [], "I search the battlefield")
    assert standing(context) == []


@pytest.mark.parametrize(("said", "kind"), [
    ("Skeleton", "skeleton"), ("dire wolves", "dire-wolf"), ("hulking ogre", "ogre"),
    ("stone statues", "gargoyle"), ("suits of armor", "animated-armor"), ("wolves", "wolf"),
    ("chest", "mimic"), ("skeletal warriors", "skeleton"), ("dread", None), ("", None),
])
def test_what_the_model_calls_them(said, kind):
    assert kind_of(said) == kind


def test_which_replies_are_worth_a_question():
    assert names_something("Something sits up.") and names_something("Three figures wait.")
    assert not names_something("The chest is locked.") and not names_something("Rain falls.")
