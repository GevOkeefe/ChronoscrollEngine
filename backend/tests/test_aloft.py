"""Flying: who cannot reach a flyer, how flyers come down, and what carries them. Also
arrows of slaying, and the genies of ring and bottle."""

import pytest

from app.game import combat, magic
from app.game.aloft import aloft, held_up
from app.game.prompt_state import state_json
from app.game.engine import Intent
from app.game.state import Enemy
from app.rules import gear, items, srd
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from app.rules.items import MAGIC_ITEMS
from tests.conftest import ScriptedRng
from tests.test_gear import carry
from tests.test_magic import again, caster, log
from tests.test_sustained import foe
from tests.test_wearing import ready

BOOTS, BROOM = "Winged Boots", "Broom of Flying"
ARROW = "Arrow of Slaying (Giant)"


def flying(*enemies, class_name="wizard", key="fly", **kwargs):
    turn = caster(class_name, key, enemies=enemies or ("wolf",), **kwargs)
    turn.cast(key, 0, "c1")
    return again(turn)


def up(turn, who="c1"):
    return aloft(turn.state, turn.state.characters[who])


def mode_against(turn, n=0, **kwargs):
    """What the enemy's next attack roll looks like in the log."""
    turn.log.clear()
    turn._enemies_acted.clear()
    turn.rng = ScriptedRng(fallback=10, **kwargs)
    turn.enemy_attack(foe(turn, n).id, "c1")
    return log(turn)


# --- who reaches whom -----------------------------------------------------------------

def test_what_neither_flies_nor_shoots_strikes_at_a_disadvantage():
    turn = flying("wolf")
    assert up(turn) and "disadvantage" in mode_against(turn)
    turn.state.spells = []
    assert not up(turn) and "disadvantage" not in mode_against(turn)


def test_what_flies_or_shoots_is_not_hindered():
    assert MONSTERS["giant-wasp"].flies and not MONSTERS["wolf"].flies
    assert "disadvantage" not in mode_against(flying("giant-wasp"))
    ogre = flying("ogre")
    assert "Javelin" in mode_against(ogre)
    assert "disadvantage" not in log(ogre)
    foe(ogre).engaged = True  # one that fought hand to hand before throws all the same
    assert "Javelin" in mode_against(ogre) and "disadvantage" not in log(ogre)


def test_a_strike_hand_to_hand_brings_the_flyer_down_for_a_round():
    turn = ready(BOOTS, enemies=("brown-bear",))
    assert up(turn)
    turn.attack(foe(turn).id, None)
    assert "swoops down" in log(turn) and not up(turn)
    assert "disadvantage" not in mode_against(turn)
    for key in combat.UNTIL_NEXT_TURN:
        turn.actor.effects = {k: v for k, v in turn.actor.effects.items() if k != key}
    assert up(turn)


def test_shooting_and_casting_keep_the_flyer_up():
    turn = ready(BOOTS, "Longbow", enemies=("brown-bear",))
    turn.attack(foe(turn).id, "Longbow")
    assert up(turn) and "swoops" not in log(turn)
    turn = flying("brown-bear")
    turn.actor.spells = [*turn.actor.spells, "fire_bolt", "shocking_grasp"]
    turn.cast("fire_bolt", 0, foe(turn).id)
    assert up(turn)


@pytest.mark.parametrize("held", ["grappled", "restrained", "prone", "stunned"])
def test_who_is_held_or_thrown_down_does_not_fly(held):
    turn = ready(BOOTS, enemies=("wolf",))
    turn.actor.conditions = [held]
    assert held_up(turn.state, turn.actor) and not up(turn)


# --- falling --------------------------------------------------------------------------

def test_a_lost_spell_means_a_fall_and_levitate_sets_down_gently():
    for key, falls in (("fly", True), ("levitate", False)):
        turn = caster("wizard", key, enemies=("wolf",))
        turn.cast(key, 0, "c1", choice="" if falls else "ally")
        again(turn)
        turn.actor.hp = turn.actor.max_hp = 60
        turn.rng = ScriptedRng(1, 3, 4, fallback=1)  # the save fails
        turn.test_concentration(turn.actor, 10)
        assert not turn.state.spells
        assert ("Ada falls" in log(turn)) == falls
        assert turn.actor.hp == (53 if falls else 60)


def test_nobody_falls_outside_a_fight_or_by_their_own_choice():
    turn = flying("wolf")
    turn.stop_concentrating()
    assert "falls" not in log(turn) and not up(turn)
    turn = flying("wolf")
    foe(turn).hp = 0
    turn.rng = ScriptedRng(fallback=1)
    turn.test_concentration(turn.actor, 10)
    assert "falls:" not in log(turn)


