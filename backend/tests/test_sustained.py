"""Spells that harm more than once."""

import pytest

from app.game import combat, magic, prose
from app.game.engine import Intent
from app.rules.character import RuleError
from app.rules.spell_effects import SUSTAINED
from app.rules.spells import SPELLS
from tests.conftest import ScriptedRng, Step, auto_choices
from tests.test_game import Seat, client, fake, spawn  # noqa: F401 (fixtures)
from tests.test_magic import active, again, caster, log


def foe(turn, number=0):
    return turn.state.encounter.enemies[number]


def refused(turn, why, act):
    with pytest.raises(RuleError, match=why):
        act()
    turn.action_used = False


def later(turn, *rolls, fallback=10):
    """The same caster's next turn in the fight."""
    turn.count_round("c1")
    return again(turn, *rolls, fallback=fallback)


def hurt_by(turn, act, number=0):
    before = foe(turn, number).hp
    act()
    return before - foe(turn, number).hp


# --- striking again -----------------------------------------------------------------

def test_a_spiritual_weapon_strikes_with_the_bonus_action_every_turn():
    turn = caster("cleric")
    modifier = turn.actor.modifier("wis")
    turn.rng = ScriptedRng(15, 4)
    assert hurt_by(turn, lambda: turn.cast("spiritual_weapon", 2, "ogre-1")) == 4 + modifier
    encounter = turn.state.encounter
    assert encounter.bonus_used and encounter.bonus_spell and active(turn) == ["spiritual_weapon"]
    assert magic.concentration_of(turn.state, "c1") is None
    later(turn, 15, 6)
    struck = hurt_by(turn, lambda: turn.strike_again("spiritual_weapon", "ogre-1", quick=True))
    assert struck == 6 + modifier
    assert encounter.bonus_used and not turn.action_used
    assert not encounter.bonus_spell  # nothing was cast: a spell may follow
    refused(turn, "already used your bonus action",
            lambda: turn.strike_again("spiritual_weapon", "ogre-1", quick=True))


def test_a_higher_slot_still_counts_when_it_strikes_again():
    turn = caster("cleric")
    turn.cast("spiritual_weapon", 3, "ogre-1")
    assert turn.state.spells[0].dice == f"1d8+1d8{turn.actor.modifier('wis'):+d}"


def test_a_miss_is_a_miss_but_the_weapon_stays():
    turn = caster("cleric", rolls=(2,))
    assert hurt_by(turn, lambda: turn.cast("spiritual_weapon", 2, "ogre-1")) == 0
    assert active(turn) == ["spiritual_weapon"]


@pytest.mark.parametrize(("key", "class_name"), [
    ("flaming_sphere", "druid"), ("moonbeam", "druid"), ("call_lightning", "druid"),
    ("vampiric_touch", "wizard"), ("heat_metal", "druid"), ("witch_bolt", "wizard"),
])
def test_each_strikes_at_once_and_again_from_the_next_turn(key, class_name):
    turn = caster(class_name, key)
    effect = SUSTAINED[key]
    turn.rng = ScriptedRng(15, fallback=4)
    foe(turn).armor_class = 10
    assert hurt_by(turn, lambda: turn.cast(key, 0, "ogre-1")) > 0
    assert active(turn) == [key] and magic.concentration_of(turn.state, "c1")
    shown = magic.view(turn.state)[0]
    assert (shown["again"], shown["ready"]) == (effect.again, False)
    quick = effect.again == "bonus"
    again(turn)
    refused(turn, "from your next turn on", lambda: turn.strike_again(key, "ogre-1", quick))
    later(turn, 15, fallback=4)
    assert magic.view(turn.state)[0]["ready"]
    refused(turn, "strikes again with your", lambda: turn.strike_again(key, "ogre-1", not quick))
    assert hurt_by(turn, lambda: turn.strike_again(key, "ogre-1", quick)) > 0
    assert turn.action_used != quick and turn.state.encounter.bonus_used == quick


def test_half_damage_on_a_save_counts_every_time():
    turn = caster("druid", "moonbeam", rolls=(1, 8, 8))
    assert hurt_by(turn, lambda: turn.cast("moonbeam", 2, "ogre-1")) == 16
    later(turn, 20, 8, 8)
    assert hurt_by(turn, lambda: turn.strike_again("moonbeam", "ogre-1")) == 8


def test_witch_bolt_and_heat_metal_hold_on_to_their_victim():
    turn = caster("wizard", "witch_bolt", enemies=("ogre", "ogre"), rolls=(15, 6, 6))
    turn.cast("witch_bolt", 1, "ogre-1")
    assert turn.state.spells[0].targets == ["ogre-1"]
    later(turn, 7)
    # No roll to hit, and nobody else can be chosen.
    assert hurt_by(turn, lambda: turn.strike_again("witch_bolt", "ogre-2")) == 7
    foe(turn).hp = 1
    later(turn)
    turn.strike_again("witch_bolt", None)
    assert active(turn) == []  # it fell


