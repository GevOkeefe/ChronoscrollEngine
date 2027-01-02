"""Creatures that cast: what they choose, how they pay, and what the party can do."""

import pytest

from app.game import combat, magic, prose
from app.game.engine import Companion, Encounter, Intent
from app.game.repository import tidy
from app.game.state import Affliction
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from tests.conftest import ScriptedRng, auto_choices
from tests.test_game import Seat, client, fake  # noqa: F401 (fixtures)
from tests.test_magic import active, again, caster, log
from tests.test_wards import wizard

FAIL, HOLD = 2, 19  # saving throws


def fight(*enemies, allies=0, level=5, class_name="fighter", late=False, spells=()):
    turn = caster(class_name, "light", *spells, enemies=enemies, allies=allies, level=level)
    for character in turn.state.characters.values():
        character.max_hp = character.hp = 60
    # A quick creature may have acted while initiative was rolled.
    turn.end_spells(list(turn.state.spells))
    for enemy in turn.state.encounter.enemies:
        enemy.slots_used, enemy.casts_used = {}, {}
    turn.state.encounter.round = 5 if late else 1
    return turn


def foe(turn, number=0):
    return turn.state.encounter.enemies[number]


def acts(turn, *rolls, target="c1", number=0, fallback=1):
    """The creature's turn, with these dice."""
    turn._enemies_acted.clear()
    turn.log.clear()
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    turn.enemy_turn(foe(turn, number).id, target)
    return turn


def why(turn):
    return turn.state.encounter.afflictions


# --- what it chooses ----------------------------------------------------------------

def test_a_cult_fanatic_holds_someone_and_the_hold_has_a_way_out():
    turn = acts(fight("cult-fanatic"), FAIL)
    assert active(turn) == ["hold_person"] and turn.actor.conditions == ["paralyzed"]
    assert foe(turn).slots_used == {"2": 1}
    assert (why(turn)[0].spell, why(turn)[0].ability, why(turn)[0].dc) == ("hold_person", "wis", 11)
    turn.rng = ScriptedRng(HOLD)
    turn.end_character_turn(turn.actor)
    assert turn.actor.conditions == [] and why(turn) == [] and active(turn) == []


def test_a_resisted_spell_costs_the_slot_all_the_same():
    turn = acts(fight("cult-fanatic"), HOLD)
    assert active(turn) == [] and turn.actor.conditions == [] and "Nobody is affected" in log(turn)
    assert foe(turn).slots_used == {"2": 1}


def test_it_concentrates_on_one_spell_at_a_time():
    turn = acts(fight("cult-fanatic", allies=1), FAIL)
    acts(turn, target="c2")
    assert active(turn) == ["hold_person"] and "Inflict Wounds" in log(turn)


def test_a_bonus_action_spell_leaves_room_for_weapons_but_no_other_spell():
    turn = fight("cult-fanatic")
    foe(turn).slots_used = {"2": 3}  # no Hold Person
    acts(turn)
    assert active(turn) == ["shield_of_faith"] and turn.enemy_armor_class(foe(turn)) == 15
    assert "attacks" in log(turn) and "Inflict Wounds" not in log(turn)


def test_the_spells_that_last_belong_to_the_first_rounds():
    turn = acts(fight("cult-fanatic", late=True), FAIL)
    assert active(turn) == [] and "Inflict Wounds" in log(turn)


def test_an_acolyte_blesses_its_side_and_heals_the_wounded():
    turn = acts(fight("acolyte", "goblin"))
    assert turn.state.spells[0].targets == [foe(turn).id, foe(turn, 1).id]
    foe(turn, 1).hp = 1
    acts(turn, 4, 4)
    assert "Cure Wounds" in log(turn) and foe(turn, 1).hp == MONSTERS["goblin"].hp


def test_magic_does_not_mend_the_undead():
    turn = fight("acolyte", "zombie", late=True)
    foe(turn, 1).hp = 1
    acts(turn)
    assert "Cure Wounds" not in log(turn)


def test_an_area_spell_is_worth_it_against_several():
    alone, group = fight("priest", late=True), fight("priest", allies=2, late=True)
    assert "Spirit Guardians" not in log(acts(alone))
    acts(group, 4, 4, 4, FAIL, HOLD, FAIL)
    assert [c.hp for c in group.state.characters.values()] == [48, 54, 48]


