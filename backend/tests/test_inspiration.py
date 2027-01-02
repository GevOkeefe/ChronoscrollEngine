"""Heroic Inspiration: given by the Dungeon Master, spent on rolling a d20 again."""

import time

import pytest

from app.game import prose
from app.game.dm import DMContext, execute_tool, tools_for
from app.game.inspiration import EVERY, again
from app.llm.base import LLMError, ToolCall
from app.rules import reactions
from app.rules.character import RuleError
from app.rules.dice import roll_d20
from tests.conftest import Answers, FakeProvider, ScriptedRng
from tests.test_game import client, fake, host_game, join  # noqa: F401 (fixtures)
from tests.test_journal import until
from tests.test_wards import log, struck, wizard


def hero(*answers, dice=(), **kwargs):
    """Somebody who holds inspiration, and whose player answers so."""
    turn = wizard(**kwargs)
    turn.actor.heroic_inspiration = True
    turn.asker = Answers(*answers)
    turn.rng = ScriptedRng(*dice, fallback=1)
    return turn


# --- rolling again ------------------------------------------------------------------

def test_the_new_die_counts_even_if_it_is_worse():
    for first, second in ((5, 17), (5, 2)):
        roll = roll_d20(3, "none", ScriptedRng(first))
        new = again(roll, second)
        assert (new.natural, new.total) == (second, second + 3)
        assert new.breakdown.endswith(f"; rolled again: [{second}] = {second + 3}")


@pytest.mark.parametrize("mode, rolls, second, natural", [
    ("advantage", (4, 9), 15, 15), ("advantage", (4, 9), 2, 9),
    ("disadvantage", (4, 9), 15, 9), ("disadvantage", (4, 9), 2, 2),
])
def test_of_two_dice_the_lower_is_rolled_again(mode, rolls, second, natural):
    new = again(roll_d20(0, mode, ScriptedRng(*rolls)), second)
    assert new.natural == natural and new.total == natural


def test_what_was_added_to_the_first_roll_still_counts():
    turn = hero("yes", dice=(3, 4, 18))  # the save, the die of Bless, the save again
    from app.game.engine import ActiveSpell
    turn.state.spells = [ActiveSpell(spell="bless", caster_id="c1", targets=["c1"])]
    roll = turn.check(turn.actor, "wis", save=True, dc=15)
    assert roll.total == 18 + 4 + turn.actor.save_modifier("wis")


def test_a_failed_save_may_be_rolled_again_and_a_passed_one_is_not_asked_about():
    turn = hero("yes", dice=(2, 19))
    roll = turn.check(turn.actor, "wis", save=True, dc=12)
    question = turn.asker.questions[0]
    assert question.title == "Heroic Inspiration" and "wis save" in question.text
    assert question.text.endswith("against 12") and question.refusal == "Keep the roll"
    assert roll.natural == 19 and not turn.actor.heroic_inspiration
    assert "spends Heroic Inspiration" in log(turn)
    turn = hero("yes", dice=(19, 2))
    assert turn.check(turn.actor, "wis", save=True, dc=12).natural == 19
    assert turn.asker.questions == [] and turn.actor.heroic_inspiration


def test_keeping_the_roll_keeps_the_inspiration():
    turn = hero("no", dice=(2, 19))
    assert turn.check(turn.actor, "wis", save=True, dc=12).natural == 2
    assert turn.actor.heroic_inspiration and "Inspiration" not in log(turn)


def test_without_a_known_difficulty_the_player_judges_every_roll():
    turn = hero("no", dice=(19,))
    turn.check(turn.actor, "perception")
    assert "against" not in turn.asker.questions[0].text


@pytest.mark.parametrize("case", ["none held", "switched off", "nobody to ask", "no roll"])
def test_when_nobody_rolls_again(case):
    turn = hero("yes", dice=(2, 19))
    if case == "none held":
        turn.actor.heroic_inspiration = False
    elif case == "switched off":
        reactions.set_mode(turn.actor, "inspiration", "off")
    elif case == "nobody to ask":
        turn.asker = None
    else:
        turn.actor.conditions = ["paralyzed"]
    roll = turn.check(turn.actor, "dex", save=True, dc=12)
    assert roll.natural == (0 if case == "no roll" else 2)


def test_it_is_never_spent_without_being_asked():
    with pytest.raises(RuleError, match="never automatic"):
        reactions.set_mode(hero().actor, "inspiration", "auto")


def test_a_missed_attack_may_be_rolled_again():
    turn = hero("yes", dice=(2, 19))
    hit, _, text = turn.aim_at(turn.enemy("goblin-1"), 5, "none", roller="c1", weapon=True)
    assert hit and "rolled again: [19] = 24 vs AC" in text and turn.natural == 19
    assert turn.asker.questions[0].text.startswith(f"{turn.actor.name} misses Goblin 1: 7 against")


def test_a_one_misses_whatever_it_adds_up_to():
    turn = hero("yes", dice=(1, 20))
    hit, critical, _ = turn.aim_at(turn.enemy("goblin-1"), 30, "none", roller="c1")
    assert hit and critical


