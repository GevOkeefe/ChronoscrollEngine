"""Harm that lasts: how it begins, what it takes, and every way it ends."""

import json

import pytest

from app.game import abilities, combat, prose
from app.game.ailments import told, weigh
from app.game.prompt_state import state_json
from app.game.engine import GameState, Intent, RestProposal, TurnContext
from app.game.repository import tidy
from app.game.rest import resolve_night
from app.game.state import Affliction
from app.rules.character import RuleError
from app.rules.progression import level_up, level_up_choices
from tests.conftest import ScriptedRng
from tests.test_enemy_magic import acts, fight, foe, why
from tests.test_game import client, fake  # noqa: F401 (fixtures)
from tests.test_gear import carry
from tests.test_human_dm import _tool, table  # noqa: F401 (fixture)
from tests.test_magic import again, caster, log

HIT = 19


def suffer(turn, harm, target="c1", **over):
    """As if a creature had already done it."""
    usual = {
        "drain": {"name": "drained life", "lasts": "day"},
        "weaken": {"name": "drained strength", "lasts": "hour"},
        "stone": {"name": "turning to stone", "lasts": "day", "conditions": ["petrified"]},
        "wound": {"name": "infernal wound", "dice": "1d10", "dc": 12},
        "disease": {"name": "disease", "lasts": "cured", "dice": "1d10", "dc": 12},
        "curse": {"name": "mummy rot", "lasts": "cured", "dice": "3d6", "dc": 12,
                  "unhealing": "all"},
    }[harm]
    made = Affliction(target_id=target, harm=harm, source="Foe", **{**usual, **over})
    for condition in made.conditions:
        turn.state.characters[target].set_condition(condition, True)
    turn._keep(made)
    return made


def night(turn, kind="long", *rolls, fallback=10):
    """A quiet rest. The dice before `rolls` are the watches'."""
    turn.state.encounter.enemies, turn.state.encounter.order = [], []
    turn.rng = ScriptedRng(*[20] * (3 if kind == "long" else 1), *rolls, fallback=fallback)
    turn.log.clear()
    assert resolve_night(turn, RestProposal(kind=kind, proposed_by="c1"))


def round_ends(turn, *rolls, fallback=1):
    turn.log.clear()
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    turn.end_character_turn(turn.actor)


# --- drained life and strength ------------------------------------------------------

def test_a_specter_lowers_the_maximum_until_a_long_rest():
    turn = acts(fight("specter"), HIT, 4, 3, 2, 1)
    actor = turn.actor
    assert (actor.hp, actor.max_hp, actor.drained) == (51, 51, 9)
    acts(turn, HIT, 4, 3, 2, 1)
    assert (actor.max_hp, actor.drained, len(why(turn))) == (42, 18, 1)
    night(turn, "short")
    assert actor.max_hp == 42
    night(turn)
    assert (actor.max_hp, actor.hp, actor.effects) == (60, 60, {})


def test_a_saving_throw_keeps_the_maximum():
    turn = acts(fight("specter"), HIT, 4, 3, 2, 20)
    assert turn.actor.max_hp == 60 and turn.actor.hp == 51


def test_nothing_left_to_drain_is_death():
    turn = fight("specter")
    suffer(turn, "drain", drained=55)
    assert turn.actor.max_hp == 5
    turn.actor.temp_hp = 20  # the hit alone would not bring them down
    acts(turn, HIT, 4, 3, 2, 1)
    assert turn.actor.status == "dead" and "strength to live" in log(turn)
    assert turn.actor.max_hp >= 1


def test_a_shadow_saps_strength_without_a_save_until_any_rest():
    turn = fight("shadow")
    natural = turn.actor.score("str")
    acts(turn, HIT, 1, 1, 3)
    assert turn.actor.score("str") == natural - 3
    assert "Strength falls by 3" in log(turn)
    night(turn, "short")
    assert turn.actor.score("str") == natural