def test_without_slots_it_falls_back_on_cantrips_or_weapons():
    turn = fight("priest", late=True)
    foe(turn).slots_used = {"1": 4, "2": 3, "3": 2}
    acts(turn, 5, 5, FAIL)
    assert "Sacred Flame" in log(turn) and turn.actor.hp == 50


def test_innate_spells_run_out_for_the_day():
    turn = fight("dust-mephit")
    turn.actor.hp = 10
    acts(turn, 5, 5, 5, 5, 5)
    assert foe(turn).casts_used == {"sleep": 1} and turn.actor.conditions == ["unconscious"]
    turn.end_spells(list(turn.state.spells))
    assert turn.actor.conditions == []
    assert "Sleep" not in log(acts(turn))


def test_a_creature_that_holds_its_prey_keeps_to_it():
    turn = fight("couatl")
    turn._keep(Affliction(target_id="c1", source_id=foe(turn).id, conditions=["grappled"],
                          escape_dc=12))
    acts(turn)
    assert active(turn) == [] and "attacks" in log(turn)


def test_a_companion_can_be_the_target():
    turn = fight("priest", late=True)
    turn.state.companions = [Companion(
        id="k1", owner_id="c1", monster="wolf", kind="ally", name="Kip",
        hp=11, max_hp=11)]
    acts(turn, 15, 3, 3, 3, 3, target="k1", fallback=3)
    assert "Kip" in log(turn) and turn.actor.hp == 60 or "Spirit Guardians" in log(turn)


# --- sleep --------------------------------------------------------------------------

def sleepers(turn, *rolls):
    return acts(turn, *(rolls or (5, 5, 5, 5, 5)))


def test_sleep_takes_the_weakest_and_spares_elves():
    turn = fight("dust-mephit", allies=2)
    turn.actor.hp, turn.actor.race = 5, "elf"
    turn.character("c2").hp = 10
    sleepers(turn)
    asleep = [c.id for c in turn.state.characters.values() if "unconscious" in c.conditions]
    assert asleep == ["c2"]


def test_a_sleeper_can_only_wait_is_hit_hard_and_wakes_from_the_blow():
    turn = fight("dust-mephit", "goblin", allies=1)
    turn.actor.hp = 20
    sleepers(turn)
    with pytest.raises(RuleError, match="only hold back"):
        turn.resolve_intent(Intent(type="attack", target_id=foe(turn).id))
    acts(turn, 5, 15, 3, 3, number=1)
    assert "advantage" in log(turn) and "wakes up" in log(turn)
    assert turn.actor.conditions == [] and turn.actor.hp == 12 and active(turn) == []


def test_an_ally_shakes_a_sleeper_awake():
    turn = fight("dust-mephit", allies=1)
    turn.character("c2").hp = 10
    sleepers(turn)
    again(turn)
    turn.resolve_intent(Intent(type="wake", target_id="c2"))
    assert turn.character("c2").conditions == [] and turn.action_used
    again(turn)
    with pytest.raises(RuleError, match="neither charmed nor"):
        turn.resolve_intent(Intent(type="wake", target_id="c2"))
    assert not turn.action_used


def test_falling_in_ones_sleep_is_still_unconsciousness():
    turn = fight("dust-mephit", "goblin")
    turn.actor.hp = 3
    sleepers(turn)
    acts(turn, 15, 15, 6, 6, number=1)
    assert turn.actor.hp == 0 and turn.actor.conditions == ["unconscious"] and why(turn) == []


def test_a_whole_party_asleep_does_not_stop_the_game():
    turn = fight("dust-mephit", allies=1)
    for character in turn.state.characters.values():
        character.hp = 8
    sleepers(turn)
    assert all("unconscious" in c.conditions for c in turn.state.characters.values())
    turn.rng = ScriptedRng(fallback=10)
    turn.action_used = False
    turn.resolve_intent(Intent(type="pass"))
    combat.end_turn(turn)
    assert turn.state.encounter.active_id in turn.state.characters


# --- other spells on the party ------------------------------------------------------