def test_the_story_hears_nothing_of_the_dice():
    turn = hero("yes", dice=(2, 19))
    turn.attack("goblin-1", "dagger")
    told = prose.tell(turn.log)
    assert "Inspiration" not in told and "again" not in told and not any(c.isdigit() for c in
                                                                        told.replace("Goblin 1", ""))


def test_a_death_save_may_be_rolled_again():
    turn = hero("yes", dice=(3, 15))
    turn.actor.take_damage(turn.actor.hp, False)
    turn.record_death_save(turn.actor)
    assert (turn.actor.death_successes, turn.actor.death_failures) == (1, 0)
    turn = hero(dice=(15,))
    turn.actor.take_damage(turn.actor.hp, False)
    turn.record_death_save(turn.actor)
    assert turn.asker.questions == []


def test_concentration_may_be_rolled_again_when_struck():
    turn = hero("yes", dice=())
    from app.game.engine import ActiveSpell
    turn.state.spells = [ActiveSpell(spell="bless", caster_id="c1", targets=["c1"])]
    struck(turn, 19, 3, 2, 1, 18, fallback=10)
    assert "concentration" in log(turn) and len(turn.state.spells) == 1


# --- the award -------------------------------------------------------------------------

def test_one_at_a_time_and_not_too_often():
    turn = wizard()
    turn.reward("c1")
    assert turn.actor.heroic_inspiration
    with pytest.raises(RuleError, match="already"):
        turn.award_inspiration("c1")
    turn.actor.heroic_inspiration = False
    for _ in range(EVERY - 1):
        turn.age_awards()
    with pytest.raises(RuleError, match="not long ago"):
        turn.reward("c1")
    turn.award_inspiration("c1")  # a person decides for themselves
    turn.actor.heroic_inspiration, turn.state.encounter.inspired = False, {"c1": 1}
    turn.age_awards()
    turn.reward("c1")


def test_the_model_is_not_offered_it_during_a_turn():
    turn = wizard()
    context = DMContext(FakeProvider(), "one", turn, "T")
    assert "award_inspiration" not in {t.name for t in tools_for(context)}
    call = ToolCall("i", "award_inspiration", {"character_id": "c1"})
    assert execute_tool(turn, call).is_error and not turn.actor.heroic_inspiration


BOLD = "I roll the cart down the hill and hide behind it"


def earned(seat, kind="clever plan"):
    return {"moment": "The cart.", "merit": kind, "who": seat.character()["name"]}


def play(seat, *actions):
    for action in actions:
        assert seat.act(action).status_code == 200


def test_who_stands_out_is_found_out_in_the_background(client, fake):  # noqa: F811
    host = host_game(client)
    fake.merit = earned(host)
    play(host, *["I look around"] * 3, BOLD)
    time.sleep(0.1)
    assert not fake.merit_questions  # too little to judge yet
    play(host, "I go on")
    until(lambda: host.character()["heroic_inspiration"], "inspiration")
    assert BOLD in fake.merit_questions[0] and "The air" not in fake.merit_questions[0]
    last = host.state()["turns"][-1]
    assert last["log"] == [f"{host.character()['name']} gains Heroic Inspiration"]
    # It is no part of the story, and who holds it is not judged again.
    play(host, *["I look around"] * 6)
    assert len(fake.merit_questions) == 1
    assert "gains Heroic" not in fake.prompts[-1]


@pytest.mark.parametrize("answer", [
    {"moment": "", "merit": "ordinary", "who": "Ada"}, {"merit": "clever plan", "who": "Nobody"},
    {}, LLMError("down"),
])
def test_ordinary_turns_and_useless_answers_bring_nothing(client, fake, answer):  # noqa: F811
    host = host_game(client)
    fake.merit = answer
    play(host, *["I look around"] * 5)
    until(lambda: fake.merit_questions, "the question")
    time.sleep(0.1)
    assert not host.character()["heroic_inspiration"]


def test_who_asks_for_it_is_not_judged_by_that(client, fake):  # noqa: F811
    host = host_game(client)
    fake.merit = earned(host)
    play(host, *["I look around", "I jump. Give me Inspiration for that!"] * 3)
    time.sleep(0.1)
    assert not fake.merit_questions


def test_a_person_as_dungeon_master_gives_it(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    path = f"/api/session/{host.session_id}/dm"
    assert host.call("POST", path, json={"player_id": guest.player_id}).status_code == 200
    body = {"tool": "award_inspiration", "args": {"character_id": host.character_id}}
    assert host.call("POST", f"{path}/act", json=body).status_code == 403
    assert guest.call("POST", f"{path}/act", json=body).status_code == 200
    assert host.character()["heroic_inspiration"] is True
    again_ = guest.call("POST", f"{path}/act", json=body)
    assert again_.status_code == 422 and "already" in again_.text


def test_the_fight_does_not_end_the_waiting_time(client, fake):  # noqa: F811
    turn = wizard()
    turn.award_inspiration("c1")
    turn.end_encounter("Over")
    assert turn.state.encounter.inspired == {"c1": EVERY}
    assert turn.actor.heroic_inspiration
