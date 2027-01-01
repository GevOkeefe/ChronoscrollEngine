"""What hits leave behind, what conditions do, and the traits that sway a fight."""

import pytest

from app.game import combat
from app.game.engine import Encounter, Intent, RestProposal
from app.game.rest import resolve_night
from app.game.state import Affliction
from app.rules.character import RuleError
from tests.conftest import ScriptedRng
from tests.test_magic import active, again, caster, log
from tests.test_wards import shielded, struck, wizard

HIT = 19


def fight(enemy, *others, level=5, class_name="fighter", allies=0):
    turn = caster(class_name, "light", enemies=(enemy, *others), allies=allies, level=level)
    turn.actor.max_hp = turn.actor.hp = 60
    return turn


def bite(turn, *rolls):
    """A spider whose web is used up bites: the first die brings no new one."""
    first(turn).spent = ["Web"]
    return struck(turn, 1, HIT, *rolls, enemy=first(turn).id)


def first(turn):
    return turn.living_enemies()[0]


def hit(turn, *rolls, fallback=1):
    """The first creature attacks and hits; the rest are the dice after the attack roll."""
    return struck(turn, HIT, *rolls, enemy=first(turn).id, fallback=fallback)


def why(turn):
    return turn.state.encounter.afflictions


def end_turn(turn, *rolls):
    turn.log.clear()
    turn.rng = ScriptedRng(*rolls, fallback=1)
    turn.end_character_turn(turn.actor)


# --- the effects of a hit ---------------------------------------------------------

def test_a_wolf_knocks_down_and_the_next_turn_begins_standing():
    turn = hit(fight("wolf"), 2, 2, 3)
    assert turn.actor.conditions == ["prone"] and why(turn) == []
    assert "str save vs DC 11" in log(turn) and "is prone" in log(turn)
    turn.stand_up(turn.actor)
    assert turn.actor.conditions == [] and "gets up" in log(turn)


def test_a_good_save_keeps_the_footing():
    turn = hit(fight("wolf"), 2, 2, 20)
    assert turn.actor.conditions == [] and "success" in log(turn)


def test_a_miss_has_no_further_effect():
    turn = fight("wolf")
    struck(turn, 2, enemy=first(turn).id)
    assert turn.actor.conditions == [] and "save" not in log(turn)


def test_a_ghoul_paralyzes_until_a_save_at_the_end_of_a_turn():
    turn = hit(fight("ghoul"), 2, 2, 3)
    assert turn.actor.conditions == ["paralyzed"]
    end_turn(turn, 4)
    assert turn.actor.conditions == ["paralyzed"] and "failure" in log(turn)
    end_turn(turn, 18)
    assert turn.actor.conditions == [] and why(turn) == [] and "no longer paralyzed" in log(turn)
    end_turn(turn, 1)
    assert turn.log == []


def test_an_elf_is_safe_from_a_ghoul_but_not_from_a_ghast():
    for monster, expected in (("ghoul", []), ("ghast", ["paralyzed"])):
        turn = fight(monster)
        turn.actor.race = "elf"
        assert hit(turn, 2, 2, 3).actor.conditions == expected


@pytest.mark.parametrize("save, lost", [(3, 4 + 10), (20, 4 + 5)])
def test_spider_poison_is_halved_by_a_save(save, lost):
    turn = bite(fight("giant-spider"), 1, save, 5, 5)  # 1d8+3, the save, 2d8
    assert turn.actor.hp == 60 - lost


def test_a_centipedes_poison_is_avoided_by_a_save():
    turn = hit(fight("giant-centipede"), 1, 20)
    assert turn.actor.hp == 57


def test_poison_that_fells_leaves_its_victim_stable():
    turn = fight("giant-spider")
    turn.actor.hp = 6
    bite(turn, 1, 3, 5, 5)
    assert turn.actor.hp == 0 and turn.actor.status == "stable"


def test_a_bite_that_fells_needs_no_poison():
    turn = fight("giant-spider")
    turn.actor.hp = 2
    hit(turn, 1)
    assert turn.actor.status == "dying" and turn.actor.death_failures == 0
    assert "con save" not in log(turn)


def test_dwarves_and_stout_halflings_resist_poison():
    turn = fight("giant-spider")
    turn.actor.race = "dwarf"
    bite(turn, 1, 3, 20, 5, 5)  # the better of 3 and 20: a save, so half, and half again
    assert turn.actor.hp == 60 - 4 - 2