def test_the_plants_of_entangle_are_torn_with_strength():
    turn = fight("dryad", allies=1)
    turn.state.encounter.braved = [f"c{n}:dryad:Fey Charm" for n in (1, 2)]  # not charmed
    acts(turn, FAIL, FAIL)
    assert [c.conditions for c in turn.state.characters.values()] == [["restrained"]] * 2
    assert turn.prey_of(foe(turn)) is None
    again(turn, HOLD)
    turn.resolve_intent(Intent(type="escape"))
    assert "str check to break free vs DC 14" in log(turn) and turn.actor.conditions == []
    assert turn.state.spells[0].targets == ["c2"]


def test_faerie_fire_outlines_without_a_condition():
    turn = acts(fight("drow"), FAIL)
    assert active(turn) == ["faerie_fire"] and turn.actor.conditions == []
    assert turn.exposure(turn.actor, melee=True) == ["advantage"]


def test_enfeeblement_halves_blows_of_strength():
    turn = fight("night-hag", class_name="fighter")
    foe(turn).casts_used = {"sleep": 2}
    acts(turn, 18)
    assert active(turn) == ["ray_of_enfeeblement"] and why(turn)[0].conditions == []
    before = foe(turn).hp
    again(turn, 15, 6, 15, 6, fallback=6)
    turn.attack(foe(turn).id, None)
    weak = before - foe(turn).hp
    foe(turn).hp = before
    turn.end_spells(list(turn.state.spells))
    again(turn, 15, 6, 15, 6, fallback=6)
    turn.attack(foe(turn).id, None)
    assert 0 < weak <= (before - foe(turn).hp) / 2
    assert why(turn) == []


def test_shaking_off_a_spell_without_a_condition_is_told():
    turn = fight("night-hag")
    foe(turn).casts_used = {"sleep": 2}
    acts(turn, 18)
    turn.rng = ScriptedRng(HOLD)
    turn.end_character_turn(turn.actor)
    assert "shakes off Ray of Enfeeblement" in log(turn) and active(turn) == []


# --- how their spells end -----------------------------------------------------------

def held_by_fanatic(**kwargs):
    return acts(fight("cult-fanatic", allies=1, **kwargs), FAIL, target="c2")


def test_harm_can_break_a_creatures_concentration():
    turn = held_by_fanatic()
    turn.rng = ScriptedRng(HOLD)
    assert "keeps up Hold Person" in turn._hurt_enemy(foe(turn), 5)
    turn.rng = ScriptedRng(FAIL)
    assert "loses hold of Hold Person" in turn._hurt_enemy(foe(turn), 5)
    assert turn.character("c2").conditions == [] and why(turn) == []


def test_a_fallen_caster_frees_whom_it_held():
    turn = held_by_fanatic()
    assert "Hold Person ends" in turn._hurt_enemy(foe(turn), 99)
    assert turn.character("c2").conditions == [] and active(turn) == []


def test_a_caster_put_to_sleep_loses_its_spell():
    turn = acts(fight("cult-fanatic", allies=1, class_name="wizard", spells=("sleep",)),
                FAIL, target="c2")
    foe(turn).hp = 5
    again(turn)
    turn.cast("sleep", 1, foe(turn).id)
    assert turn.character("c2").conditions == [] and active(turn) == ["sleep"]


def test_blindness_outlives_its_caster_until_the_fight_is_over():
    turn = acts(fight("deep-gnome-svirfneblin", "goblin"), FAIL)
    assert turn.actor.conditions == ["blinded"]
    turn._hurt_enemy(foe(turn), 99)
    assert turn.actor.conditions == ["blinded"]
    turn.end_encounter("Over")
    assert turn.actor.conditions == [] and active(turn) == [] and why(turn) == []


def test_spells_run_out_after_their_rounds():
    turn = held_by_fanatic()
    turn.state.spells[0].rounds = 1
    turn.count_round(foe(turn).id)
    assert turn.character("c2").conditions == []


def test_two_reasons_for_a_condition_end_apart():
    turn = held_by_fanatic()
    turn.disable(turn.character("c2"), "paralyzed")
    turn._hurt_enemy(foe(turn), 99)
    assert turn.character("c2").conditions == ["paralyzed"]