@pytest.mark.parametrize("how", ["own spell", "friend's spell", "boots"])
def test_whoever_is_knocked_out_up_there_falls(how):
    if how == "boots":
        turn = ready(BOOTS, enemies=("wolf",))
    else:
        turn = flying("wolf", allies=1)
        if how == "friend's spell":
            turn.state.spells[0].caster_id = "c2"
    actor = turn.actor
    _, damage = turn.harm(actor, [(actor.hp, "slashing")])
    assert actor.hp == 0
    turn.aftermath(actor, damage)
    assert log(turn).count("Ada falls") == 1 and actor.death_failures >= 1


def test_a_ring_of_feather_falling_softens_it():
    turn = flying("wolf")
    turn.actor.items = []
    carry(turn.actor, "Ring of Feather Falling")
    turn.actor.put_on(turn.actor.items[-1].id)
    before = turn.actor.hp
    turn.rng = ScriptedRng(fallback=1)
    turn.test_concentration(turn.actor, 10)
    assert turn.actor.hp == before and not turn.state.spells


# --- what carries them ----------------------------------------------------------------

def test_the_spell_may_go_to_a_friend():
    turn = caster("wizard", "fly", enemies=("wolf",), allies=1)
    turn.cast("fly", 0, "c2")
    assert up(turn, "c2") and not up(turn)


@pytest.mark.parametrize("name", [BROOM, "Carpet of Flying (4 ft. × 6 ft.)", "Wings of Flying"])
def test_wings_broom_and_carpet_carry_until_the_next_rest(name):
    turn = ready(name, enemies=("wolf",))
    assert not up(turn) and "fly until your next rest" in gear.works(name)
    turn.use_item(name, None)
    assert up(turn) and turn.action_used and "takes to the air" in log(turn)
    with pytest.raises(RuleError, match="can fly already|no charges left"):
        again(turn).use_item(name, None)
    used = turn.actor.find_item(name)
    assert used.charges_left == (0 if name.startswith("Wings") else 1)


def test_wings_have_to_be_worn():
    turn = ready("Wings of Flying", enemies=("wolf",), worn=False)
    with pytest.raises(RuleError, match="Put on"):
        turn.use_item("Wings of Flying", None)


def test_the_potion_and_the_ebony_fly_carry_too():
    turn = ready("Potion of Flying", enemies=("wolf",))
    turn.use_item("Potion of Flying", None)
    assert up(turn)
    name = "Ebony Fly Figurine of Wondrous Power"
    turn = ready(name, enemies=("wolf",))
    turn.use_item(name, None)
    fly = turn.state.companions[0]
    assert (fly.hp, fly.armor_class, fly.can_attack) == (19, 11, False) and up(turn)
    assert "giant-fly" not in MONSTERS  # the Dungeon Master cannot send it into a fight
    turn.lose_companion(fly)
    assert not up(turn)


def test_the_model_is_told_who_flies():
    turn = flying("wolf")
    assert '"flying":true' in state_json(turn)
    turn.state.spells = []
    assert '"flying"' not in state_json(turn)


# --- levitating an enemy --------------------------------------------------------------

def lifted(monster, *rolls, fallback=1):
    turn = caster("wizard", "levitate", enemies=(monster,))
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    turn.cast("levitate", 0, foe(turn).id, choice="enemy")
    return again(turn)


def test_a_lifted_creature_reaches_nobody():
    turn = lifted("wolf")
    assert "hangs in the air and reaches nobody" in mode_against(turn)
    assert turn.state.spells
    turn = lifted("wolf", fallback=20)
    assert not turn.state.spells
    turn = lifted("goblin")
    assert "Shortbow" in mode_against(turn)


def test_heavy_and_flying_creatures_cannot_be_lifted():
    for monster, why in (("ogre", "too heavy"), ("imp", "flies")):
        with pytest.raises(RuleError, match=why):
            lifted(monster)


# --- arrows of slaying ----------------------------------------------------------------

def archer(*names, enemies=("ogre",)):
    turn = ready("Longbow", *names, enemies=enemies, worn=False)
    foe(turn).hp = foe(turn).max_hp = 200
    return turn


def shoot(turn, *rolls, arrow=ARROW, weapon="Longbow", fallback=3):
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    return turn.attack(foe(turn).id, weapon, arrow=arrow)


def test_an_arrow_of_slaying_says_what_it_is_for():
    text = srd.text(MAGIC_ITEMS["arrow of slaying"])
    assert gear.SLAYING.dice in text and f"DC {gear.SLAYING.dc}" in text
    found = gear.concrete(items.magic_item("Arrow of Slaying"), lambda n: 5, lambda d: 1)
    assert found.name == "Arrow of Slaying (Dragon)" and gear.slays(found.name) == "dragon"
    assert "Against dragons" in gear.works(found.name)
    assert {m.kind for m in MONSTERS.values()} - {"swarm of Tiny beasts"} <= set(gear.SLAYS)


