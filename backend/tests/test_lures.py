"""Creatures that charm, sing, kiss, glare, and a vampire's grip and bite."""

import pytest

from app.game import combat
from app.game.ailments import weigh
from app.game.prompt_state import state_json
from app.game.state import ActiveSpell, Companion, GameState, Intent
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from app.rules.lures import read_lures
from app.rules.monsters import ALL_MONSTERS, find_monster
from tests.conftest import ScriptedRng
from tests.test_archery import fight
from tests.test_enemy_magic import acts, foe, why
from tests.test_magic import again, log

FAIL, HOLD, HIT, MISS = 1, 20, 19, 2


def charmed(monster="dryad", *more, **kwargs):
    """A fight in which the first creature has just charmed the first character."""
    turn = fight(monster, *more, **kwargs)
    foe(turn).casts_used = dict.fromkeys(("entangle", "barkskin", "pass_without_trace"), 9)
    weigh(turn.state)  # a quick creature may have acted while initiative was rolled
    acts(turn, FAIL)
    assert "charmed" in turn.actor.conditions, log(turn)
    return turn


def end_turn(turn, *rolls):
    turn.rng = ScriptedRng(*rolls, fallback=1)
    turn.end_character_turn(turn.actor)
    return turn


def ally(turn, key="wolf"):
    monster = ALL_MONSTERS[key]
    friend = Companion(id="pet", owner_id="c1", monster=key, name="Rex", kind="ally",
                       armor_class=monster.armor_class, hp=monster.hp, max_hp=monster.hp)
    turn.state.companions = [friend]
    return friend


# --- the data ------------------------------------------------------------------------

@pytest.mark.parametrize(("key", "dc", "seen", "song", "willing"), [
    ("dryad", 14, True, False, False), ("succubus-incubus", 15, False, False, False),
    ("harpy", 11, False, True, False), ("vampire-vampire", 17, True, False, True),
])
def test_charms_are_read_from_the_data(key, dc, seen, song, willing):
    charm = ALL_MONSTERS[key].lures.charm
    assert (charm.ability, charm.dc) == ("wis", dc)
    assert (charm.seen, charm.song, charm.willing) == (seen, song, willing)


def test_the_kiss_the_glare_and_the_bite_are_read_too():
    kiss = MONSTERS["succubus-incubus"].lures.kiss
    assert (kiss.ability, kiss.dc, kiss.dice, kiss.damage_type) == ("con", 15, "5d10+5", "psychic")
    glare = MONSTERS["sea-hag"].lures.glare
    assert (glare.ability, glare.dc) == ("wis", 11)
    spawn = MONSTERS["vampire-spawn"]
    assert [a.name for a in spawn.attacks] == ["Claws", "Claws"]
    assert spawn.attacks[0].rider.escape_dc == 13 and spawn.attacks[0].rider.grabs
    assert spawn.bite.rider.feeds == "necrotic" and spawn.bite.damage[1] == ("2d6", "necrotic")
    assert [a.name for a in MONSTERS["vampire-vampire"].attacks] == ["Unarmed Strike"] * 2


def test_nobody_else_has_such_powers():
    """Kept as a list, so that a change in the wording or the reading shows."""
    with_lures = {k for k, m in ALL_MONSTERS.items() if any(vars(m.lures).values())}
    assert with_lures == {
        "dryad", "harpy", "succubus-incubus", "sea-hag", "vampire-vampire", "vampire-bat"}
    assert read_lures({"actions": [{"name": "Charm", "desc": "Charms everyone."}]}).charm is None


@pytest.mark.parametrize(("name", "key"), [
    ("Succubus", "succubus-incubus"), ("incubus", "succubus-incubus"),
    ("werewolf", "werewolf-human"), ("vampire", "vampire-vampire"), ("orc", "orc"),
])
def test_short_names_are_understood(name, key):
    assert find_monster(name).key == key


# --- being charmed -------------------------------------------------------------------