def test_a_player_cannot_end_a_creatures_spell_and_sees_whose_it_is():
    turn = held_by_fanatic()
    with pytest.raises(RuleError, match="not concentrating"):
        turn.stop_concentrating()
    seen = magic.view(turn.state)[0]
    assert seen["caster"] == "Cult Fanatic 1" and seen["helps"] is False
    assert "by Cult Fanatic 1 on" in magic.told(turn.state)[0]


def test_loading_a_game_keeps_a_creatures_spell_and_drops_an_orphan():
    turn = held_by_fanatic()
    tidy(turn.state)
    assert active(turn) == ["hold_person"] and turn.character("c2").conditions == ["paralyzed"]
    turn.state.encounter.enemies = []
    tidy(turn.state)
    assert active(turn) == [] and turn.character("c2").conditions == []


def test_a_saved_fight_without_the_new_fields_loads():
    turn = fight("priest")
    saved = turn.state.encounter.model_dump()
    saved.pop("reacted")
    for enemy in saved["enemies"]:
        del enemy["slots_used"], enemy["casts_used"]
    assert Encounter.model_validate(saved).enemies[0].slots_used == {}


def test_the_story_tells_spells_without_dice():
    turn = held_by_fanatic()
    told = prose.tell(turn.log)
    assert told.endswith("Ada fails to resist. Ada is held.") and "DC" not in told
    turn.log.clear()
    turn.rng = ScriptedRng(HOLD)
    turn.record(turn._hurt_enemy(foe(turn), 5))
    assert "keeps up Hold Person." in prose.tell(turn.log)
    turn = counter("mage")
    foe(turn).slots_used = {"1": 4, "2": 3, "3": 3}
    assert "check" not in prose.tell(acts(turn, HOLD).log)


# --- defending itself ---------------------------------------------------------------

def test_a_mage_shields_itself_once_a_round():
    turn = fight("mage")
    turn.rng = ScriptedRng(fallback=1)
    assert turn.aim_at(foe(turn), 5, "none")[0] is False
    turn.rng = ScriptedRng(10)
    hit, _, text = turn.aim_at(foe(turn), 5, "none")  # 15 against 12, then 17
    assert not hit and "vs AC 17" in text and foe(turn).slots_used == {"1": 1}
    turn.rng = ScriptedRng(18)
    assert turn.aim_at(foe(turn), 5, "none")[0] and foe(turn).slots_used == {"1": 1}
    turn.count_round(foe(turn).id)
    assert turn.enemy_armor_class(foe(turn)) == 12


def test_a_shield_would_not_help_so_none_is_cast():
    turn = fight("mage")
    turn.rng = ScriptedRng(19)
    assert turn.aim_at(foe(turn), 5, "none")[0] and foe(turn).slots_used == {}


def test_a_mage_stops_magic_missile():
    turn = fight("mage", class_name="wizard", spells=("magic_missile",))
    before = foe(turn).hp
    turn.cast("magic_missile", 1, foe(turn).id)
    assert foe(turn).hp == before and "stops every dart" in log(turn)


def test_images_and_blur_guard_a_lamia():
    turn = acts(fight("lamia"))
    assert active(turn) == ["mirror_image"]
    turn.rng = ScriptedRng(20, 15)
    assert turn.aim_at(foe(turn), 9, "none")[0] is False
    assert turn.state.spells[0].power == 2 and "bursts" in log(turn)
    mephit = acts(fight("steam-mephit"))
    assert active(mephit) == ["blur"]
    assert mephit.attack_mode(foe(mephit).id) == "disadvantage"


# --- the party's reactions ----------------------------------------------------------

def counter(*enemies, switch=True, late=True):
    turn = wizard("counterspell", "shield", enemies=enemies, level=5)
    turn.actor.hp = turn.actor.max_hp = 60
    turn.actor.reactions = {"counterspell": "auto" if switch else "off"}
    turn.state.encounter.round = 5 if late else 1
    return turn


def spent(turn):
    return turn.actor.spell_slots["3"].used


def test_counterspell_stops_a_spell_and_the_creature_still_pays():
    turn = acts(counter("priest"))
    assert "casts Counterspell (level 3 slot)" in log(turn) and "Guiding Bolt is countered" in log(turn)
    assert turn.actor.hp == 60 and spent(turn) == 1 and sum(foe(turn).slots_used.values()) == 1


