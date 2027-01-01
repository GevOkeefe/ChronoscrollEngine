"""Creatures that charge, pounce, rampage, burn whoever strikes them, or burst at the end."""

import json

import pytest

from app.game import prose
from app.game.engine import GameState
from app.game.prompt_state import state_json
from app.game.state import ActiveSpell, Companion
from app.rules.monsters import ALL_MONSTERS
from app.rules.spell_effects import EFFECTS
from tests.test_archery import fight, fresh
from tests.test_enemy_magic import acts, foe, why
from tests.test_magic import again, log
from tests.test_talents import fighting

HIT, MISS, FAIL, HOLD = 19, 2, 1, 20


def hero_against(enemy, weapon="longsword", class_name="fighter", allies=0, **extra):
    turn = fresh(fighting(class_name, None, 5, (weapon,) if weapon else (),
                          enemies=(enemy,), allies=allies))
    turn.actor.masteries = []
    return turn


def strike(turn, *rolls, fallback=1):
    weapon = turn.actor.items[0].id if turn.actor.items else None
    again(turn, *rolls, fallback=fallback).attack(foe(turn).id, weapon)
    return log(turn)


# --- the data ------------------------------------------------------------------------

@pytest.mark.parametrize(("key", "weapon", "extra", "dc", "follow"), [
    ("boar", "Tusk", ("1d6", "slashing"), 11, None),
    ("elk", "Ram", ("2d6", ""), 13, None),
    ("centaur", "Pike", ("3d6", "piercing"), 0, None),
    ("minotaur", "Gore", ("2d8", "piercing"), 14, None),
    ("lion", "Claw", None, 13, "Bite"),
    ("warhorse", "Hooves", None, 14, "Hooves"),
    ("elephant", "Gore", None, 12, "Stomp"),
    ("wereboar-boar", "Tusks", ("2d6", "slashing"), 13, None),
])
def test_charges_are_read_from_the_data(key, weapon, extra, dc, follow):
    rush = ALL_MONSTERS[key].rush
    assert (rush.attack.name, rush.charge.extra, rush.charge.dc) == (weapon, extra, dc)
    assert (rush.follow.name if rush.follow else None) == follow


def test_every_charge_and_burst_of_the_data_is_understood():
    from app.rules import srd
    for record in srd.load("Monsters"):
        names = {a["name"].split(" (")[0] for a in record.get("special_abilities", [])}
        monster = ALL_MONSTERS[record["index"]]
        # A wereboar in human form lists the charge, but has no tusks.
        if names & {"Charge", "Trampling Charge", "Pounce"} and not monster.key.endswith("human"):
            assert monster.rush, monster.key
        assert bool(monster.burst) == bool(names & {"Death Burst", "Death Throes"}), monster.key
        assert bool(monster.rampage) == ("Rampage" in names), monster.key


# --- charging ------------------------------------------------------------------------

def test_a_boar_charges_once():
    turn = acts(fight("boar"), HIT, 3, 4, FAIL)  # 1d6+1, 1d6, the save
    assert "Boar 1 attacks Ada in a charge (Tusk)" in log(turn)
    assert turn.actor.hp == 60 - 4 - 4 and turn.actor.conditions == ["prone"]
    turn.actor.conditions = []
    acts(turn, HIT, 3)
    assert "charge" not in log(turn) and turn.actor.conditions == []


def test_a_good_footing_withstands_a_charge():
    turn = acts(fight("boar"), HIT, 3, 4, HOLD)
    assert turn.actor.hp == 52 and turn.actor.conditions == []


def test_a_miss_knocks_nobody_down():
    turn = acts(fight("lion"), MISS)
    assert turn.actor.conditions == [] and log(turn).count("attacks") == 1


def test_a_lion_pounces_and_bites_who_is_down():
    turn = acts(fight("lion"), HIT, 3, FAIL, 10, 12, 4)
    assert "in a pounce (Claw)" in log(turn) and "again (Bite)" in log(turn)
    assert "advantage" in log(turn).split("again (Bite)")[1]
    acts(turn, HIT, 3)
    assert "pounce" not in log(turn) and "again" not in log(turn)


def test_who_stands_is_not_bitten():
    assert "again" not in log(acts(fight("lion"), HIT, 3, HOLD))


def test_whoever_strikes_first_takes_its_run_up_away():
    turn = hero_against("boar")
    strike(turn, MISS, MISS)
    assert "charge" not in log(acts(turn, HIT, 3))


def test_a_lone_centaur_shoots_and_charges_when_it_closes_in():
    turn = acts(fight("centaur"), MISS, MISS)
    assert log(turn).count("from afar") == 2
    acts(turn, HIT, 1, 1, 1, 1, MISS)
    assert "in a charge (Pike)" in log(turn) and "(Hooves)" in log(turn)
    assert turn.actor.hp == 60 - 1 - 4 - 3  # 1d10+4 and 3d6


def test_what_is_held_fast_cannot_charge():
    turn = fight("boar")
    key = next(k for k, e in EFFECTS.items() if e.snared)
    turn.state.spells = [ActiveSpell(
        id="s", spell=key, caster_id="c1", targets=[foe(turn).id], level=1, rounds=10)]
    assert "charge" not in log(acts(turn, MISS, MISS))


def test_a_companion_is_hurt_by_a_charge_but_does_not_fall():
    turn = fight("lion")
    turn.state.companions = [Companion(
        id="pet", owner_id="c1", monster="wolf", name="Fang", kind="ally", hp=40, max_hp=40)]
    acts(turn, HIT, 3, target="pet")
    assert "in a pounce" in log(turn) and "again" not in log(turn)