def test_poison_wears_off_with_the_fight_or_a_rest():
    turn = hit(fight("homunculus"), 3)
    assert turn.actor.conditions == ["poisoned"]
    turn.end_encounter("Over")
    assert turn.actor.conditions == []

    turn = hit(fight("couatl"), 1, 3)
    turn.end_encounter("Over")
    assert turn.actor.conditions == ["poisoned"]
    for kind, left in (("short", ["poisoned"]), ("long", [])):
        turn.rng = ScriptedRng(fallback=5)
        assert resolve_night(turn, RestProposal(kind=kind, proposed_by="c1"))
        assert turn.actor.conditions == left


def test_a_companion_takes_the_poison_without_conditions():
    from app.game import companions
    turn = fight("giant-spider")
    companions.add_ally(turn, "c1", "brown-bear")
    bear = turn.state.companions[0]
    struck(turn, HIT, 1, 3, 5, 5, enemy=first(turn).id, target=bear.id)
    assert bear.hp == bear.max_hp - 14


# --- grips ------------------------------------------------------------------------

def held(*others, **kwargs):
    turn = hit(fight("crocodile", *others, **kwargs), 1)
    assert set(turn.actor.conditions) == {"grappled", "restrained"}
    return turn


def test_a_crocodile_holds_on_until_someone_breaks_free():
    turn = held()
    turn.log.clear()
    turn.rng = ScriptedRng(2)
    turn.resolve_intent(Intent(type="escape"))
    assert turn.action_used and "grappled" in turn.actor.conditions and "DC 12" in log(turn)
    turn = again(turn)
    turn.rng = ScriptedRng(20)
    turn.resolve_intent(Intent(type="escape"))
    assert turn.actor.conditions == [] and why(turn) == [] and "is free" in log(turn)
    with pytest.raises(RuleError, match="Nothing is holding"):
        again(turn).resolve_intent(Intent(type="escape"))


def test_the_better_skill_is_used_and_poison_hinders_it():
    turn = held()
    turn.actor.skills = ["acrobatics"]
    turn.actor.abilities.update(dex=18, str=8)
    turn.actor.conditions = [*turn.actor.conditions, "poisoned"]
    turn.rng = ScriptedRng(20, 2)
    turn.break_free()
    assert "acrobatics check" in log(turn) and "restrained" in turn.actor.conditions


def test_a_second_bite_is_not_a_second_grip():
    turn = hit(held(), 1)
    assert len(why(turn)) == 1


def test_two_grips_are_broken_one_at_a_time():
    turn = held("giant-crab")
    struck(turn, HIT, 1, enemy=turn.living_enemies()[1].id)
    assert len(why(turn)) == 2
    turn.rng = ScriptedRng(20)
    turn.break_free()  # the tighter one first
    assert turn.actor.conditions == ["grappled"] and "something else still holds on" in log(turn)


def test_a_fallen_or_sleeping_grappler_lets_go():
    turn = held("goblin")
    turn._hurt_enemy(first(turn), 500)
    assert turn.actor.conditions == [] and "lets go of" in log(turn)

    turn = held("goblin")
    first(turn).turned = True
    turn.loosen()
    assert turn.actor.conditions == []


def test_a_grappler_keeps_to_its_prey_and_drops_the_fallen():
    turn = held(allies=1)
    turn.rng = ScriptedRng(fallback=2)
    turn.log.clear()
    turn.enemy_turn(first(turn).id, "c2")
    assert f"attacks {turn.actor.name}" in log(turn)
    turn.actor.take_damage(60)
    turn.enemy_turn(first(turn).id, "c2")
    assert why(turn) == [] and "grappled" not in turn.actor.conditions


def test_nobody_gets_up_while_held():
    turn = held()
    turn.actor.set_condition("prone", True)
    turn.stand_up(turn.actor)
    assert "prone" in turn.actor.conditions


def test_a_grip_from_the_story_can_be_broken_too():
    turn = fight("goblin")
    turn.actor.set_condition("restrained", True)
    turn.rng = ScriptedRng(19)
    turn.break_free()
    assert turn.actor.conditions == []


# --- what conditions do -------------------------------------------------------------

