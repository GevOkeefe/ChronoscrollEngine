"""Hellish Rebuke, Absorb Elements, Feather Fall, and how creatures react to blows."""

import pytest

from app.game import combat
from app.game.state import Intent
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from tests.conftest import Answers, ScriptedRng
from tests.test_rules import item
from tests.test_wards import log, struck, used, wizard


def ready(*spells, how="auto", class_name="wizard", enemies=("ogre",), **kwargs):
    turn = wizard(*spells, class_name=class_name, enemies=enemies, **kwargs)
    turn.actor.reactions = {s: how for s in spells}
    turn.actor.hp = turn.actor.max_hp = 200
    for enemy in turn.state.encounter.enemies:
        enemy.hp = enemy.max_hp = 100
    return turn


# --- Hellish Rebuke -----------------------------------------------------------------------

def test_flames_answer_whoever_hurt_the_caster():
    turn = ready("hellish_rebuke")
    struck(turn, 19, 3, 3, 2, 9, 9, enemy="ogre-1")
    assert turn.state.encounter.enemies[0].hp < 100 and used(turn) == 1
    lines = log(turn)
    assert lines.index("Ogre 1 attacks Ada") < lines.index("Hellish Rebuke")
    assert "c1" in turn.state.encounter.reacted


def test_a_miss_or_a_fall_brings_no_flames():
    turn = ready("hellish_rebuke")
    struck(turn, 2, enemy="ogre-1")
    assert used(turn) == 0
    turn.actor.hp = 1
    struck(turn, 19, enemy="ogre-1", fallback=6)
    assert turn.actor.hp == 0 and used(turn) == 0


def test_the_player_picks_the_slot():
    turn = ready("hellish_rebuke", how="ask")
    turn.asker = Answers("3")
    struck(turn, 19, enemy="ogre-1")
    question = turn.asker.questions[0]
    assert [key for key, _ in question.options] == ["1", "2", "3"]
    assert used(turn, "3") == 1 and "level 3 slot" in log(turn)


def test_it_is_no_action_any_more():
    turn = ready("hellish_rebuke")
    with pytest.raises(RuleError, match="is a reaction"):
        turn.cast("hellish_rebuke", 1, "ogre-1")


def test_breath_is_answered_too():
    turn = ready("hellish_rebuke", enemies=("red-dragon-wyrmling",))
    turn.rng = ScriptedRng(fallback=5)
    dragon = turn.state.encounter.enemies[0]
    turn._breathe(dragon, MONSTERS[dragon.monster].breath)
    assert dragon.hp == 100 and used(turn) == 1  # it is immune to fire, but paid for
    assert "Hellish Rebuke" in log(turn)


# --- Absorb Elements ----------------------------------------------------------------------

def burn(turn, amount=20, kind="fire"):
    return turn.harm(turn.actor, [(amount, kind)])[1]


def test_half_the_damage_until_the_next_turn():
    turn = ready("absorb_elements")
    assert burn(turn) == 10 and used(turn) == 1
    assert burn(turn) == 10 and used(turn) == 1  # one casting covers the round
    assert burn(turn, kind="cold") == 20
    turn.count_round("c1")
    turn.state.encounter.reacted = ["c1"]
    assert burn(turn) == 20


def test_the_energy_goes_into_the_next_blow():
    turn = ready("absorb_elements")
    burn(turn)
    turn.count_round("c1")
    turn.state.encounter.current = next(
        i for i, c in enumerate(turn.state.encounter.order) if c.id == "c1")
    turn.log.clear()
    turn.rng = ScriptedRng(15, 3, 5, fallback=1)
    turn.resolve_intent(Intent(type="attack", item="Dagger", target_id="ogre-1"))
    assert "The stored fire breaks out" in log(turn)
    assert not turn.state.spells


def test_it_is_gone_a_turn_later():
    turn = ready("absorb_elements")
    burn(turn)
    turn.count_round("c1")
    turn.count_round("c1")
    assert not turn.state.spells


def test_it_is_saved_for_when_it_helps():
    turn = ready("absorb_elements")
    assert burn(turn, kind="slashing") == 20 and burn(turn, 1) == 1 and used(turn) == 0
    turn.actor.spells.append("hellish_rebuke")
    turn.actor.conditions = ["paralyzed"]
    assert burn(turn) == 20


# --- Feather Fall ------------------------------------------------------------------------

def test_nobody_lands_hard():
    turn = ready("fly", "feather_fall", allies=1)
    turn.cast("fly", 3, "c2")
    flyer = turn.state.characters["c2"]
    hp = flyer.hp
    turn._lose_hold(turn.state.spells[0])
    assert flyer.hp == hp and "casts Feather Fall" in log(turn) and used(turn) == 1


