"""The Ready action: a strike or a spell that waits for its moment."""

import pytest

from app.game import combat
from app.game.magic import concentration_of
from app.game.state import Intent
from app.rules.character import RuleError
from tests.conftest import ScriptedRng
from tests.test_magic import active
from tests.test_wards import log, struck, used, wizard


def ready(turn, trigger="attacks", **more):
    turn.resolve_intent(Intent(type="ready", trigger=trigger, **more))
    turn.state.encounter.enemies[0].hp = 50
    turn.log.clear()
    return turn


def test_a_strike_goes_off_before_the_attack():
    turn = ready(wizard(), item="Dagger")
    assert active(turn) == ["ready_attack"] and turn.action_used
    struck(turn, 15, 3, 15)
    first, second = (log(turn).index(s) for s in ("has waited for", "Goblin 1 attacks"))
    assert first < second and turn.state.encounter.enemies[0].hp < 50
    assert active(turn) == [] and "c1" in turn.state.encounter.reacted
    hp = turn.state.encounter.enemies[0].hp
    struck(turn, 15)  # once only
    assert turn.state.encounter.enemies[0].hp == hp


def test_it_can_stop_the_attack():
    turn = ready(wizard(), item="Dagger")
    turn.state.encounter.enemies[0].hp = 1
    struck(turn, 15, 3, 15)
    assert turn.state.encounter.enemies[0].hp == 0 and "Goblin 1 attacks" not in log(turn)


def test_it_guards_whom_it_names():
    turn = ready(wizard(allies=2), item="Dagger", second_target_id="c2")
    struck(turn, 15, target="c3")
    assert active(turn) == ["ready_attack"]
    struck(turn, 15, 3, 15, target="c2")
    assert active(turn) == [] and "has waited for" in log(turn)


def test_it_costs_the_reaction():
    turn = ready(wizard(), item="Dagger")
    turn.react(turn.actor)
    struck(turn, 15)
    assert "has waited for" not in log(turn) and active(turn) == ["ready_attack"]


def test_it_lapses_at_the_next_turn():
    turn = ready(wizard(), item="Dagger")
    turn.rng = ScriptedRng(fallback=1)
    turn.actor.reactions = {}
    turn.react(turn.actor)  # nothing sets it off
    combat.end_turn(turn)
    assert active(turn) == [] and "Readied strike ends" in log(turn)


def test_a_spell_pays_when_it_is_readied_and_needs_concentration():
    turn = ready(wizard("magic_missile", "bless"), spell="magic_missile", slot_level=2)
    assert used(turn, "2") == 1 and concentration_of(turn.state, "c1").spell == "ready_spell"
    struck(turn, 2, fallback=2)
    assert "Magic Missile" in log(turn) and turn.state.encounter.enemies[0].hp < 50
    assert used(turn, "2") == 1 and active(turn) == []


def test_lost_concentration_loses_the_spell():
    turn = ready(wizard("magic_missile", allies=1), "casts", spell="magic_missile", slot_level=1)
    turn.rng = ScriptedRng(1)
    turn.test_concentration(turn.actor, 30)
    assert active(turn) == [] and used(turn) == 1


def test_it_answers_a_spell():
    turn = ready(wizard(enemies=("mage",)), "casts", item="Dagger")
    struck(turn, 15, 3, enemy="mage-1", fallback=10)
    lines = log(turn)
    assert "has waited for" in lines
    assert lines.index("has waited for") < lines.index("Mage 1 casts")


def test_it_greets_whoever_comes_out_of_hiding():
    turn = wizard(enemies=("goblin", "goblin"))
    enemy = turn.state.encounter.enemies[0]
    enemy.hidden = 12
    ready(turn, "appears", item="Dagger")
    turn.rng = ScriptedRng(15, 3, fallback=1)
    turn.show(enemy)
    assert "has waited for" in log(turn) and enemy.hp < 50


@pytest.mark.parametrize("more", [
    {"spell": "bless"}, {"spell": "shield"}, {"spell": "revivify"}, {"item": "Longbow"},
])
def test_what_cannot_be_held_ready(more):
    turn = wizard("bless", "shield")
    with pytest.raises(RuleError):
        ready(turn, **more)
    assert not turn.action_used and used(turn) == 0


def test_there_must_be_a_fight_and_a_moment():
    with pytest.raises(RuleError, match="outside a fight"):
        turn = wizard(enemies=())
        turn.resolve_intent(Intent(type="ready", trigger="attacks", item="Dagger"))
    with pytest.raises(RuleError, match="wait for"):
        turn = wizard()
        turn.resolve_intent(Intent(type="ready", item="Dagger"))
