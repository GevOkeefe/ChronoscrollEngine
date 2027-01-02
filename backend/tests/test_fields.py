"""Darkness, fog, daylight, blinking, and spells that change something at once."""

import pytest

from app.game import combat, light, rest
from app.game.engine import RestProposal
from app.game.state import ActiveSpell
from app.rules.data import MONSTERS
from app.rules.character import Item
from tests.conftest import ScriptedRng
from tests.test_magic import active, again, caster, log
from tests.test_rules import item
from tests.test_sustained import foe, refused


def in_field(key, *enemies, class_name="wizard", **kwargs):
    turn = caster(class_name, key, enemies=enemies or ("ogre",), **kwargs)
    turn.cast(key, 0, None)
    return again(turn)


def modes(turn):
    actor, enemy = turn.actor, foe(turn)
    return turn.attack_mode(enemy.id, actor), turn.enemy_attack_mode(enemy, actor.id)


# --- who sees whom --------------------------------------------------------------------

@pytest.mark.parametrize("key", ["darkness", "fog_cloud"])
def test_where_nobody_sees_nobody_gains(key):
    turn = in_field(key)
    assert modes(turn) == ("none", "none")
    foe(turn).invisible = True
    turn.actor.effects = {"hidden": "yes"}
    assert modes(turn) == ("none", "none")
    turn.state.spells = []
    assert turn.attack_mode("ogre-1", turn.actor) == "none"  # hidden, but so is the target
    foe(turn).invisible = False
    assert modes(turn) == ("advantage", "disadvantage")


def test_what_has_nothing_to_do_with_sight_still_counts():
    turn = in_field("darkness")
    foe(turn).reckless = True
    assert modes(turn)[0] == "advantage"
    turn.state.spells = [*turn.state.spells, ActiveSpell(
        spell="protection_from_evil", caster_id="c9", targets=["c1"])]
    assert modes(turn)[1] == "none"
    turn.spawn_enemy("ghast")
    assert turn.enemy_attack_mode(foe(turn, 1), "c1") == "disadvantage"


def test_devils_sight_is_worth_something_now():
    turn = in_field("darkness", class_name="warlock", allies=1)
    turn.actor.features = {"invocations": ["devils_sight"]}
    assert modes(turn) == ("advantage", "disadvantage")
    other = turn.state.characters["c2"]
    assert turn.attack_mode("ogre-1", other) == "none"
    turn.state.spells[0].spell = "fog_cloud"
    assert modes(turn) == ("none", "none")


def test_some_creatures_see_through_it():
    assert MONSTERS["imp"].pierces == {"dark"}  # Devil's Sight
    assert MONSTERS["giant-bat"].pierces == {"dark", "mist"}
    assert not MONSTERS["goblin"].pierces  # darkvision is not enough
    turn = in_field("darkness", "imp")
    assert modes(turn) == ("disadvantage", "advantage")


def test_daylight_ends_the_dark_magical_or_not():
    turn = caster("cleric", "daylight", "darkness")
    turn.state.encounter.light = "dark"
    turn.actor.race, turn.actor.spells = "human", ["daylight", "darkness"]
    turn.actor.items = []
    foe(turn).monster = "goblin"
    assert light.gloom(turn.state) and light.groping(turn.state) == ["Ada"]
    turn.cast("darkness", 2, None)
    again(turn).cast("daylight", 3, None)
    assert active(turn) == ["daylight"] and "Darkness ends" in log(turn)
    assert light.shining(turn.state) and not light.groping(turn.state)
    assert "Daylight" in light.told(turn.state) and light.view(turn.state)["daylight"]
    refused(again(turn), "stronger than magical darkness",
            lambda: turn.cast("darkness", 2, None))


def test_darkvision_helps_the_one_it_is_cast_on():
    turn = caster("wizard", "darkvision", allies=1, enemies=())
    turn.state.encounter.light = "dark"
    for character in turn.state.characters.values():
        character.race, character.items = "human", []
        character.spells = ["darkvision"]
    turn.cast("darkvision", 2, "c2")
    assert light.groping(turn.state) == ["Ada"]


# --- getting about ----------------------------------------------------------------------

def test_pass_without_trace_helps_every_sneak():
    turn = caster("druid", "pass_without_trace", enemies=(), allies=1)
    plain = turn.check(turn.actor, "stealth").total
    turn.cast("pass_without_trace", 2, None)
    for character in turn.state.characters.values():
        assert turn.check(character, "stealth").total >= plain + 10
    assert turn.check(turn.actor, "dex").total < plain + 10


def test_blinking_takes_someone_out_of_reach_for_a_round():
    turn = caster("wizard", "blink")
    turn.cast("blink", 3, None)
    turn.rng = ScriptedRng(11)
    turn.blink(turn.actor)
    assert turn.prey() == [] and turn.present() == []
    turn.actor.effects = {}
    turn.log.clear()
    turn.state.encounter.current = next(
        i for i, e in enumerate(turn.state.encounter.order) if e.id == "c1")
    turn.rng = ScriptedRng(10, fallback=10)  # stays this time
    combat.end_turn(turn)
    assert "attacks Ada" in log(turn) and turn.prey() == ["c1"]


def test_while_away_a_breath_passes_through():
    turn = caster("wizard", "blink", enemies=("hell-hound",), allies=1)
    turn.actor.effects = {"away": "yes"}
    turn._breathe(foe(turn), MONSTERS["hell-hound"].breath)
    assert turn.actor.hp == turn.actor.max_hp
    assert turn.state.characters["c2"].hp < turn.state.characters["c2"].max_hp