def test_a_witch_bolt_that_misses_holds_nobody():
    turn = caster("wizard", "witch_bolt", rolls=(2,))
    turn.cast("witch_bolt", 1, "ogre-1")
    # By the rules of 2024 it goes on after a miss, by those of 2014 it does not.
    assert active(turn) == []


def test_lightning_strikes_two_and_not_everybody():
    turn = caster("druid", enemies=("ogre",) * 3, rolls=(1, 5, 5, 5, 1))
    before = [e.hp for e in turn.state.encounter.enemies]
    turn.cast("call_lightning", 3, "ogre-2")
    lost = [b - e.hp for b, e in zip(before, turn.state.encounter.enemies, strict=True)]
    assert lost == [15, 15, 0]  # the chosen one and one beside it


def test_a_vampiric_touch_heals_half():
    turn = caster("wizard", "vampiric_touch", rolls=(15, 4, 4, 4))
    turn.actor.hp = 1
    turn.cast("vampiric_touch", 3, "ogre-1")
    assert turn.actor.hp == 7
    later(turn, 2)
    turn.strike_again("vampiric_touch", "ogre-1")
    assert turn.actor.hp == 7  # a miss


def test_a_touch_draws_an_archer_into_the_fight():
    turn = caster("wizard", "vampiric_touch", enemies=("scout",))
    foe(turn).engaged = False
    turn.cast("vampiric_touch", 3, "scout-1")
    assert foe(turn).engaged


def test_a_flame_blade_is_drawn_first_and_strikes_in_the_same_turn():
    turn = caster("druid")
    turn.cast("flame_blade", 2, None)
    assert foe(turn).hp == foe(turn).max_hp and turn.state.encounter.bonus_used
    turn.action_used, turn.rng = False, ScriptedRng(15, 3, 3, 3)
    assert hurt_by(turn, lambda: turn.strike_again("flame_blade", "ogre-1")) == 9


def test_lost_concentration_ends_it():
    turn = caster("druid")
    turn.cast("moonbeam", 2, "ogre-1")
    turn.rng = ScriptedRng(1)
    turn.test_concentration(turn.actor, 30)
    assert active(turn) == []
    later(turn)
    refused(turn, "no such spell at work", lambda: turn.strike_again("moonbeam", "ogre-1"))


def test_a_new_spell_ends_the_old_one():
    turn = caster("druid")
    turn.cast("moonbeam", 2, "ogre-1")
    later(turn)
    turn.cast("flaming_sphere", 2, "ogre-1")
    assert active(turn) == ["flaming_sphere"]


def test_a_spell_is_over_after_ten_rounds():
    turn = caster("druid")
    turn.cast("moonbeam", 2, "ogre-1")
    for _ in range(10):
        turn.count_round("c1")
    assert active(turn) == []


def test_it_cannot_strike_who_is_out_of_sight_and_shows_who_hides():
    turn = caster("cleric", enemies=("ogre", "goblin"))
    turn.cast("spiritual_weapon", 2, "ogre-1")
    later(turn)
    foe(turn, 1).hidden = 15
    refused(turn, "out of sight",
            lambda: turn.strike_again("spiritual_weapon", foe(turn, 1).id, quick=True))
    turn.actor.effects = {"hidden": "yes"}
    turn.strike_again("spiritual_weapon", "ogre-1", quick=True)
    assert "hidden" not in turn.actor.effects


def test_the_last_enemy_may_fall_to_it():
    turn = caster("cleric")
    turn.cast("spiritual_weapon", 2, "ogre-1")
    later(turn, 20)
    foe(turn).hp = 1
    turn.strike_again("spiritual_weapon", "ogre-1", quick=True)
    turn.end_if_won()
    assert not turn.state.encounter.enemies and active(turn) == []


def test_it_is_an_action_like_any_other():
    turn = caster("druid")
    turn.cast("moonbeam", 2, "ogre-1")
    later(turn)
    turn.resolve_intent(Intent(type="again", spell="moonbeam", target_id="ogre-1"))
    assert turn.action_used and "strikes again with Moonbeam" in log(turn)


def test_metamagic_finds_nothing_to_change_in_a_spell_that_waits():
    turn = caster("sorcerer", "spirit_guardians", "moonbeam", enemies=("ogre", "ogre"))
    turn.actor.features = {"metamagic": ["empowered", "heightened", "twinned"]}
    refused(turn, "no damage dice",
            lambda: turn.cast("spirit_guardians", 3, None, metamagic="empowered"))
    refused(turn, "no saving throw",
            lambda: turn.cast("spirit_guardians", 3, None, metamagic="heightened"))
    refused(turn, "cannot be twinned",
            lambda: turn.cast("moonbeam", 3, "ogre-1", metamagic="twinned"))


