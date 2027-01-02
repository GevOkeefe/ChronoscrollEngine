"""Lycanthropes that change their shape, and the dead that do not rest."""

import pytest

from app.game import combat, rest
from app.game.state import Restless, RestProposal
from app.rules.data import MONSTERS
from app.rules.monsters import ALL_MONSTERS
from tests.conftest import ScriptedRng
from tests.test_archery import fight
from tests.test_enemy_magic import acts, foe
from tests.test_magic import log

HIT, MISS = 19, 2


# --- the data ------------------------------------------------------------------------

def test_who_changes_and_into_what():
    for kind in ("werewolf", "wererat", "wereboar", "weretiger", "werebear"):
        human, hybrid = MONSTERS[f"{kind}-human"], MONSTERS[f"{kind}-hybrid"]
        assert (human.changes_to, hybrid.dies_as) == (hybrid.key, human.key)
        assert human.hp == hybrid.hp and not hybrid.changes_to
    assert MONSTERS["werewolf-wolf"].dies_as == "werewolf-human"
    others = {k for k, m in ALL_MONSTERS.items() if m.changes_to or m.dies_as}
    assert len(others) == 15  # no imp, mimic or doppelganger


def test_who_raises_the_dead():
    assert MONSTERS["wraith"].raises == ("Create Specter", "specter")
    shadow = MONSTERS["shadow"].attacks[0].rider.rises
    wight = MONSTERS["wight"].attacks[0].rider.rises
    assert (shadow.monster, shadow.slow, shadow.not_evil) == ("shadow", False, True)
    assert (wight.monster, wight.slow, wight.not_evil) == ("zombie", True, False)
    rising = {k for k, m in MONSTERS.items() if any(a.rider and a.rider.rises for a in m.attacks)}
    assert rising == {"shadow", "wight"}


# --- shapes --------------------------------------------------------------------------

def test_a_wounded_werewolf_spends_a_turn_on_changing():
    turn = fight("werewolf-human")
    wolf = foe(turn)
    key = wolf.id
    acts(turn, MISS, MISS)
    assert wolf.monster == "werewolf-human"  # unhurt, it has no reason to
    wolf.hp -= 10
    hp = turn.actor.hp
    acts(turn)
    assert "changes shape" in log(turn) and turn.actor.hp == hp
    assert (wolf.monster, wolf.armor_class, wolf.id) == ("werewolf-hybrid", 12, key)
    assert wolf.hp == wolf.max_hp - 10 and wolf.name == "Werewolf 1"
    acts(turn, MISS, MISS)
    assert "(Bite)" in log(turn) and "(Claws)" in log(turn)


def test_a_name_of_its_own_is_kept():
    turn = fight("werewolf-human")
    wolf = foe(turn)
    wolf.name, wolf.hp = "Old Garrick", 30
    acts(turn)
    assert wolf.name == "Old Garrick" and wolf.monster == "werewolf-hybrid"


def test_in_death_it_is_human_again():
    turn = fight("werewolf-hybrid", "goblin")
    turn._hurt_enemy(foe(turn), 200)
    assert turn.state.loot.remains[-1].monster == "werewolf-human"


def test_the_fall_says_so():
    turn = fight("werewolf-wolf", "goblin")
    assert "turns human again" in turn._hurt_enemy(foe(turn), 200)
    assert "human" not in turn._hurt_enemy(foe(turn, 1), 200)


# --- a wraith ------------------------------------------------------------------------

def fallen(monster, *more, allies=2, dead="c3"):
    turn = fight(monster, *more, allies=allies)
    combat.sync(turn)
    turn.character(dead).die()
    return turn


def specters(turn):
    return [e for e in turn.living_enemies() if e.monster == "specter"]


def test_a_wraith_calls_one_specter_instead_of_attacking():
    turn = fallen("wraith")
    hp = turn.actor.hp
    acts(turn)
    assert len(specters(turn)) == 1 and turn.actor.hp == hp
    assert specters(turn)[0].name == f"Specter of {turn.character('c3').name}"[:40]
    turn.character("c2").die()
    acts(turn, MISS)
    assert len(specters(turn)) == 1  # once a fight
    combat.sync(turn)
    assert specters(turn)[0].id in {e.id for e in turn.state.encounter.order}


def test_two_wraiths_do_not_call_the_same_spirit():
    turn = fallen("wraith", "wraith")
    acts(turn)
    acts(turn, MISS, number=1)
    assert len(specters(turn)) == 1


def test_an_old_body_has_no_spirit_left():
    turn = fight("wraith", allies=2)
    turn.character("c3").die()  # before the fight began
    turn.state.encounter.order = []
    combat.sync(turn)
    acts(turn, MISS)
    assert specters(turn) == []


# --- those who come back -------------------------------------------------------------

def drained_to_death(monster="shadow", alignment="neutral"):
    turn = fight(monster, allies=1)
    victim = turn.character("c2")
    victim.alignment = alignment
    victim.hp = 2
    foe(turn).engaged = True  # hand to hand, not with a bow
    acts(turn, HIT, 6, 6, 6, 6, 6, target="c2")
    assert victim.hp == 0, log(turn)
    return turn, victim


def night(turn, kind, *rolls, fallback=20):
    """A rest with nobody else about: every roll for a visitor is a 20."""
    turn.state.encounter.enemies, turn.state.encounter.order = [], []
    turn.log.clear()
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    quiet = rest.resolve_night(turn, RestProposal(kind=kind, proposed_by="c1"))
    return quiet, turn.living_enemies()


@pytest.mark.parametrize("kind", ["short", "long"])
def test_whom_a_shadow_kills_comes_back_in_any_rest(kind):
    turn, victim = drained_to_death()
    victim.die()
    quiet, risen = night(turn, kind, 1)
    assert not quiet and [e.monster for e in risen] == ["shadow"]
    assert risen[0].name == f"Shadow of {victim.name}"[:40]
    assert night(turn, kind)[0]  # and only once


def test_whom_a_wight_kills_waits_for_a_long_rest():
    turn, victim = drained_to_death("wight")
    victim.die()
    assert night(turn, "short")[0]
    quiet, risen = night(turn, "long", 2)
    assert not quiet and [e.monster for e in risen] == ["zombie"]
    assert risen[0].name == f"Risen {victim.name}"


def test_who_lives_after_all_stays_themselves():
    turn, victim = drained_to_death()
    assert turn.state.encounter.restless
    victim.revive()
    assert night(turn, "long")[0] and turn.state.encounter.restless == []
    turn, victim = drained_to_death()  # unconscious, but not dead
    victim.stabilize()
    assert night(turn, "long")[0]


def test_the_evil_make_no_shadows():
    turn, _ = drained_to_death(alignment="chaotic_evil")
    assert turn.state.encounter.restless == []


def test_a_miss_or_an_ordinary_death_marks_nobody():
    turn = fight("goblin", allies=1)
    turn.character("c2").hp = 1
    acts(turn, HIT, 6, target="c2")
    assert turn.character("c2").hp == 0 and turn.state.encounter.restless == []


def test_somebody_who_left_does_not_come_back():
    turn = fight("goblin", allies=1)
    turn.state.encounter.restless = [Restless(character_id="gone", monster="shadow")]
    assert turn.who_rises("long") == []