# --- recklessness, blood and rampage ----------------------------------------------------

def test_a_reckless_berserker_hits_and_is_hit_more_easily():
    turn = hero_against("berserker")
    acts(turn, MISS, HIT, 1)
    assert "attacks recklessly" in log(turn) and "(advantage)" in log(turn)
    assert turn.attack_mode(foe(turn).id) == "advantage"
    assert "(advantage)" in strike(turn, MISS, MISS, MISS, MISS)
    turn.start_enemy_turn(foe(turn))
    assert turn.attack_mode(foe(turn).id) == "none"


def test_sharks_smell_blood():
    turn = fight("hunter-shark")
    assert "advantage" not in log(acts(turn, MISS))
    turn.actor.hp -= 1
    assert "(advantage)" in log(acts(turn, MISS, MISS))


def test_a_gnoll_goes_on_a_rampage():
    turn = fight("gnoll", allies=1)
    foe(turn).engaged, turn.actor.hp = True, 1
    acts(turn, HIT, 3, HIT, 2)
    assert turn.actor.hp == 0 and "goes on a rampage" in log(turn)
    ally = turn.state.characters["c2"]
    assert ally.hp < ally.max_hp
    acts(turn, MISS, target="c2")
    assert "rampage" not in log(turn)


def test_no_rampage_with_a_bow_or_without_another_victim():
    turn = fight("gnoll", allies=1)
    turn.actor.hp = 1
    acts(turn, HIT, 3)
    assert turn.actor.hp == 0 and "from afar" in log(turn) and "rampage" not in log(turn)
    turn = fight("gnoll")
    foe(turn).engaged, turn.actor.hp = True, 1
    assert "rampage" not in log(acts(turn, HIT, 3))


def test_a_knight_is_brave():
    turn = fight("knight")
    fear = next(e for e in EFFECTS.values() if e.condition == "frightened" and e.save == "wis")
    turn.rng.values = [2, 19]
    assert turn._resists(foe(turn), fear, 13)


# --- flames and bursts --------------------------------------------------------------------

def test_an_azer_burns_whoever_strikes_it():
    turn = hero_against("azer")
    strike(turn, HIT, 1, 7, MISS)
    assert "burns whoever touches it" in log(turn) and turn.actor.hp == 60 - 7


@pytest.mark.parametrize("weapon", ["longbow", "glaive"])
def test_distance_keeps_the_flames_away(weapon):
    turn = hero_against("azer", weapon)
    strike(turn, HIT, 1, HIT, 1)
    assert "burns" not in log(turn) and turn.actor.hp == 60


def test_who_is_felled_by_the_flames_stops_striking():
    turn = hero_against("azer")
    turn.actor.hp = 3
    strike(turn, HIT, 1, 7, HIT, 1, 7)
    assert turn.actor.status == "dying" and log(turn).count("attacks Azer") == 1


def test_a_mephit_bursts_beside_its_slayer():
    turn = hero_against("magma-mephit", allies=1)
    foe(turn).hp = 1
    strike(turn, HIT, 1, 4, 4, FAIL)
    assert "Magma Mephit 1 bursts" in log(turn) and turn.actor.hp == 60 - 8
    assert turn.state.characters["c2"].hp == turn.state.characters["c2"].max_hp


def test_a_mephit_shot_down_bursts_alone():
    turn = hero_against("magma-mephit", "longbow")
    foe(turn).hp = 1
    assert "bursts" not in strike(turn, HIT, 1) and turn.actor.hp == 60


def test_dust_blinds_and_outlasts_the_mephit():
    turn = hero_against("dust-mephit")
    turn.spawn_enemy("ogre")
    foe(turn).hp = 1
    strike(turn, HIT, 1, FAIL)
    assert turn.actor.conditions == ["blinded"] and why(turn)[0].ability == "con"
    turn.loosen()
    assert turn.actor.conditions == ["blinded"]
    turn.rng.values = [HOLD]
    turn.end_character_turn(turn.actor)
    assert turn.actor.conditions == []


def test_a_companion_can_be_caught_in_it():
    turn = hero_against("magma-mephit")
    wolf = Companion(
        id="pet", owner_id="c1", monster="wolf", name="Fang", kind="ally", hp=5, max_hp=11)
    turn.state.companions = [wolf]
    foe(turn).hp = 1
    turn.rng.values = [HIT, 1, 1, 1, 6, 6, FAIL]
    turn.companion_attack(wolf, foe(turn))
    assert "bursts" in log(turn) and turn.state.companions == []


# --- telling and loading --------------------------------------------------------------------

def test_the_story_has_no_numbers():
    turn = acts(fight("lion"), HIT, 3, FAIL, 10, 12, 4)
    told = prose.tell(turn.log)
    assert "Lion 1 attacks Ada in a pounce" in told
    other = hero_against("azer")
    strike(other, HIT, 1, 7, MISS)
    told += prose.tell(other.log)
    for bad in ("DC", "AC", "d20", "HP", "("):
        assert bad not in told, told


def test_an_older_fight_loads():
    turn = fight("berserker")
    saved = json.loads(turn.state.model_dump_json())
    del saved["encounter"]["enemies"][0]["reckless"]
    turn.state = GameState.model_validate(saved)
    acts(turn, MISS, MISS)
    assert foe(turn).reckless and "reckless" not in state_json(turn)