def test_counterspell_waits_for_the_players_word():
    assert spent(acts(counter("priest", switch=False))) == 0


def test_a_cantrip_is_not_worth_it():
    turn = counter("priest")
    foe(turn).slots_used = {"1": 4, "2": 3, "3": 2}
    acts(turn)
    assert "Sacred Flame" in log(turn) and spent(turn) == 0


def test_stronger_magic_takes_an_ability_check():
    for roll, countered in ((FAIL, False), (HOLD, True)):
        turn = counter("mage")
        foe(turn).slots_used = {"1": 4, "2": 3, "3": 3, "5": 1}
        acts(turn, roll)
        assert "(level 4)" in log(turn) and "int check vs DC 14" in log(turn)
        assert ("is countered" in log(turn)) is countered and spent(turn) == 1


@pytest.mark.parametrize("trouble", ["no slot", "blinded", "stunned", "down", "reacted"])
def test_when_nobody_can_counter(trouble):
    turn = counter("priest")
    if trouble == "no slot":
        turn.actor.spell_slots["3"].used = turn.actor.spell_slots["3"].max
    elif trouble == "down":
        turn.actor.hp = 0
        turn.state.characters["c2"] = turn.actor.model_copy(deep=True, update={
            "id": "c2", "hp": 60, "reactions": {}})
    elif trouble == "reacted":
        turn.react(turn.actor)
    else:
        turn.actor.set_condition(trouble, True)
    acts(turn, target="c2" if trouble == "down" else "c1")
    assert "Counterspell" not in log(turn)


def test_shield_and_counterspell_share_one_reaction_a_round():
    turn = counter("priest", "goblin")
    turn.actor.reactions = {**turn.actor.reactions, "shield": "auto"}
    acts(turn, fallback=3)
    assert "Counterspell" in log(turn)
    acts(turn, 11, number=1, fallback=1)  # 15 hits, and Shield would have helped
    assert "casts Shield" not in log(turn) and "hit" in log(turn)
    combat.end_turn(turn)
    assert turn.actor.id not in turn.state.encounter.reacted


def test_the_players_shield_stops_magic_missile():
    turn = counter("night-hag", switch=False)
    turn.actor.reactions = {**turn.actor.reactions, "shield": "auto"}
    turn.log.clear()
    turn.blast([turn.actor], "", 14, 10, "force", False, spell="magic_missile")
    turn.blast([turn.actor], "", 14, 10, "force", False, spell="magic_missile")
    assert turn.actor.hp == 60 and turn.actor.spell_slots["1"].used == 1


def test_the_switch_is_for_those_who_know_the_spell(client):
    seat = Seat(client, client.post("/api/session/new", json={
        "title": "Spells", "player_name": "Host"}).json())
    seat.make_character("wizard")  # level 1
    refused = seat.call("PATCH", "/api/character/reactions", json={
        "reaction": "counterspell", "mode": "auto"})
    assert refused.status_code == 422 and "no such reaction" in refused.text
    host = Seat(client, client.post("/api/session/new", json={
        "title": "Spells", "player_name": "Host"}).json())
    options = auto_choices("wizard", 5)
    if "counterspell" not in options["spells"]:
        options["spells"] = [*options["spells"][:-1], "counterspell"]
    host.make_character("wizard", level=5, spells=options["spells"])
    done = host.call("PATCH", "/api/character/reactions", json={
        "reaction": "counterspell", "mode": "auto"})
    assert done.status_code == 200
    host.call("PATCH", "/api/character/reactions", json={
        "reaction": "shield", "mode": "off"})
    assert host.setting("counterspell") == "auto"


# --- creatures that counter, and stronger magic -------------------------------------------

def versus_mage(*spells, late=False, **slots):
    """A wizard of level 5 whose turn it is, and a mage with these slots already spent."""
    turn = wizard(*spells, enemies=("mage",), level=5)
    turn.actor.hp = turn.actor.max_hp = 60
    turn.end_spells(list(turn.state.spells))
    foe(turn).slots_used, foe(turn).reacted = {k.strip("l"): v for k, v in slots.items()}, False
    foe(turn).hp = foe(turn).max_hp = 200
    return again(turn)