def test_no_strength_left_is_death_and_a_belt_does_not_hide_it():
    turn = fight("shadow")
    turn.actor.abilities = {**turn.actor.abilities, "str": 8}
    carry(turn.actor, "Gauntlets of Ogre Power")
    turn.actor.put_on("Gauntlets of Ogre Power")
    suffer(turn, "weaken", weakened=6)
    assert turn.actor.score("str") == 19
    acts(turn, HIT, 1, 1, 2)
    assert turn.actor.status == "dead"


def test_drained_life_with_aid_an_amulet_and_a_new_level():
    turn = fight("ogre")
    actor = turn.actor
    actor.gain_aid(5)
    harm = suffer(turn, "drain", drained=20)
    assert actor.max_hp == 45
    actor.end_aid()
    assert actor.max_hp == 40
    carry(actor, "Amulet of Health")
    lent = actor.lent_hp
    actor.put_on("Amulet of Health")
    gained = actor.lent_hp - lent
    assert actor.max_hp == 40 + gained
    turn._free(harm)
    assert actor.max_hp == 60 + gained and "drained" not in actor.effects


def test_the_maximum_stays_above_zero_when_aid_ends():
    turn = fight("ogre")
    turn.actor.max_hp = turn.actor.hp = 10
    turn.actor.gain_aid(5)
    harm = suffer(turn, "drain", drained=13)
    turn.actor.end_aid()
    assert turn.actor.max_hp == 1
    turn._free(harm)
    assert turn.actor.max_hp == 10


def test_a_new_level_while_drained():
    turn = caster("fighter", level=2, enemies=())
    actor = turn.actor
    actor.xp, full = 10**6, actor.max_hp
    harm = suffer(turn, "drain", drained=5)
    picks = level_up_choices(actor)
    assert not picks["spells"]
    level_up(actor, [])
    gained = actor.max_hp - (full - 5)
    turn._free(harm)
    assert gained > 0 and actor.max_hp == full + gained


# --- stone ----------------------------------------------------------------------------

def test_a_cockatrice_needs_two_failed_saves():
    turn = acts(fight("cockatrice"), HIT, 1, 1)
    assert turn.actor.conditions == ["restrained"] and "begins to turn to stone" in log(turn)
    with pytest.raises(RuleError, match="no grip to break"):
        again(turn).break_free()
    assert not turn.action_used
    round_ends(turn, 1)
    assert turn.actor.conditions == ["petrified"] and "turns to stone" in log(turn)
    round_ends(turn)
    assert not turn.log  # no more saves


def test_the_second_save_ends_it():
    turn = acts(fight("cockatrice"), HIT, 1, 1)
    round_ends(turn, 20)
    assert turn.actor.conditions == [] and why(turn) == []


def test_a_fight_that_ends_settles_it():
    for roll, left in ((20, []), (1, ["petrified"])):
        turn = acts(fight("cockatrice"), HIT, 1, 1)
        turn.rng = ScriptedRng(roll)
        turn.end_encounter("over")
        assert turn.actor.conditions == left


def test_the_gaze_comes_before_the_bite():
    turn = acts(fight("basilisk"), 1, 1)
    assert "meets the gaze" in turn.log[0] and turn.actor.conditions == ["restrained"]
    acts(turn, 1)
    assert "meets the gaze" not in log(turn)  # it is turning already
    turn = fight("basilisk")
    turn.actor.conditions = ["blinded"]
    assert "gaze" not in log(acts(turn, 1))


def test_a_medusa_petrifies_at_once_when_missed_by_five():
    turn = fight("medusa")
    con = turn.actor.save_modifier("con")
    acts(turn, 9 - con)  # DC 14
    assert turn.actor.conditions == ["petrified"]
    assert "attacks" not in log(turn)  # there is nothing left to bite
    turn = acts(fight("medusa"), 10 - con)
    assert "restrained" in turn.actor.conditions


def test_a_gorgon_breathes_on_everyone_and_does_no_damage():
    turn = acts(fight("gorgon", allies=1), 1, 20)
    first, second = turn.state.characters.values()
    assert first.conditions == ["restrained"] and second.conditions == []
    assert (first.hp, second.hp) == (60, 60) and foe(turn).breath_spent