def test_a_failed_save_charms_and_a_success_protects():
    turn = charmed()
    charm = why(turn)[0]
    assert turn.actor.conditions == ["charmed"]
    assert (charm.ability, charm.dc, charm.rouses) == ("wis", 14, "any")
    turn = acts(fight("dryad"), HOLD)
    assert turn.actor.conditions == [] and why(turn) == []
    foe(turn).casts_used = {"entangle": 9}
    acts(turn, FAIL)
    assert turn.actor.conditions == [] and "Fey Charm" not in log(turn)


def test_the_charmed_do_not_harm_their_charmer():
    turn = charmed("dryad", "goblin", class_name="wizard", allies=1)
    dryad, goblin = foe(turn), foe(turn, 1)
    again(turn)
    for refused in (
        lambda: turn.attack(dryad.id, None),
        lambda: turn.cast("magic_missile", 1, dryad.id),
        lambda: turn.cast("fire_bolt", 0, dryad.id),
    ):
        with pytest.raises(RuleError, match="charmed by"):
            refused()
        assert not turn.action_used
    before = dryad.hp
    turn.actor.spells = [*turn.actor.spells, "burning_hands"]
    turn.cast("burning_hands", 1, None)
    assert goblin.hp < goblin.max_hp and dryad.hp == before


def test_somebody_else_and_other_enemies_are_fair_game():
    turn = charmed("dryad", "goblin", allies=1)
    again(turn, HIT, 4)
    turn.attack(foe(turn, 1).id, None)
    assert foe(turn, 1).hp < foe(turn, 1).max_hp
    turn.actor_id = "c2"
    again(turn, HIT, 4)
    turn.attack(foe(turn).id, None)
    assert foe(turn).hp < foe(turn).max_hp


def test_an_area_spell_with_only_the_charmer_about_is_refused():
    turn = charmed(class_name="wizard")
    turn.actor.spells = [*turn.actor.spells, "burning_hands"]
    slots = turn.actor.spell_slots["1"].remaining
    again(turn)
    with pytest.raises(RuleError, match="no enemies"):
        turn.cast("burning_hands", 1, None)
    assert turn.actor.spell_slots["1"].remaining == slots


def test_every_turn_ends_with_a_way_out():
    turn = end_turn(charmed(), FAIL)
    assert turn.actor.conditions == ["charmed"]
    end_turn(turn, HOLD)
    assert turn.actor.conditions == [] and why(turn) == []
    assert "no longer charmed" in log(turn)
    acts(turn, FAIL)  # and it does not work a second time
    assert turn.actor.conditions == []


def test_harm_brings_the_charmed_to_their_senses():
    turn = charmed("dryad", "goblin")
    acts(turn, HIT, 3, HOLD, number=1)
    assert turn.actor.conditions == [] and turn.actor.hp < turn.actor.max_hp
    turn = charmed("dryad", "goblin")
    acts(turn, HIT, 3, FAIL, number=1)
    assert turn.actor.conditions == ["charmed"]


def test_the_charm_ends_with_the_charmer_and_with_the_fight():
    turn = charmed(allies=1)
    turn.actor_id = "c2"
    turn._hurt_enemy(foe(turn), 200)
    assert turn.character("c1").conditions == [] and why(turn) == []
    turn = charmed()
    turn.end_encounter("over")
    assert turn.actor.conditions == [] and why(turn) == []


def test_a_charmer_that_cannot_act_loses_its_hold():
    turn = charmed()
    foe(turn).turned = True
    turn.loosen()
    assert turn.actor.conditions == []


def test_an_ally_shakes_the_charmed():
    turn = charmed(allies=1)
    turn.actor_id = "c2"
    again(turn, FAIL, fallback=1)
    turn.resolve_intent(Intent(type="wake", target_id="c1"))
    assert turn.character("c1").conditions == ["charmed"] and turn.action_used
    assert "Ada is still charmed by Dryad" in log(turn)  # the story must not free them
    again(turn, HOLD)
    turn.resolve_intent(Intent(type="wake", target_id="c1"))
    assert turn.character("c1").conditions == []
    again(turn)
    with pytest.raises(RuleError, match="neither charmed"):
        turn.resolve_intent(Intent(type="wake", target_id="c1"))