def test_a_mage_counters_a_fireball():
    turn = versus_mage("fireball")
    turn.cast("fireball", 3, foe(turn).id)
    assert log(turn).split("\n") == [
        "Ada begins to cast Fireball (level 3 slot)", "Mage 1 casts Counterspell (level 3)",
        "Ada's Fireball is countered and does nothing",
    ]
    assert foe(turn).hp == 200 and foe(turn).slots_used == {"3": 1} and foe(turn).reacted
    assert turn.actor.spell_slots["3"].used == 1 and turn.action_used


def test_it_has_one_reaction_a_round():
    turn = versus_mage("fireball", "magic_missile")
    turn.cast("fireball", 3, foe(turn).id)
    again(turn).cast("fireball", 3, foe(turn).id)
    assert foe(turn).hp < 200
    before = foe(turn).hp
    again(turn).cast("magic_missile", 1, foe(turn).id)  # nor can it raise its Shield
    assert foe(turn).hp < before
    turn.start_enemy_turn(foe(turn))
    assert not foe(turn).reacted


@pytest.mark.parametrize("why_not", ["level", "slots", "reacted", "turned", "stunned", "hidden"])
def test_when_it_cannot_counter(why_not):
    turn = versus_mage("fireball", "magic_missile")
    spell = "magic_missile" if why_not == "level" else "fireball"
    if why_not == "slots":
        foe(turn).slots_used = {"3": 3, "4": 3, "5": 1}
    elif why_not == "stunned":
        foe(turn).stunned_by, foe(turn).stunned_turns = "c1", 1
    elif why_not == "hidden":
        turn.actor.effects = {"hidden": 1}
    elif why_not != "level":
        setattr(foe(turn), why_not, True)
    turn.cast(spell, 0, foe(turn).id)
    assert "Counterspell" not in log(turn)


def test_the_counter_can_be_countered():
    turn = versus_mage("fireball", "counterspell")
    turn.actor.reactions = {**turn.actor.reactions, "counterspell": "auto"}
    turn.cast("fireball", 3, foe(turn).id)
    assert "Mage 1's Counterspell is countered" in log(turn) and foe(turn).hp < 200
    assert turn.actor.spell_slots["3"].used == 2 and foe(turn).slots_used == {"3": 1}


def test_a_countered_lasting_spell_leaves_nothing():
    turn = versus_mage("hold_person")
    turn.cast("hold_person", 2, foe(turn).id)
    assert active(turn) == [] and turn.actor.spell_slots["2"].used == 1 and turn.action_used


def test_a_mage_vanishes():
    turn = versus_mage()
    turn.state.encounter.round = 1
    acts(turn)
    assert active(turn) == ["greater_invisibility"]
    assert turn.enemy_attack_mode(foe(turn), "c1", spell=True) == "advantage"
    assert turn.attack_mode(foe(turn).id) == "disadvantage"
    turn.actor.reactions, turn.actor.spells = {"counterspell": "auto"}, [*turn.actor.spells, "counterspell"]
    acts(turn)
    assert "Mage 1 casts" in log(turn) and "Ada casts Counterspell" not in log(turn)


def test_against_a_crowd_the_blast_comes_first():
    turn = fight("mage", allies=2)
    acts(turn)
    assert "casts Cone of Cold (level 5)" in log(turn) and active(turn) == []
    turn.state.encounter.round = 2
    acts(turn)
    assert active(turn) == ["greater_invisibility"]


def test_players_cannot_learn_the_strong_spells():
    from app.rules.items import scroll_spell
    from app.rules.spells import SPELLS
    for key in ("ice_storm", "cone_of_cold", "blight", "flame_strike", "greater_invisibility"):
        assert SPELLS[key].classes == () or not SPELLS[key].classes
        assert SPELLS[key].level > 3 and scroll_spell(f"Scroll of {SPELLS[key].name}") is None
    assert SPELLS["ice_storm"].damage_type == "cold"
    assert SPELLS["flame_strike"].damage_type == "fire"
    assert SPELLS["cone_of_cold"].dice == "8d8"
