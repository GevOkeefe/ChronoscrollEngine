"""Powers that frighten, blind, sicken or stun, and the duergar's growth."""

import json

import pytest

from app.game import prose
from app.game.prompt_state import state_json
from app.game.state import ActiveSpell, Companion
from app.rules.data import MONSTERS
from app.rules.monsters import ALL_MONSTERS
from tests.test_archery import fight
from tests.test_enemy_magic import acts, foe, why
from tests.test_magic import log

HIT, FAIL, HOLD = 19, 1, 20


def next_turn(turn, *rolls, number=0):
    """All of the creature's turn: its beginning, its actions and its end."""
    enemy = foe(turn, number)
    turn.start_enemy_turn(enemy)
    acts(turn, *rolls, number=number)
    turn.end_enemy_turn(enemy.id)


@pytest.mark.parametrize(("key", "dc", "ability", "condition", "crowd", "free", "once"), [
    ("mummy", 11, "wis", "frightened", False, True, False),
    ("ghost", 13, "wis", "frightened", True, False, True),
    ("sea-hag", 11, "wis", "frightened", True, True, True),
    ("quasit", 10, "wis", "frightened", False, False, True),
    ("ghast", 10, "con", "poisoned", False, True, False),
    ("dust-mephit", 10, "dex", "blinded", True, False, False),
    ("gibbering-mouther", 13, "dex", "blinded", False, True, False),
    ("vrock", 14, "con", "stunned", True, False, True),
])
def test_the_powers_are_read_from_the_data(key, dc, ability, condition, crowd, free, once):
    power = ALL_MONSTERS[key].power
    assert (power.dc, power.ability, power.condition) == (dc, ability, condition)
    assert (power.crowd, power.free, power.once) == (crowd, free, once)


def test_what_is_left_out_has_no_power():
    for key in ("harpy", "goblin", "ogre"):
        assert ALL_MONSTERS[key].power is None


# --- the mummy -------------------------------------------------------------------------

def test_a_mummy_glares_and_strikes():
    turn = fight("mummy")
    wis = turn.actor.save_modifier("wis")
    next_turn(turn, 10 - wis, 2)  # missed by one
    assert turn.actor.conditions == ["frightened"] and "attacks Ada" in log(turn)
    next_turn(turn, 2)
    assert turn.actor.conditions == []  # at the end of its next turn


def test_who_fails_badly_is_paralyzed_too():
    turn = fight("mummy")
    next_turn(turn, 6 - turn.actor.save_modifier("wis"), 2)
    assert set(turn.actor.conditions) == {"frightened", "paralyzed"}
    assert "is frightened and paralyzed" in log(turn)


def test_who_withstands_one_mummy_withstands_them_all():
    turn = fight("mummy", "mummy")
    acts(turn, HOLD, 2)
    assert turn.actor.conditions == [] and turn.state.encounter.braved == ["c1:mummy"]
    acts(turn, 2, number=1)
    assert "Dreadful Glare" not in log(turn)
    turn.end_encounter("over")
    assert turn.state.encounter.braved == []


def test_a_glare_ends_with_the_mummy():
    turn = fight("mummy")
    next_turn(turn, FAIL, 2)
    foe(turn).hp = 0
    turn.loosen()
    assert turn.actor.conditions == [] and why(turn) == []


def test_the_blind_and_the_brave_do_not_care():
    turn = fight("mummy")
    turn.actor.conditions = ["blinded"]
    assert "Dreadful Glare" not in log(acts(turn, 2))
    turn.actor.conditions = []
    turn.state.spells = [ActiveSpell(
        id="s", spell="heroism", caster_id="c1", targets=["c1"], level=1, rounds=10)]
    assert "Dreadful Glare" not in log(acts(turn, 2))


# --- the whole party --------------------------------------------------------------------

def test_a_ghost_frightens_everyone_once():
    turn = acts(fight("ghost", allies=1), FAIL, HOLD)
    assert turn.actor.conditions == ["frightened"]
    assert turn.state.characters["c2"].conditions == []
    assert "attacks" not in log(turn) and len(why(turn)) == 1  # it was its action
    turn.end_character_turn(turn.actor)
    assert turn.actor.conditions == ["frightened"]
    turn.rng.values = [HOLD]
    turn.end_character_turn(turn.actor)
    assert turn.actor.conditions == []
    assert "Horrifying Visage" not in log(acts(turn, 2))


def test_a_vrock_stuns_for_one_round():
    if "vrock" not in MONSTERS:
        pytest.skip("only for the human DM")
    turn = fight("vrock")
    next_turn(turn, FAIL)
    assert turn.actor.conditions == ["stunned"]
    next_turn(turn, 2, 2)
    assert turn.actor.conditions == [] and "no longer stunned" in "\n".join(turn.log)


def test_a_sea_hag_is_hard_to_get_used_to():
    turn = acts(fight("sea-hag"), FAIL, 2)
    assert turn.actor.conditions == ["frightened"] and "attacks Ada" in log(turn)
    turn.log.clear()
    turn.rng.values = [HOLD, 2]
    turn.end_character_turn(turn.actor)
    assert turn.actor.conditions == ["frightened"] and "disadvantage" in log(turn)


# --- what comes back ----------------------------------------------------------------------

def test_a_mephits_dust_recharges():
    turn = acts(fight("dust-mephit", late=True), HOLD)
    if "Blinding Breath" not in log(turn):  # it may put someone to sleep first
        turn = acts(turn, HOLD)
    assert "Blinding Breath" in log(turn) and foe(turn).spent == ["Blinding Breath"]
    assert "Blinding Breath" not in log(acts(turn, 5, 2))
    assert "Blinding Breath" in log(acts(turn, 6, FAIL))
    assert turn.actor.conditions == ["blinded"]


def test_a_ghasts_stench_lasts_until_its_next_turn():
    turn = fight("ghast")
    next_turn(turn, FAIL, 2)
    assert turn.actor.conditions == ["poisoned"]
    turn.start_enemy_turn(foe(turn))
    assert turn.actor.conditions == []
    acts(turn, HOLD, 2)
    assert "Stench" in log(turn)
    assert "Stench" not in log(acts(turn, 2))


def test_companions_are_not_troubled():
    turn = fight("quasit")
    turn.state.companions = [Companion(
        id="pet", owner_id="c1", monster="wolf", name="Fang", kind="ally", hp=11, max_hp=11)]
    acts(turn, 2, target="pet")
    assert "Scare" not in log(turn)
    assert "Scare" in log(acts(turn, FAIL))


# --- the duergar ---------------------------------------------------------------------------

def test_a_duergar_grows_once_and_hits_twice_as_hard():
    turn = acts(fight("duergar"))
    assert log(turn) == "Duergar 1 grows to twice its size"
    acts(turn, HIT, 3, 3)  # a javelin: 2d6+2 by now
    assert turn.actor.hp == 60 - 8
    acts(turn, HIT, 4, 4)  # its pick: 2d8+2
    assert turn.actor.hp == 52 - 10 and "grows" not in log(turn)
    turn.rng.values = [2, 15]
    assert turn.enemy_save(foe(turn), "str", 12)[0]


# --- telling ---------------------------------------------------------------------------------

def test_neither_story_nor_prompt_carries_the_figures():
    turn = fight("mummy")
    next_turn(turn, FAIL, 2)
    told = prose.tell(turn.log)
    assert "DC" not in told and "save" not in told
    state = json.loads(state_json(turn))
    assert "braved" not in json.dumps(state) and "beats" not in json.dumps(state)