def test_misty_step_leaves_a_web_and_a_grip():
    turn = caster("wizard", "misty_step", enemies=("giant-spider",))
    enemy = foe(turn)
    turn.rng = ScriptedRng(19)
    enemy.engaged = False
    turn.throw_web(enemy, turn.actor, "none")
    assert "restrained" in turn.actor.conditions
    again(turn).cast("misty_step", 2, None)
    assert turn.actor.conditions == [] and turn.state.encounter.bonus_used
    assert turn.state.encounter.afflictions == []


def test_without_a_grip_it_is_a_matter_for_the_story():
    turn = caster("wizard", "misty_step")
    turn.cast("misty_step", 2, None)
    assert "plays out in the story" in log(turn)


def test_shillelagh_strikes_with_wisdom():
    turn = caster("druid", "shillelagh")
    turn.actor.items = [item("quarterstaff"), item("dagger")]
    turn.actor.abilities = {**turn.actor.abilities, "str": 8, "dex": 8, "wis": 18}
    from app.rules.blows import blow
    staff, knife = turn.actor.items
    before, other = blow(turn.actor, staff), blow(turn.actor, knife)
    turn.cast("shillelagh", 0, None)
    now = blow(turn.actor, staff)
    assert (now.dice, now.ability, now.modifier) == ("1d8", "wis", 4)
    assert now.to_hit == before.to_hit + 5 and blow(turn.actor, knife) == other
    turn.end_lasting("minutes")
    assert blow(turn.actor, staff) == before


def test_ten_berries_until_the_next_long_rest():
    turn = caster("druid", "goodberry", enemies=())
    turn.cast("goodberry", 1, None)
    berries = turn.actor.find_item("Goodberry")
    assert berries.quantity == 10
    turn.actor.hp = 1
    again(turn).use_item("Goodberry", None)
    assert turn.actor.hp == 2 and berries.quantity == 9
    turn.rng = ScriptedRng(fallback=20)
    rest.resolve_night(turn, RestProposal(kind="short", proposed_by="c1"))
    assert any(i.name == "Goodberry" for i in turn.actor.items)
    rest.resolve_night(turn, RestProposal(kind="long", proposed_by="c1"))
    assert not any(i.name == "Goodberry" for i in turn.actor.items)


def test_old_characters_may_hold_something_else_of_that_name():
    turn = caster("druid", "goodberry", enemies=())
    turn.actor.items = [Item(name="Goodberry", quantity=1, item_type="gear")]
    turn.cast("goodberry", 1, None)
    assert sum(i.quantity for i in turn.actor.items) == 11


# --- ending spells ------------------------------------------------------------------------

def under_spell(key, target, caster_id="mage-1", enemies=("mage",), **kwargs):
    turn = caster("wizard", "dispel_magic", enemies=enemies, **kwargs)
    turn.state.spells = [ActiveSpell(spell=key, caster_id=caster_id, targets=[target], dc=14)]
    return turn


def test_dispel_magic_strips_an_enemy():
    turn = under_spell("blur", "mage-1")
    assert turn.attack_mode("mage-1", turn.actor) == "disadvantage"
    turn.state.encounter.enemies[0].reacted = True  # no Counterspell
    turn.cast("dispel_magic", 3, "mage-1")
    assert active(turn) == [] and "Blur on Mage 1 ends" in log(turn)


def test_dispel_magic_frees_a_friend_and_spares_their_blessing():
    turn = caster("wizard", "dispel_magic", enemies=("mage",), allies=1)
    foe(turn).reacted = True
    friend = turn.state.characters["c2"]
    enemy, casting = foe(turn), MONSTERS["mage"].casting
    from app.rules.spell_effects import EFFECTS
    turn.state.spells = [
        ActiveSpell(spell="hold_person", caster_id="mage-1", targets=["c2"], dc=14),
        ActiveSpell(spell="bless", caster_id="c1", targets=["c2"]),
    ]
    turn._take_hold(enemy, "hold_person", EFFECTS["hold_person"], casting.dc, friend)
    assert "paralyzed" in friend.conditions
    turn.cast("dispel_magic", 3, "c2")
    assert friend.conditions == [] and active(turn) == ["bless"]


@pytest.mark.parametrize(("roll", "left"), [(2, ["greater_invisibility"]), (18, [])])
def test_stronger_magic_takes_a_check(roll, left):
    turn = under_spell("greater_invisibility", "mage-1")
    foe(turn).reacted = True
    turn.rng = ScriptedRng(roll)
    turn.cast("dispel_magic", 3, "mage-1")
    assert active(turn) == left and "vs DC 14" in log(turn)


def test_there_must_be_something_to_dispel():
    turn = caster("wizard", "dispel_magic")
    refused(turn, "No creature's spell", lambda: turn.cast("dispel_magic", 3, "ogre-1"))
    refused(turn, "No creature's spell", lambda: turn.cast("dispel_magic", 3, "c1"))
    turn.cast("dispel_magic", 3, None)
    assert "plays out in the story" in log(turn)


# --- a storm --------------------------------------------------------------------------------

def test_sleet_makes_casters_fall_and_lose_their_spell():
    turn = caster("druid", "sleet_storm", enemies=("priest",))
    turn.state.spells = [ActiveSpell(
        spell="bless", caster_id="priest-1", targets=["priest-1"])]
    foe(turn).reacted = True
    turn.rng = ScriptedRng(fallback=1)
    turn.cast("sleet_storm", 3, None)
    assert foe(turn).prone and active(turn) == ["sleet_storm"]