def test_nobody_shakes_themselves():
    turn = again(charmed())
    with pytest.raises(RuleError, match="neither charmed"):
        turn.resolve_intent(Intent(type="wake", target_id="c1"))


@pytest.mark.parametrize("race", ["elf", "half_elf"])
def test_fey_ancestry_helps(race):
    turn = fight("dryad")
    turn.actor.race = race
    acts(turn, FAIL, HOLD)
    assert turn.actor.conditions == []


def test_protection_from_evil_keeps_the_fey_out_but_not_a_harpy():
    for monster, safe in (("dryad", True), ("succubus-incubus", True), ("harpy", False)):
        turn = fight(monster)
        turn.state.spells = [ActiveSpell(
            spell="protection_from_evil", caster_id="c1", targets=["c1"], rounds=9)]
        acts(turn, FAIL)
        assert ("charmed" not in turn.actor.conditions) == safe


def test_the_blind_see_no_dryad():
    turn = fight("dryad")
    turn.actor.conditions = ["blinded"]
    assert "charmed" not in acts(turn, FAIL).actor.conditions


def test_one_victim_at_a_time_and_the_dryad_goes_for_the_others():
    turn = charmed(allies=2)
    dryad = foe(turn)
    turn.rng = ScriptedRng(1)
    assert turn.whom(dryad.id, "c1") in ("c2", "c3")
    assert turn.whom(dryad.id, "c2") == "c2"
    acts(turn, FAIL, FAIL, FAIL, target="c2")
    assert sum(a.rouses == "any" for a in why(turn)) == 1


def test_alone_with_a_dryad_there_is_still_a_way_out():
    turn = charmed()
    assert turn.whom(foe(turn).id, "c1") == "c1"
    for _ in range(3):
        end_turn(turn, HOLD)
    assert turn.actor.conditions == []
    again(turn, HIT, 4)
    turn.attack(foe(turn).id, None)


def test_companions_cannot_be_charmed():
    turn = fight("dryad")
    ally(turn)
    acts(turn, HIT, target="pet")
    assert why(turn) == [] and "Fey Charm" not in log(turn)


def test_the_dungeon_master_is_told_who_charmed_whom():
    turn = charmed()
    assert f"charmed by {foe(turn).name}" in state_json(turn)


def test_a_charm_survives_being_saved():
    turn = charmed()
    kept = GameState.model_validate(turn.state.model_dump()).encounter.afflictions[0]
    assert kept.rouses == "any"
    old = turn.state.model_dump()
    for entry in old["encounter"]["afflictions"]:
        del entry["rouses"]
    del old["encounter"]["restless"]
    assert GameState.model_validate(old).encounter.restless == []


# --- the song ------------------------------------------------------------------------

def singers(turn):
    return [c.id for c in turn.state.characters.values() if "charmed" in c.conditions]


@pytest.mark.parametrize(("allies", "held"), [(0, 1), (1, 1), (2, 2), (3, 2), (5, 3)])
def test_a_song_never_holds_more_than_half(allies, held):
    turn = acts(fight("harpy", allies=allies), fallback=1)
    assert len(singers(turn)) == held and "c1" in singers(turn)


def test_who_listens_can_only_hold_back():
    turn = again(charmed("harpy"))
    assert turn.actor.conditions == ["charmed", "incapacitated"]
    with pytest.raises(RuleError, match="only hold back"):
        turn.resolve_intent(Intent(type="attack", target_id=foe(turn).id))
    turn.resolve_intent(Intent(type="pass"))
    end_turn(turn, HOLD)
    assert turn.actor.conditions == []


def test_she_sings_once_and_then_attacks():
    turn = charmed("harpy")
    hp = turn.actor.hp
    acts(turn, HIT, 2, 2, HIT, 2)
    assert turn.actor.hp < hp and "sings" not in log(turn)
    assert "wis save" not in log(turn)  # her own claws break no spell
    assert "charmed" in turn.actor.conditions