def test_a_statue_is_hard_to_hurt_and_left_alone():
    turn = fight("ogre", allies=1)
    suffer(turn, "stone")
    assert turn.harm(turn.actor, [(10, "slashing")])[1] == 5
    assert turn.prey() == ["c2"]
    assert turn.check(turn.actor, "dex", save=True).total == 0
    turn.log.clear()
    turn.rng = ScriptedRng(fallback=1)
    combat.end_turn(turn)
    assert "attacks Ada" not in log(turn) or turn.state.characters["c2"].name == "Ada"
    assert turn.state.encounter.active_id == "c2"  # the statue's turn passes
    turn.state.encounter.enemies[0].monster = "giant-spider"
    assert turn.actor.conditions == ["petrified"]


def test_creatures_leave_when_only_stone_stands():
    turn = fight("ogre", allies=1)
    suffer(turn, "stone")
    other = turn.state.characters["c2"]
    other.hp = 0
    combat.sync(turn)
    assert turn.living_enemies()  # someone is still fighting for their life
    other.stabilize()
    combat.sync(turn)
    assert not turn.living_enemies() and "wander off" in log(turn)
    assert turn.state.encounter.order == [] and turn.actor.conditions == ["petrified"]


def test_a_lone_statue_wakes_after_a_long_rest():
    turn = fight("cockatrice")
    suffer(turn, "stone")
    combat.sync(turn)
    night(turn, "short")
    assert turn.actor.conditions == ["petrified"]
    night(turn)
    assert turn.actor.conditions == []


# --- wounds ----------------------------------------------------------------------------

def wounded(**kwargs):
    turn = fight("bearded-devil", **kwargs)
    suffer(turn, "wound")
    return turn


def test_a_devils_glaive_leaves_a_wound_that_grows():
    turn = acts(fight("bearded-devil"), 1, HIT, 5, 1)  # the beard misses
    assert why(turn)[0].dice == "1d10" and "bleeds from an infernal wound" in log(turn)
    acts(turn, 1, HIT, 5)
    assert why(turn)[0].dice == "2d10" and len(why(turn)) == 1 and "grows worse" in log(turn)


def test_a_wound_costs_blood_as_the_turn_begins():
    turn = wounded()
    turn.rng = ScriptedRng(7)
    turn.start_turn(turn.actor)
    assert turn.actor.hp == 53
    turn.actor.hp = 3
    turn.rng = ScriptedRng(7)
    turn.start_turn(turn.actor)
    assert turn.actor.status == "dying" and turn.actor.death_failures == 0
    turn.start_turn(turn.actor)
    assert turn.actor.death_failures == 0  # the fallen lose no more


@pytest.mark.parametrize("roll, closed", [(20, True), (1, False)])
def test_anyone_can_stanch_it(roll, closed):
    turn = wounded(allies=1)
    helper = TurnContext(turn.state, "c2", ScriptedRng(roll))
    helper.resolve_intent(Intent(type="stanch", target_id="c1"))
    assert helper.action_used and (helper.state.encounter.afflictions == []) == closed
    with pytest.raises(RuleError, match="no wound"):
        again(helper).resolve_intent(Intent(type="stanch"))
    assert not helper.action_used


def test_magic_closes_it_and_so_does_the_end_of_the_fight():
    turn = wounded(class_name="cleric", spells=("cure_wounds",))
    again(turn).cast("cure_wounds", 1, "c1")
    assert why(turn) == [] and "stops bleeding" in log(turn)
    suffer(turn, "wound")
    carry(turn.actor, "Potion of Healing")
    again(turn).use_item("Potion of Healing", None)
    assert why(turn) == []
    suffer(turn, "wound")
    again(turn).actor.heal_character(5, "natural")
    assert why(turn)
    turn.end_encounter("over")
    assert why(turn) == []


# --- diseases and curses ----------------------------------------------------------------

def test_a_death_dogs_disease_goes_deeper_each_night_until_it_is_shaken_off():
    turn = acts(fight("death-dog"), HIT, 1, 1, 1)
    assert turn.actor.conditions == ["poisoned"] and why(turn)[0].harm == "disease"
    night(turn, "long", 1, 6)
    assert turn.actor.max_hp == 54 and turn.actor.hp == 54 and turn.actor.conditions
    night(turn, "long", 20)
    assert turn.actor.max_hp == 60 and turn.actor.conditions == [] and why(turn) == []


