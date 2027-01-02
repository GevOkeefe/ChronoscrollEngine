"""Opportunity attacks: at those who slip away or run, by either side."""

import pytest

from app.game.encounter import _flee
from tests.conftest import Answers, ScriptedRng
from tests.test_rules import item
from tests.test_wards import log, wizard


def melee(*enemies, allies=1, hp=60, **kwargs):
    """A fight hand to hand: each creature has just exchanged blows with c1."""
    turn = wizard(enemies=enemies or ("goblin",), allies=allies, **kwargs)
    turn.state.encounter.round = 3
    for enemy in turn.state.encounter.enemies:
        enemy.hp = enemy.max_hp = hp
        enemy.spent, enemy.hidden, enemy.facing = [], 0, "c1"
    turn.log.clear()
    return turn


def slips(turn, *rolls):
    turn.rng = ScriptedRng(*rolls, fallback=2)
    turn.slip_away(turn.state.encounter.enemies[0])
    return turn.state.encounter.enemies[0]


def test_a_creature_that_slips_away_is_struck():
    turn = melee()
    goblin = slips(turn, 15, 3, 19)
    assert goblin.hp < 60 and "strikes at Goblin 1 as it turns away" in log(turn)
    assert "c1" in turn.state.encounter.reacted and not turn.can_react(turn.actor)
    assert "stealth" in turn.log[-1]


def test_a_fatal_strike_ends_the_attempt():
    turn = melee()
    turn.state.encounter.enemies[0].hp = 1
    goblin = slips(turn, 15, 3, 19)
    assert goblin.hp == 0 and "stealth" not in log(turn)


def test_who_is_asked_may_refuse():
    for answer, hit in (("yes", True), ("no", False)):
        turn = melee()
        turn.actor.reactions = {"opportunity": "ask"}
        turn.asker = Answers(answer)
        assert (slips(turn, 15, 3, 19).hp < 60) == hit
        assert turn.asker.questions[0].title == "Opportunity attack"


@pytest.mark.parametrize("change", [
    lambda t: setattr(t.actor, "reactions", {"opportunity": "off"}),
    lambda t: setattr(t.actor, "items", []),  # a bare fist
    lambda t: setattr(t.actor, "items", [item("longbow")]),
    lambda t: setattr(t.actor, "conditions", ["blinded"]),
    lambda t: setattr(t.actor, "hp", 0),
    lambda t: t.react(t.actor),
    lambda t: setattr(t.state.encounter.enemies[0], "engaged", False),
    lambda t: setattr(t.state.encounter.enemies[0], "facing", ""),
])
def test_who_cannot_strike(change):
    turn = melee()
    change(turn)
    assert slips(turn, 15).hp == 60 and "turns away" not in log(turn)


def test_a_monk_needs_no_weapon():
    turn = melee(class_name="monk")
    turn.actor.items = []
    assert slips(turn, 15, 3, 19).hp < 60


def test_leaving_this_plane_is_no_opening():
    turn = melee("phase-spider", allies=3)
    spider = slips(turn, 15)
    assert spider.ethereal and spider.hp == 60


def test_running_from_fear_is_one():
    turn = melee("ogre")
    turn.rng = ScriptedRng(fallback=1)
    turn.actor.spells = [*turn.actor.spells, "fear"]
    turn.cast("fear", 3, None)
    turn.rng = ScriptedRng(15, 3, fallback=1)
    turn.enemy_turn("ogre-1", "c1")
    ogre = turn.state.encounter.enemies[0]
    assert ogre.hp < 60 and "does nothing" in log(turn) and not ogre.engaged
    hp = ogre.hp
    turn.state.encounter.reacted = []
    turn.enemy_turn("ogre-1", "c1")  # it is out of reach by now
    assert ogre.hp == hp


# --- the party runs -----------------------------------------------------------------------

def runs(turn, *rolls, fallback=1):
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    return _flee(turn, list(turn.state.characters.values()))


def test_who_is_caught_is_struck_once_by_each():
    turn = melee("ogre", "ogre", allies=0)
    assert not runs(turn, 1)
    assert sum("attacks Ada on the run" in line for line in turn.log) == 2
    assert all(e.reacted for e in turn.state.encounter.enemies)


def test_who_gets_clear_is_spared():
    turn = melee("ogre", allies=1)
    turn.state.characters["c2"].name = "Bo"
    assert runs(turn, 20, 1, 15)  # half of them is enough, and the other one pays
    assert "attacks Bo on the run" in log(turn) and "attacks Ada" not in log(turn)
    assert "escapes" in turn.log[-1]


def test_archers_and_the_helpless_do_not_strike():
    for change in (lambda e: setattr(e, "engaged", False), lambda e: setattr(e, "turned", True),
                   lambda e: setattr(e, "reacted", True)):
        turn = melee("ogre", allies=0)
        change(turn.state.encounter.enemies[0])
        runs(turn, 1)
        assert "on the run" not in log(turn)


