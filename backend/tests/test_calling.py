"""Creatures that magic items call: who comes, how long they stay, and what sends them away."""

import re

import pytest

from app.game import combat, companions
from app.game.calling import MAX_COMPANIONS
from app.game.magic import concentration_of
from app.game.rest import resolve_night
from app.game.state import MAX_LIVING_ENEMIES, Companion, GameState, RestProposal
from app.rules import calling, gear, srd
from app.rules.character import RuleError
from app.rules.items import MAGIC_ITEMS
from app.rules.monsters import ALL_MONSTERS
from tests.conftest import ScriptedRng
from tests.test_magic import log
from tests.test_wearing import ready

CALLS = {name: c.calls for name, c in gear.CHARGED.items() if c.calls}
GEM, BOWL = "Water Elemental Gem", "Bowl of Commanding Water Elementals"
PYTHON, SILVER = "Staff of the Python", "Silver Horn of Valhalla"


def use(turn, name, *rolls, fallback=2):
    turn.action_used = False
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    return turn.use_item(name, None)


def called(turn):
    return [c.monster for c in turn.state.companions]


# --- the data ---------------------------------------------------------------------

def test_every_item_and_creature_is_real():
    assert set(CALLS) <= set(MAGIC_ITEMS) and len(CALLS) == 9 + 3 + 4 + 4 + 4 + 1 + 2
    for name, call in CALLS.items():
        text = " ".join(srd.text(MAGIC_ITEMS[name]).lower().split())
        for creature in call.creatures:
            assert creature in ALL_MONSTERS, creature
            creature = creature.removeprefix("giant-") if creature == "giant-fly" else creature
            assert len(call.creatures) == 1 or creature.replace("-", " ") in text, (name, creature)
        if call.needs:
            assert {"medium": "all medium armor"}.get(
                call.needs, calling.TRAINING[call.needs]) in text
        if "d" in call.count:
            assert call.count.replace("+", " + ") in text, name
        assert call.held == (
            "conjure elemental" in text or "as long as you concentrate" in text), name


def test_bags_have_eight_creatures_in_the_order_of_the_text():
    for name, call in calling.BAGS.items():
        text = srd.text(MAGIC_ITEMS[name])
        rows = re.findall(r"\|\s*0?(\d)\s*\|\s*([A-Za-z ]+?)\s*\|", text)
        assert [r[1].lower().replace(" ", "-") for r in rows] == list(call.creatures), name


def test_they_say_what_they_do():
    assert gear.works("Silver Horn of Valhalla").startswith("Calls 2d4+2 berserkers")
    assert "without training in medium armor they attack you" in gear.works(
        "Bronze Horn of Valhalla")
    assert "while you concentrate" in gear.works(GEM)
    assert "one of 8 beasts" in gear.works("Gray Bag of Tricks")
    assert "a giant fly to carry you" in gear.works("Ebony Fly Figurine of Wondrous Power")


# --- calling ----------------------------------------------------------------------

def test_a_figurine_fights_and_returns_after_a_long_rest():
    name = "Golden Lions Figurine of Wondrous Power"
    turn = ready(name)
    scene = use(turn, name)
    assert called(turn) == ["lion", "lion"] and turn.action_used and "fights for" in scene
    assert all(c.command.action == "hold" for c in turn.state.companions)
    companions.take_turn(turn, "c1")  # they arrive, and act from the next turn on
    assert "attacks" not in log(turn)
    turn.rng = ScriptedRng(fallback=15)
    companions.take_turn(turn, "c1")
    assert "attacks Ogre" in log(turn)
    with pytest.raises(RuleError, match="no charges"):
        use(turn, name)
    turn.recharge(turn.actor)
    assert turn.actor.find_item(name).charges_left == 1


def test_a_bag_gives_three_beasts_by_the_dice():
    turn = ready("Gray Bag of Tricks")
    for rolled in (1, 7, 8):
        use(turn, "Gray Bag of Tricks", rolled)
    assert called(turn) == ["weasel", "dire-wolf", "giant-elk"]
    with pytest.raises(RuleError, match="no charges"):
        use(turn, "Gray Bag of Tricks", 1)


def test_they_leave_when_the_fight_ends():
    turn = ready("Gray Bag of Tricks", GEM)
    combat.sync(turn)
    use(turn, "Gray Bag of Tricks", 7)
    use(turn, GEM)
    assert len(turn.state.companions) == 2
    turn.state.encounter.enemies[0].hp = 0
    turn.end_if_won()
    assert turn.state.companions == [] and concentration_of(turn.state, "c1") is None
    assert "vanishes" in log(turn)


def test_they_leave_with_a_rest():
    turn = ready("Gray Bag of Tricks", enemies=())
    use(turn, "Gray Bag of Tricks", 7)
    resolve_night(turn, RestProposal(kind="short", proposed_by="c1"))
    assert turn.state.companions == []