def test_it_hurts_its_kind_and_is_used_up():
    turn = archer(ARROW)
    shoot(turn, 15)
    assert "Arrow of Slaying:" in log(turn) and "con save" in log(turn)
    assert not any(i.name == ARROW for i in turn.actor.items)


def test_a_miss_keeps_the_arrow():
    turn = archer(ARROW)
    shoot(turn, fallback=1)
    assert turn.actor.find_item(ARROW)


def test_a_wrong_target_or_weapon_is_refused_before_anything_is_spent():
    turn = archer(ARROW, "Longsword", "Arrow of Slaying", enemies=("wolf",))
    with pytest.raises(RuleError, match="not meant for"):
        shoot(turn)
    with pytest.raises(RuleError, match="needs a longbow"):
        shoot(turn, weapon="Longsword")
    with pytest.raises(RuleError, match="known kind"):
        shoot(turn, arrow="Longsword")
    assert not turn.action_used and turn.actor.find_item(ARROW)


def test_the_intent_carries_the_arrow():
    turn = archer(ARROW)
    turn.rng = ScriptedRng(15, fallback=3)
    turn.resolve_intent(Intent(
        type="attack", target_id=foe(turn).id, item="Longbow", arrow=ARROW))
    assert "Arrow of Slaying:" in log(turn)


# --- genies ---------------------------------------------------------------------------

def test_the_ring_calls_a_djinni_while_its_wearer_concentrates():
    name = "Ring of Djinni Summoning"
    turn = ready(name)
    turn.use_item(name, None)
    assert [c.monster for c in turn.state.companions] == ["djinni"]
    assert magic.concentration_of(turn.state, "c1")
    turn.stop_concentrating()
    assert not turn.state.companions


def open_bottle(rolled, **kwargs):
    turn = ready("Efreeti Bottle", **kwargs)
    turn.rng = ScriptedRng(rolled, fallback=10)
    turn.use_item("Efreeti Bottle", None)
    return turn


def test_the_bottle_serves_three_times():
    turn = open_bottle(50)
    bottle = turn.actor.find_item("Efreeti Bottle")
    assert turn.state.companions[0].monster == "efreeti" and bottle.charges_left == 2
    for _ in range(2):
        turn.state.companions = []
        again(turn).use_item("Efreeti Bottle", None)
        assert turn.state.companions and "d100" not in log(turn)
    assert not turn.actor.items


def test_the_bottle_may_grant_wishes():
    turn = open_bottle(91)
    assert not turn.state.companions and not turn.actor.items and "three wishes" in log(turn)


def test_an_angry_efreeti_fights_five_rounds_and_is_gone():
    turn = open_bottle(10, enemies=())
    angry = turn.state.encounter.enemies[-1]
    assert angry.monster == "efreeti" and not turn.actor.items
    acted = 0
    while turn.state.encounter.enemies and acted < 9:
        turn.start_enemy_turn(angry)
        acted += bool(turn.state.encounter.enemies)
    assert acted == 5 and "vanishes" in log(turn)
    assert turn.actor.xp == ready("Shield", enemies=()).actor.xp


def test_the_fight_ends_when_it_leaves():
    turn = open_bottle(10, enemies=())
    turn.actor.hp = turn.actor.max_hp = 2000
    before = turn.actor.xp
    for _ in range(9):
        if not turn.living_enemies():
            break
        again(turn, fallback=2)
        turn.action_used = True
        combat.end_turn(turn)
    assert not turn.living_enemies() and turn.actor.xp == before
    assert not turn.state.loot.remains and not turn.state.encounter.order


def test_the_cape_slips_out_of_a_grip():
    name = "Cape of the Mountebank"
    turn = ready(name, enemies=("giant-spider",))
    enemy = foe(turn)
    turn.rng = ScriptedRng(19)
    enemy.engaged = False
    turn.throw_web(enemy, turn.actor, "none")
    assert "restrained" in turn.actor.conditions
    again(turn).use_item(name, None)
    assert turn.action_used and not turn.actor.conditions
    with pytest.raises(RuleError, match="no charges"):
        again(turn).use_item(name, None)


def test_old_saves_know_nothing_of_it():
    old = Enemy.model_validate({"id": "a", "monster": "wolf", "name": "A", "armor_class": 1,
                                "hp": 1, "max_hp": 1})
    assert old.fades == 0