def test_harm_by_another_breaks_the_song():
    turn = charmed("harpy", "goblin")
    acts(turn, HIT, 3, HOLD, number=1)
    assert turn.actor.conditions == []


def test_two_harpies_together_hold_no_more_than_half():
    turn = acts(fight("harpy", "harpy", allies=3), fallback=1)
    assert len(singers(turn)) == 2
    acts(turn, number=1, fallback=1)
    assert len(singers(turn)) == 2 and "sings" not in log(turn)
    assert len(why(turn)) == 2


def test_the_deaf_hear_nothing():
    turn = fight("harpy")
    turn.actor.conditions = ["deafened"]
    assert "charmed" not in acts(turn, FAIL).actor.conditions


def test_the_song_ends_with_the_harpy():
    turn = acts(fight("harpy", allies=2), fallback=1)
    turn.actor_id = next(c for c in turn.state.characters if c not in singers(turn))
    turn._hurt_enemy(foe(turn), 99)
    assert singers(turn) == [] and why(turn) == []


# --- the kiss ------------------------------------------------------------------------

def kissed(hp, *rolls, full=60):
    turn = charmed("succubus-incubus")
    turn.actor.max_hp, turn.actor.hp = full, hp
    return acts(turn, *rolls)


def test_a_kiss_hurts_and_lowers_the_maximum():
    turn = kissed(60, FAIL, 4, 4, 4, 4, 4, FAIL)
    assert "Draining Kiss" in log(turn)
    assert turn.actor.hp == turn.actor.max_hp == 35 and turn.actor.drained == 25
    turn.end_afflictions("day")
    assert turn.actor.max_hp == 60


def test_a_save_halves_it():
    assert kissed(60, HOLD, 4, 4, 4, 4, 4, FAIL).actor.hp == 48


def test_one_kiss_fells_nobody_who_has_more_than_half():
    turn = kissed(31, FAIL, 10, 10, 10, 10, 10, FAIL)
    assert turn.actor.hp == 1 and turn.actor.status == "ok" and turn.actor.max_hp == 30
    acts(turn, FAIL, 10, 10, 10, 10, 10)  # the next one does
    assert turn.actor.status == "dying"


def test_the_harm_of_a_kiss_allows_a_new_save():
    turn = kissed(60, FAIL, 4, 4, 4, 4, 4, HOLD)
    assert turn.actor.conditions == []
    acts(turn, MISS)  # and now it has to use its claws
    assert "attacks" in log(turn) and "Kiss" not in log(turn)


def test_a_succubus_returns_to_its_victim():
    turn = charmed("succubus-incubus", allies=2)
    assert turn.whom(foe(turn).id, "c3") == "c1"


# --- the glare -----------------------------------------------------------------------

def test_a_glare_takes_half_of_what_is_left_and_only_once():
    turn = fight("sea-hag")
    turn.actor.max_hp = turn.actor.hp = 41
    turn.actor.conditions = ["frightened"]
    acts(turn, FAIL)
    assert turn.actor.hp == 21 and "Death Glare" in log(turn)
    acts(turn, MISS)
    assert "Death Glare" not in log(turn)


def test_who_is_not_afraid_is_safe_from_it():
    turn = fight("sea-hag", allies=1)
    hag, second = foe(turn), turn.character("c2")
    turn.state.encounter.braved = ["c1:sea-hag", "c2:sea-hag"]
    assert "Death Glare" not in log(acts(turn, MISS))
    second.conditions = ["frightened"]
    assert turn.whom(hag.id, "c1") == "c2"
    acts(turn, HOLD, target="c2")
    assert second.hp == second.max_hp and turn.whom(hag.id, "c1") == "c1"


# --- a vampire spawn -----------------------------------------------------------------

def held(*rolls, hp=60, **kwargs):
    """A spawn whose first claw has just taken hold; the second one misses."""
    turn = fight("vampire-spawn", **kwargs)
    weigh(turn.state)
    turn.actor.max_hp = turn.actor.hp = hp
    return acts(turn, HIT, *(rolls or (MISS,)))