def test_without_it_they_do():
    turn = ready("fly", allies=1)
    turn.cast("fly", 3, "c2")
    flyer = turn.state.characters["c2"]
    hp = flyer.hp
    turn._lose_hold(turn.state.spells[0])
    assert flyer.hp < hp


# --- creatures ----------------------------------------------------------------------------

def swing(turn, die, weapon="Dagger"):
    turn.action_used = False
    turn.log.clear()
    turn.rng = ScriptedRng(die, fallback=2)
    enemy = turn.state.encounter.enemies[0]
    hp = enemy.hp
    turn.resolve_intent(Intent(type="attack", item=weapon, target_id=enemy.id))
    return enemy.hp < hp


def knight():
    turn = ready(enemies=("knight",))
    bonus = 18 - 6  # a knight's armor class, and what the dagger adds
    return turn, bonus


def test_a_knight_parries_what_it_just_can():
    turn, needed = knight()
    assert MONSTERS["knight"].traits.parry == 2
    assert not swing(turn, needed) and "parries" in log(turn) and "vs AC 20" in log(turn)
    assert turn.state.encounter.enemies[0].reacted
    assert swing(turn, needed)  # once a round


def test_it_does_not_parry_what_would_hit_anyway_or_a_critical():
    turn, needed = knight()
    assert swing(turn, needed + 2) and "parries" not in log(turn)
    assert swing(turn, 20) and "parries" not in log(turn)


def test_an_arrow_is_not_parried():
    turn, needed = knight()
    turn.actor.items.append(item("shortbow"))
    turn.state.encounter.enemies[0].engaged = False
    for die in range(8, 14):
        swing(turn, die, "Shortbow")
        assert "parries" not in log(turn)


@pytest.mark.parametrize(("monster", "parry"), [
    ("noble", 2), ("bandit-captain", 2), ("gladiator", 3), ("erinyes", 4), ("marilith", 5),
    ("bandit", 0),
])
def test_parry_is_read_from_the_stat_block(monster, parry):
    assert MONSTERS[monster].traits.parry == parry


def test_a_stone_giant_catches_a_stone():
    turn = ready()
    turn.state.encounter.enemies[0].monster = "stone-giant"
    turn.actor.items = [item("sling")]
    turn.rng = ScriptedRng(19, 15, fallback=2)
    turn.resolve_intent(Intent(type="attack", item="Sling", target_id="ogre-1"))
    assert "catches the stone" in log(turn) and turn.state.encounter.enemies[0].hp == 100


def test_a_jelly_splits_when_cut():
    turn = ready(enemies=("ochre-jelly",))
    jelly = turn.state.encounter.enemies[0]
    turn._hurt_enemy(jelly, 10, "piercing")
    assert len(turn.living_enemies()) == 1
    told = turn._hurt_enemy(jelly, 0, "slashing")
    first, second = turn.living_enemies()
    assert first.hp == second.hp == first.max_hp == 45 and "splits in two" in told
    assert second.engaged == first.engaged and second.offspring
    ids = [c.id for c in turn.state.encounter.order]
    assert ids.index(second.id) == ids.index(first.id) + 1
    assert turn.state.encounter.active_id is not None


def test_it_splits_twice_at_most_and_only_with_enough_left():
    turn = ready(enemies=("ochre-jelly",))
    jelly = turn.state.encounter.enemies[0]
    for _ in range(4):
        turn._hurt_enemy(jelly, 2, "lightning")
    assert len(turn.living_enemies()) == 3
    small = ready(enemies=("ochre-jelly",))
    enemy = small.state.encounter.enemies[0]
    enemy.hp = 9
    small._hurt_enemy(enemy, 4, "slashing")
    assert len(small.living_enemies()) == 1


def test_halves_bring_no_more_experience():
    turn = ready(enemies=("ochre-jelly",))
    turn._hurt_enemy(turn.state.encounter.enemies[0], 2, "slashing")
    first, second = turn.living_enemies()
    before = turn.actor.xp
    told = turn._hurt_enemy(second, 99, "fire")
    assert turn.actor.xp == before and "XP" not in told and "defeated" in told
    turn._hurt_enemy(first, 99, "fire")
    assert turn.actor.xp == before + MONSTERS["ochre-jelly"].xp


def test_the_new_one_takes_its_turn():
    turn = ready(enemies=("ochre-jelly",))
    turn._hurt_enemy(turn.state.encounter.enemies[0], 2, "slashing")
    turn.rng = ScriptedRng(fallback=10)
    turn.log.clear()
    combat.end_turn(turn)
    attacks = [line for line in turn.log if " attacks Ada" in line]
    assert len(attacks) == 2