@pytest.mark.parametrize("condition, monster, mode", [
    ("restrained", "goblin", "adv"), ("stunned", "goblin", "adv"), ("blinded", "goblin", "adv"),
    ("prone", "goblin", "adv"), ("poisoned", "goblin", None), ("grappled", "goblin", None),
])
def test_attackers_profit_from_conditions(condition, monster, mode):
    turn = fight(monster)
    turn.actor.set_condition(condition, True)
    struck(turn, 2, 3, enemy=first(turn).id)
    assert ("2, 3" in log(turn)) == (mode == "adv"), log(turn)


def test_arrows_miss_those_who_lie_low():
    turn = fight("goblin")
    turn.actor.set_condition("prone", True)
    assert turn.exposure(turn.actor, melee=False) == ["disadvantage"]
    assert turn.exposure(turn.actor, melee=True) == ["advantage"]


def test_a_hit_on_someone_paralyzed_is_critical():
    turn = fight("goblin")
    turn.actor.set_condition("paralyzed", True)
    struck(turn, 15, 14, 3, 4, enemy=first(turn).id)
    assert turn.actor.hp == 60 - 3 - 4 - 2


def test_the_helpless_cannot_dodge():
    turn = fight("goblin")
    turn.actor.set_condition("paralyzed", True)
    assert turn.check(turn.actor, "dex", save=True).total == 0
    turn.rng = ScriptedRng(15)
    assert turn.check(turn.actor, "con", save=True).total >= 15
    turn.actor.conditions = ["restrained"]
    turn.rng = ScriptedRng(15, 4)
    assert turn.check(turn.actor, "dex", save=True).natural == 4


def test_the_paralyzed_can_only_hold_back():
    turn = fight("goblin")
    turn.actor.set_condition("paralyzed", True)
    for kind in ("free", "attack", "escape", "check"):
        with pytest.raises(RuleError, match="paralyzed and can only hold back"):
            turn.resolve_intent(Intent(type=kind, target_id="goblin-1", skill="str"))
    turn.resolve_intent(Intent(type="pass"))
    assert turn.action_used


def test_a_whole_party_paralyzed_still_has_its_turns_and_saves():
    turn = fight("goblin", allies=1)
    turn.rng = ScriptedRng(fallback=10)
    combat.sync(turn)
    for character in turn.state.characters.values():
        character.max_hp = character.hp = 200
        turn._keep(Affliction(
            target_id=character.id, conditions=["paralyzed"], ability="con", dc=25))
        character.set_condition("paralyzed", True)
    seen = set()
    for _ in range(4):
        seen.add(combat.active_id(turn))
        combat.end_turn(turn)
    assert seen == set(turn.state.characters)
    assert log(turn).count("con save vs DC 25") == 4


def test_the_ai_cannot_take_someones_turns_away_for_ever():
    turn = fight("goblin")
    turn.set_condition("c1", "stunned", True)
    assert why(turn)[0].ability == "con"
    end_turn(turn, 20)
    assert turn.actor.conditions == []

    turn.human_dm = True  # a person ends it when they like
    turn.set_condition("c1", "stunned", True)
    assert why(turn) == []


def test_clearing_a_condition_clears_its_cause():
    turn = held()
    turn.set_condition("c1", "grappled", False)
    assert turn.actor.conditions == [] and why(turn) == []

    turn = hit(fight("ghoul", class_name="cleric"), 2, 2, 3)
    turn.actor.spells = ["lesser_restoration"]
    turn.clear_condition(turn.actor, "paralyzed")
    assert turn.actor.conditions == [] and why(turn) == []


def test_a_condition_from_the_story_outlasts_the_monsters_poison():
    turn = fight("homunculus")
    turn.actor.set_condition("poisoned", True)
    hit(turn, 3)
    turn.end_encounter("Over")
    assert turn.actor.conditions == ["poisoned"]


def test_paralysis_ends_concentration():
    turn = wizard("blur", enemies=("ghoul",))
    turn.actor.max_hp = turn.actor.hp = 60
    turn.cast("blur", 2, None)
    struck(turn, HIT, HIT, 2, 2, 20, 3, enemy="ghoul-1")  # Blur, damage, concentration, the save
    assert turn.actor.conditions == ["paralyzed"] and active(turn) == []