# --- by themselves ------------------------------------------------------------------

def guarded(*enemies, **kwargs):
    turn = caster("cleric", enemies=enemies, **kwargs)
    turn.cast("spirit_guardians", 3, None)
    return turn


def test_guardian_spirits_wait_for_whoever_comes_close():
    turn = guarded("ogre", "scout")
    assert [e.hp for e in turn.state.encounter.enemies] == [
        e.max_hp for e in turn.state.encounter.enemies]
    foe(turn, 1).engaged = False  # an archer keeps its distance
    turn.rng = ScriptedRng(1, 5, 5, 5)
    assert hurt_by(turn, lambda: turn.face_guardians(foe(turn))) == 15
    assert hurt_by(turn, lambda: turn.face_guardians(foe(turn, 1)), 1) == 0
    foe(turn, 1).engaged = True
    turn.rng = ScriptedRng(20, 5, 5, 5)
    assert hurt_by(turn, lambda: turn.face_guardians(foe(turn, 1)), 1) == 7


def test_two_clerics_do_not_double_the_spirits():
    turn = guarded("ogre")
    turn.state.spells = [*turn.state.spells, turn.state.spells[0].model_copy(
        update={"caster_id": "c2"})]
    turn.rng = ScriptedRng(1, fallback=5)
    assert hurt_by(turn, lambda: turn.face_guardians(foe(turn))) == 15


def test_the_spirits_strike_as_the_creatures_turn_begins_and_may_kill():
    turn = guarded("ogre", "goblin")
    foe(turn, 1).hp = 1
    combat.end_turn(turn)
    assert foe(turn, 1).hp == 0
    assert "Goblin 1 attacks" not in log(turn)
    assert "Spirit Guardians: Ogre 1 wis save" in log(turn)


def test_a_priests_own_guardians_strike_once_as_before():
    assert SPELLS["spirit_guardians"].kind == "save" and SPELLS["spirit_guardians"].area


def test_spikes_hurt_each_creature_that_closes_in_once():
    turn = caster("druid", enemies=("brown-bear",))
    foe(turn).engaged = False
    turn.cast("spike_growth", 2, None)
    turn.rng = ScriptedRng(fallback=3)
    assert hurt_by(turn, lambda: turn.enemy_attack("brown-bear-1", "c1")) == 12
    again(turn)
    assert hurt_by(turn, lambda: turn.enemy_attack("brown-bear-1", "c1")) == 0


def test_spikes_may_stop_a_creature_before_it_strikes():
    turn = caster("druid", enemies=("wolf",))
    foe(turn).engaged, foe(turn).hp = False, 2
    turn.cast("spike_growth", 2, None)
    turn.log.clear()
    turn.enemy_attack("wolf-1", "c1")
    assert foe(turn).hp == 0 and "attacks" not in log(turn)


def test_spikes_come_too_late_for_a_melee():
    turn = caster("druid", enemies=("ogre",))
    slots = turn.actor.spell_slots["2"].used
    refused(turn, "too late", lambda: turn.cast("spike_growth", 2, None))
    assert turn.actor.spell_slots["2"].used == slots


# --- through the API, and in the story ------------------------------------------------

def test_striking_again_over_the_wire(client, fake):
    response = client.post("/api/session/new", json={"title": "Crypt", "player_name": "Host"})
    host = Seat(client, response.json())
    chosen = auto_choices("cleric", level=3, background="noble")
    chosen["spells"] = [*chosen["spells"][:-1], "spiritual_weapon"]
    host.make_character("cleric", level=3, **{k: v for k, v in chosen.items() if k not in ("class_name", "level")})
    fake.script = [spawn("ogre"), Step(text="An ogre appears.")]
    host.act()
    quick = "/api/character/spells/quick"
    enemy = host.state()["encounter"]["enemies"][0]["id"]
    none = host.call("POST", quick, json={
        "spell": "spiritual_weapon", "target_id": enemy, "again": True})
    assert none.status_code == 422 and "no such spell" in none.json()["detail"]
    cast = host.call("POST", quick, json={
        "spell": "spiritual_weapon", "slot_level": 2, "target_id": enemy})
    assert cast.status_code == 200, cast.text
    shown = cast.json()["spells"][0]
    assert (shown["again"], shown["ready"], shown["bound"]) == ("bonus", False, False)
    assert cast.json()["encounter"]["bonus_used"]


def test_the_story_keeps_its_numbers_to_itself():
    turn = guarded("ogre")
    turn.face_guardians(foe(turn))
    turn.cast("spiritual_weapon", 2, "ogre-1") if not turn.action_used else None
    told = prose.tell(turn.log)
    assert not any(c.isdigit() for c in told.replace("Ogre 1", "")), told