def test_a_disease_can_kill_overnight():
    turn = fight("ogre")
    turn.actor.max_hp = turn.actor.hp = 5
    suffer(turn, "disease")
    night(turn, "long", 1, 9)
    assert turn.actor.status == "dead"


def test_paladins_catch_no_disease_from_level_three():
    assert not why(acts(fight("death-dog", class_name="paladin", level=3), HIT, 1, 1, 1))
    assert why(acts(fight("death-dog", class_name="paladin", level=2), HIT, 1, 1, 1))


def test_mummy_rot_stops_all_healing():
    turn = acts(fight("mummy"), 20, HIT, 1, 1, 1, 1, 1, 1)  # unmoved by its glare
    actor = turn.actor
    assert why(turn)[0].name == "mummy rot" and actor.unhealing == "all"
    before = actor.hp
    assert before < 60 and actor.heal_character(5) == 0
    night(turn, "short", fallback=5)
    assert actor.hp == before
    night(turn, "long", 1, 1, 1, 1)
    assert (actor.hp, actor.max_hp) == (before, 57)
    actor.hp = 0
    actor.stabilize()
    night(turn, "long", 1, 1, 1, 1)
    assert actor.hp == 1  # they come round all the same
    night(turn, "long", 20)
    assert actor.hp == actor.max_hp == 60


def test_a_diseased_rat_stops_only_natural_healing():
    turn = acts(fight("giant-rat-diseased"), HIT, 1, 1)
    actor = turn.actor
    actor.hp = 10
    assert actor.heal_character(5, "natural") == 0 and actor.heal_character(5) == 5
    dice = actor.hit_dice_remaining
    actor.short_rest(1, ScriptedRng(fallback=5))
    assert actor.hp == 15 and actor.hit_dice_remaining == dice  # not wasted


def test_two_kinds_of_harm_add_up():
    turn = fight("ogre")
    drained, rot = suffer(turn, "drain", drained=10), suffer(turn, "curse", drained=7)
    assert turn.actor.max_hp == 43
    turn._free(drained)
    assert turn.actor.max_hp == 53 and turn.actor.unhealing == "all"
    turn._free(rot)
    assert turn.actor.max_hp == 60 and turn.actor.effects == {}


def test_a_lamia_touches_whoever_is_not_cursed_yet():
    turn = fight("lamia")
    foe(turn).casts_used = foe(turn).slots_used = {}
    turn.cast_as_enemy = lambda *args: None  # she keeps to her claws here
    acts(turn, 1, HIT)
    assert "Intoxicating Touch" in log(turn) and why(turn)[0].hinders
    acts(turn, 1, HIT)
    assert "Dagger" in log(turn) and len(why(turn)) == 1
    for name, save, low in (("athletics", False, True), ("wis", True, True), ("con", True, False)):
        turn.rng = ScriptedRng(17, 4)
        assert (turn.check(turn.actor, name, save=save).natural == 4) == low
    night(turn, "short")
    assert why(turn) == []


def test_lycanthropy_shows_and_changes_no_dice():
    turn = acts(fight("werewolf-wolf"), HIT, 1, 1)
    assert told(turn.state, "c1") == ["werewolf lycanthropy"]
    assert turn.actor.effects == {} and '"suffers":["werewolf lycanthropy"]' in state_json(turn)


# --- cures ---------------------------------------------------------------------------------

def test_spells_that_cure():
    turn = fight("ogre", class_name="cleric", spells=("lesser_restoration", "remove_curse",
                                                      "protection_from_poison"))
    suffer(turn, "disease", conditions=["poisoned"])
    suffer(turn, "curse")
    again(turn).cast("protection_from_poison", 2, "c1")
    assert turn.actor.conditions == ["poisoned"]  # this is no poison
    again(turn).cast("lesser_restoration", 2, "c1")
    assert turn.actor.conditions == [] and [a.harm for a in why(turn)] == ["curse"]
    again(turn).cast("remove_curse", 3, "c1")
    assert why(turn) == [] and turn.actor.unhealing == ""