def test_shield_and_images_stop_what_comes_with_the_hit():
    turn = shielded(enemies=("wolf",))
    struck(turn, turn.armor_class(turn.actor) - 4, enemy="wolf-1")
    assert "casts Shield" in log(turn) and turn.actor.conditions == []

    turn = wizard("mirror_image", enemies=("wolf",))
    turn.cast("mirror_image", 2, None)
    struck(turn, 20, 19, enemy="wolf-1")
    assert "image bursts" in log(turn) and turn.actor.conditions == []


# --- traits -------------------------------------------------------------------------

def test_wolves_hunt_in_packs():
    turn = fight("wolf", "wolf")
    assert "2, 3" in log(struck(turn, 2, 3, enemy="wolf-1"))
    turn.living_enemies()[1].turned = True  # it cannot help now
    assert "2, 3" not in log(struck(turn, 2, 3, enemy="wolf-1"))
    assert "2, 3" not in log(struck(fight("wolf"), 2, 3, enemy="wolf-1"))


def test_hobgoblins_hit_harder_together():
    alone = hit(fight("hobgoblin"), 1).actor.hp
    together = hit(fight("hobgoblin", "goblin"), 1, 4, 5).actor.hp
    assert alone - together == 9


def test_a_zombie_may_refuse_to_fall():
    turn = fight("zombie")
    zombie = first(turn)
    turn.rng = ScriptedRng(20, 1)
    said = turn._hurt_enemy(zombie, 22, "slashing")  # 20 + 3 is not the 27 it needs
    assert zombie.hp == 0 and "defeated" in said

    turn = fight("zombie")
    zombie = first(turn)
    zombie.hp = 3
    turn.rng = ScriptedRng(15)
    before = turn.actor.xp
    said = turn._hurt_enemy(zombie, 5, "slashing")
    assert zombie.hp == 1 and "undead fortitude" in said and turn.actor.xp == before


@pytest.mark.parametrize("kind, critical", [("radiant", False), ("slashing", True)])
def test_holy_light_and_critical_hits_end_a_zombie(kind, critical):
    turn = fight("zombie")
    first(turn).hp = 3
    zombie = first(turn)
    turn.rng = ScriptedRng(20)
    turn._hurt_enemy(zombie, 5, kind, critical=critical)
    assert zombie.hp == 0


def test_a_boar_is_relentless_once():
    turn = fight("boar")
    boar = first(turn)
    boar.hp = 4
    turn._hurt_enemy(boar, 7, "slashing")
    assert boar.hp == 1
    turn._hurt_enemy(boar, 7, "slashing")
    assert boar.hp == 0

    turn = fight("boar")
    turn._hurt_enemy(first(turn), 11, "slashing")
    assert turn.living_enemies() == []


def test_a_troll_heals_unless_it_was_burned():
    turn = fight("troll")
    troll = first(turn)
    troll.hp = 40
    turn.start_enemy_turn(troll)
    assert troll.hp == 50
    turn._hurt_enemy(troll, 5, "fire", magical=True)
    turn.start_enemy_turn(troll)
    assert troll.hp == 45
    turn.start_enemy_turn(troll)
    assert troll.hp == 55
    troll.hp = troll.max_hp - 3
    turn.start_enemy_turn(troll)
    assert troll.hp == troll.max_hp


def test_regeneration_comes_with_the_turn_order():
    turn = fight("troll")
    turn.rng = ScriptedRng(fallback=10)
    combat.sync(turn)
    first(turn).hp = 40
    turn.log.clear()
    combat.end_turn(turn)
    assert log(turn).count("regenerates 10 HP") == 1


def test_magic_resistance_is_against_spells_only():
    turn = fight("dryad")
    turn.rng = ScriptedRng(3, 18)
    assert turn.enemy_save(first(turn), "wis", 15)[0]
    turn.rng = ScriptedRng(3, 18)
    assert not turn.enemy_save(first(turn), "wis", 15, magical=False)[0]


# --- saved games ----------------------------------------------------------------------

def test_a_game_saved_before_this_still_loads():
    old = {"enemies": [{
        "id": "wolf-1", "monster": "wolf", "name": "Wolf", "armor_class": 13, "hp": 11,
        "max_hp": 11}], "spawned": 1}
    loaded = Encounter.model_validate(old)
    assert loaded.afflictions == [] and not loaded.enemies[0].relentless_spent
    assert Encounter.model_validate(loaded.model_dump()) == loaded