def test_a_claw_takes_hold_instead_of_hurting():
    turn = held()
    assert turn.actor.hp == 60 and turn.actor.conditions == ["grappled"]
    assert why(turn)[0].escape_dc == 13 and turn.prey_of(foe(turn)) == "c1"
    assert "(Bite)" not in log(turn)  # its victim has a turn to break free


def test_the_bite_drains_and_feeds():
    turn = held()
    spawn = foe(turn)
    spawn.hp = 40
    acts(turn, HIT, 3, 5, 5, MISS)  # 1d6+3 piercing and 2d6 necrotic
    assert turn.actor.drained == 10 and spawn.hp == 45
    assert turn.actor.hp == 60 - 16 and turn.actor.max_hp == 50
    turn.end_afflictions("day")
    assert turn.actor.max_hp == 60


def test_it_lets_go_once_it_has_drunk_and_may_take_hold_again():
    turn = held()
    acts(turn, HIT, 3, 5, 5, MISS)
    assert turn.actor.conditions == [] and "lets go of Ada" in log(turn)
    turn = held()
    acts(turn, HIT, 3, 5, 5, HIT)
    bites, claws = log(turn).count("(Bite)"), log(turn).count("(Claws)")
    assert (bites, claws) == (1, 1) and turn.actor.conditions == ["grappled"]
    assert turn.actor.hp == 60 - 16


def test_while_it_holds_its_claws_hurt():
    turn = held()
    acts(turn, MISS, HIT, 2, 2)  # the bite misses
    assert turn.actor.hp == 60 - 7 and turn.actor.conditions == ["grappled"]


def test_breaking_free_stops_the_biting():
    turn = held()
    again(turn, HOLD)
    turn.resolve_intent(Intent(type="escape"))
    assert turn.actor.conditions == []
    assert "(Bite)" not in log(acts(turn, MISS, MISS))


def test_the_paralyzed_are_bitten_without_a_grip():
    turn = fight("vampire-spawn")
    turn.actor.conditions = ["paralyzed"]
    acts(turn, MISS, MISS)
    assert "(Bite)" in log(turn) and why(turn) == []


def test_drained_life_makes_nobody_easier_to_kill_outright():
    turn = held()
    turn.actor.hp = 50
    acts(turn, HIT, 3, 6, 6, MISS)
    turn.actor.hp = 5
    turn.actor.take_damage(5 + 59)  # more than what is left of the maximum
    assert turn.actor.max_hp == 48 and turn.actor.status == "dying"
    turn.actor.heal_character(5)
    turn.actor.take_damage(5 + 60)
    assert turn.actor.status == "dead"


def test_companions_are_clawed_but_neither_held_nor_bitten():
    turn = fight("vampire-spawn")
    friend = ally(turn, "brown-bear")
    acts(turn, HIT, 2, 2, HIT, 2, 2, target="pet")
    assert friend.hp < friend.max_hp and why(turn) == [] and "(Bite)" not in log(turn)


def test_a_resisted_bite_drains_less():
    turn = held()
    drunk = turn.lessened(turn.actor, [(9, "necrotic")], halved=True)
    assert drunk == (4, False)


def test_a_vampire_bites_whom_it_has_charmed():
    turn = fight("dryad")
    foe(turn).monster = "vampire-vampire"  # too strong for any party here to meet
    acts(turn, FAIL)
    turn.actor.max_hp = turn.actor.hp = 90
    acts(turn, HIT, 3, 3, 3, 3, FAIL, MISS)
    assert "(Bite)" in log(turn) and "grappled" not in turn.actor.conditions
    assert turn.actor.drained == 9


# --- in the order of a real fight ----------------------------------------------------

def test_the_turn_order_plays_it_all():
    turn = fight("succubus-incubus", allies=1)
    combat.sync(turn)
    for _ in range(12):
        if not turn.living_enemies() or all(c.hp == 0 for c in turn.state.characters.values()):
            break
        turn.rng = ScriptedRng(fallback=3)
        combat.end_turn(turn)
    assert "uses Charm" in log(turn) and "Draining Kiss" in log(turn)