def test_lay_on_hands_cures_for_five_points():
    turn = fight("ogre", class_name="paladin", allies=1)
    suffer(turn, "disease", target="c2", conditions=["poisoned"])
    turn.state.characters["c2"].hp = 10
    again(turn)
    assert abilities.use(turn, "lay_on_hands", "c2", cure=True)
    ally = turn.state.characters["c2"]
    assert why(turn) == [] and ally.conditions == [] and ally.hp == 10
    assert turn.actor.resources_used["lay_on_hands"] == 5
    ally.conditions = ["poisoned"]
    abilities.use(again(turn), "lay_on_hands", "c2", cure=True)
    assert ally.conditions == []
    with pytest.raises(RuleError, match="no disease or poison"):
        abilities.use(again(turn), "lay_on_hands", "c2", cure=True)
    assert turn.actor.resources_used["lay_on_hands"] == 10


# --- the Potion of Poison --------------------------------------------------------------------

def test_a_poison_goes_on_in_a_fight():
    turn = fight("ogre")
    carry(turn.actor, "Potion of Poison")
    again(turn, 1, 1, 1, 1).use_item("Potion of Poison", None)
    assert turn.actor.hp == 57 and why(turn)[0].dice == "3d6"
    turn.rng = ScriptedRng(fallback=2)
    turn.start_turn(turn.actor)
    assert turn.actor.hp == 51
    for left in ("2d6", "1d6"):
        round_ends(turn, 20)
        assert why(turn)[0].dice == left and turn.actor.conditions == ["poisoned"]
    round_ends(turn, 20)
    assert why(turn) == [] and turn.actor.conditions == []


def test_outside_a_fight_it_does_not():
    turn = caster("fighter", enemies=())
    carry(turn.actor, "Potion of Poison")
    turn.rng = ScriptedRng(fallback=1)
    turn.use_item("Potion of Poison", None)
    assert why(turn)[0].dice == "" and turn.actor.conditions == ["poisoned"]


# --- saving and moving ------------------------------------------------------------------------

def test_harm_survives_a_reload_but_not_a_move_to_another_game():
    turn = fight("ogre")
    suffer(turn, "drain", drained=12)
    suffer(turn, "curse")
    saved = GameState.model_validate(json.loads(turn.state.model_dump_json()))
    tidy(saved)
    assert saved.characters["c1"].max_hp == 48 and saved.characters["c1"].unhealing == "all"
    elsewhere = GameState(characters=saved.characters)
    tidy(elsewhere)
    assert elsewhere.characters["c1"].max_hp == 60 and elsewhere.characters["c1"].effects == {}


def test_older_saves_have_no_lasting_harm():
    old = Affliction.model_validate({"target_id": "c1", "conditions": ["prone"], "lasts": "fight"})
    assert old.harm == "" and old.drained == 0
    turn = fight("ogre")
    weigh(turn.state)
    assert turn.actor.max_hp == 60


def test_the_story_has_no_numbers():
    told_as = prose.tell([
        "Ada's maximum HP falls by 9", "Ada's Strength falls by 3",
        "The mummy rot lowers Ada's maximum HP by 11",
        "Bo medicine check to stanch the wound vs DC 12: 1d20 (15) + 2 = 17, success",
        "Bo medicine check to stanch the wound vs DC 12: 1d20 (3) + 2 = 5, failure",
    ])
    assert told_as == (
        "Ada feels life itself drain away. Ada feels strength drain away. "
        "The mummy rot eats deeper into Ada. Bo binds the wound. Bo cannot stop the blood."
    )


# --- over the network -----------------------------------------------------------------------

def test_a_human_dungeon_master_cures(table):  # noqa: F811
    host, dm = table
    refused = _tool(dm, "cure", character_id=host.character_id)
    assert "suffers from nothing" in refused.text and refused.status_code >= 400
    assert _tool(dm, "cure").status_code == 422
    assert _tool(host, "cure", character_id=host.character_id).status_code == 403