# --- elementals -------------------------------------------------------------------

def test_a_gem_is_used_up_and_needs_concentration():
    turn = ready(GEM)
    use(turn, GEM)
    assert called(turn) == ["water-elemental"]
    assert all(i.name != GEM for i in turn.actor.items)
    assert concentration_of(turn.state, "c1") is not None
    turn.rng = ScriptedRng(1)
    turn.test_concentration(turn.actor, 30)
    assert turn.state.companions == [] and "Water Elemental vanishes" in log(turn)


def test_one_elemental_at_a_time():
    turn = ready(BOWL, GEM)
    use(turn, BOWL)
    use(turn, GEM)
    assert called(turn) == ["water-elemental"] and len(turn.state.spells) == 1


def test_another_spell_ends_the_hold():
    turn = ready(GEM, class_name="cleric")
    turn.actor.spells = ["bless"]
    use(turn, GEM)
    turn.action_used = False
    turn.cast("bless", 1, "c1")
    assert turn.state.companions == []


def test_when_the_caller_falls_the_elemental_leaves():
    turn = ready(GEM)
    use(turn, GEM)
    turn.actor.hp = 0
    turn.test_concentration(turn.actor, 5)
    assert turn.state.companions == []


def test_when_the_elemental_falls_nobody_concentrates():
    turn = ready(GEM)
    use(turn, GEM)
    turn.hurt_companion(turn.state.companions[0], [(500, "")])
    assert concentration_of(turn.state, "c1") is None
    use_again = ready(GEM)
    use(use_again, GEM)
    companions.dismiss(use_again.state, use_again.state.companions[0].id)
    assert concentration_of(use_again.state, "c1") is None


def test_rage_leaves_no_room_for_it():
    turn = ready(GEM, class_name="barbarian")
    turn.actor.effects = {"raging": "yes"}
    with pytest.raises(RuleError, match="raging"):
        use(turn, GEM)
    assert turn.actor.find_item(GEM)


# --- horns ------------------------------------------------------------------------

def test_a_silver_horn_obeys_anyone():
    turn = ready(SILVER, class_name="wizard")
    line = use(turn, SILVER, 2, 3)
    assert called(turn) == ["berserker"] * 7 and "7 Berserkers join" in line


@pytest.mark.parametrize(("horn", "class_name", "loyal"), [
    ("Brass Horn of Valhalla", "fighter", True), ("Brass Horn of Valhalla", "wizard", False),
    ("Bronze Horn of Valhalla", "cleric", True), ("Bronze Horn of Valhalla", "rogue", False),
    ("Iron Horn of Valhalla", "paladin", True), ("Iron Horn of Valhalla", "cleric", False),
])
def test_the_unworthy_are_attacked(horn, class_name, loyal):
    turn = ready(horn, class_name=class_name, enemies=())
    line = use(turn, horn, fallback=1)
    foes = turn.living_enemies()
    assert bool(turn.state.companions) == loyal and bool(foes) != loyal
    assert ("is not worthy" in line) != loyal
    assert len(foes) <= MAX_LIVING_ENEMIES


def test_no_more_than_the_party_can_manage():
    turn = ready("Iron Horn of Valhalla", SILVER)
    use(turn, "Iron Horn of Valhalla", fallback=4)
    assert len(turn.state.companions) == MAX_COMPANIONS
    with pytest.raises(RuleError, match="any more companions"):
        use(turn, SILVER)
    assert turn.actor.find_item(SILVER).charges_left == 1


# --- the staff --------------------------------------------------------------------

def test_the_staff_is_lost_with_the_snake():
    turn = ready(PYTHON, class_name="cleric")
    use(turn, PYTHON)
    assert called(turn) == ["giant-constrictor-snake"]
    with pytest.raises(RuleError, match="is a snake"):
        use(turn, PYTHON)
    told = turn.hurt_companion(turn.state.companions[0], [(500, "")])
    assert "shatters" in told and turn.actor.items == []


def test_the_staff_comes_back_whole():
    turn = ready(PYTHON, class_name="cleric")
    use(turn, PYTHON)
    turn.state.companions[0].hp = 3
    companions.dismiss(turn.state, turn.state.companions[0].id)
    use(turn, PYTHON)
    assert turn.state.companions[0].hp == ALL_MONSTERS["giant-constrictor-snake"].hp


def test_the_staff_must_be_attuned():
    turn = ready(PYTHON, class_name="cleric", worn=False)
    with pytest.raises(RuleError, match="Attune"):
        use(turn, PYTHON)


def test_companions_from_older_games():
    old = {"id": "x", "owner_id": "c1", "monster": "wolf", "name": "Fang", "kind": "ally",
           "hp": 11, "max_hp": 11}
    assert Companion.model_validate(old).item == ""
    assert GameState(companions=[old]).companions[0].name == "Fang"
