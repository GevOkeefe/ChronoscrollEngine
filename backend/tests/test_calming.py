"""Creatures that stop fighting, or stop casting."""

import pytest

from app.game import combat, companions
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from tests.conftest import ScriptedRng
from tests.test_magic import active, again, caster, log
from tests.test_sustained import foe, refused


def test_a_charmed_creature_does_nothing_until_it_is_harmed():
    turn = caster("wizard", "charm_person", enemies=("bandit", "bandit"), rolls=(1, 1))
    turn.cast("charm_person", 1, "bandit-1")
    assert turn.at_peace(foe(turn)) and not turn.at_peace(foe(turn, 1))
    turn.log.clear()
    turn.enemy_turn("bandit-1", "c1")
    assert log(turn) == "Bandit 1 is charmed and does nothing"
    turn._hurt_enemy(foe(turn), 1)
    assert not turn.at_peace(foe(turn)) and active(turn) == []


def test_it_saves_with_advantage_in_a_fight_but_a_beast_does_not():
    turn = caster("druid", "charm_person", enemies=("bandit",), rolls=(1, 20))
    turn.cast("charm_person", 1, "bandit-1")
    assert active(turn) == []
    turn = caster("druid", "animal_friendship", enemies=("wolf",), rolls=(1, 20))
    turn.cast("animal_friendship", 1, "wolf-1")
    assert active(turn) == ["animal_friendship"]


@pytest.mark.parametrize(("key", "enemy", "why"), [
    ("charm_person", "wolf", "only on a humanoid"),
    ("animal_friendship", "bandit", "only on a beast"),
    ("animal_friendship", "giant-eagle", "too clever"),
    ("command", "zombie", "immune|undead"),
    ("command", "wight", "undead"),
    ("suggestion", "wolf", "immune"),
    ("silence", "ogre", "casts no spells"),
])
def test_who_is_beyond_such_magic(key, enemy, why):
    turn = caster("bard", key, enemies=(enemy,))
    slots = {k: p.used for k, p in turn.actor.spell_slots.items()}
    refused(turn, why, lambda: turn.cast(key, 0, f"{enemy}-1"))
    assert slots == {k: p.used for k, p in turn.actor.spell_slots.items()}


def test_calm_emotions_reaches_every_humanoid():
    turn = caster("cleric", "calm_emotions", enemies=("bandit", "wolf", "bandit"))
    turn.rng = ScriptedRng(1, 1)
    turn.cast("calm_emotions", 2, None)
    assert [turn.at_peace(e) for e in turn.state.encounter.enemies] == [True, False, True]
    assert turn.crowd() == [foe(turn, 1)]  # a fireball would spare the others
    again(turn).cast("bless", 1, "c1")  # another spell that needs concentration
    assert not turn.at_peace(foe(turn))


def test_once_all_have_stopped_the_fight_is_over():
    turn = caster("bard", "suggestion", enemies=("bandit", "ogre"), rolls=(1,))
    turn.cast("suggestion", 2, "bandit-1")
    turn.end_if_won()
    assert turn.state.encounter.enemies  # the ogre fights on
    foe(turn, 1).hp = 0
    xp = turn.actor.xp
    turn.end_if_won()
    assert not turn.state.encounter.enemies and active(turn) == []
    assert turn.actor.xp == xp + MONSTERS["bandit"].xp
    assert "Nobody wants to fight any more" in log(turn)


def test_companions_leave_the_peaceful_alone_unless_told():
    turn = caster("bard", "suggestion", enemies=("bandit",), rolls=(1,))
    turn.cast("suggestion", 2, "bandit-1")
    wolf = turn.join(turn.actor, "wolf", "Fang", "ally")
    companions.take_turn(turn, "c1")
    assert turn.at_peace(foe(turn))
    companions.command(turn.state, wolf.id, "attack", "bandit-1")
    turn.rng = ScriptedRng(19, 5, 5)
    companions.take_turn(turn, "c1")
    assert not turn.at_peace(foe(turn))


def test_a_command_costs_one_turn_and_no_concentration():
    turn = caster("cleric", "command", enemies=("priest",), rolls=(1,))
    turn.cast("command", 1, "priest-1")
    from app.game.state import ActiveSpell
    turn.state.spells = [*turn.state.spells, ActiveSpell(
        spell="bless", caster_id="priest-1", targets=["priest-1"])]
    turn.log.clear()
    combat.end_turn(turn)
    assert "Priest 1 is under command and does nothing" in log(turn)
    assert active(turn) == ["bless"]  # the command is over as the cleric's turn begins


def test_a_silenced_priest_reaches_for_its_mace():
    turn = caster("bard", "silence", enemies=("priest",))
    turn.cast("silence", 2, "priest-1")
    turn.log.clear()
    turn.enemy_turn("priest-1", "c1")
    assert "casts" not in log(turn) and "attacks" in log(turn)
    turn.end_enemy_turn("priest-1")
    assert active(turn) == [] and "leaves the silence" in log(turn)


def test_held_in_the_silence_it_stays_silent():
    turn = caster("bard", "silence", "web", enemies=("priest",), allies=1, rolls=(1,))
    turn.cast("web", 2, None)
    turn.state.spells[0].caster_id = "c2"  # somebody else holds the web
    again(turn).cast("silence", 2, "priest-1")
    turn.end_enemy_turn("priest-1")
    assert sorted(active(turn)) == ["silence", "web"]


def test_a_silenced_harpy_cannot_sing():
    turn = caster("bard", "silence", enemies=("harpy",))
    turn.cast("silence", 2, "harpy-1")
    turn.log.clear()
    turn.enemy_turn("harpy-1", "c1")
    assert "sings" not in log(turn)


def test_in_a_quiet_moment_they_are_a_matter_for_the_story():
    for key in ("charm_person", "command", "suggestion", "calm_emotions", "silence"):
        turn = caster("bard", key, enemies=())
        turn.cast(key, 0, None)
        assert "plays out in the story" in log(turn)


def test_twins_and_higher_slots_reach_more():
    turn = caster("bard", "charm_person", enemies=("bandit",) * 3)
    turn.rng = ScriptedRng(fallback=1)
    turn.cast("charm_person", 2, "bandit-2")
    assert turn.state.spells[0].targets == ["bandit-2", "bandit-1"]
    with pytest.raises(RuleError):
        turn.cast("charm_person", 2, "bandit-3")  # the action is spent
