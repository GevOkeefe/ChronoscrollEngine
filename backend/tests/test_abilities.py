"""Class resources, the abilities that spend them, and the figures on the sheet."""

import pytest

from app.game import abilities, combat
from app.game.engine import Intent
from app.rules.character import RuleError, SlotPool
from app.rules.data import CLASSES
from app.rules.resources import ABILITIES, RESOURCES, maximum, remaining, resource_view
from app.rules.sheet import sheet_figures
from tests.conftest import ScriptedRng
from tests.test_game import client, fake, host_game  # noqa: F401 (fixtures)
from tests.test_rules import context, hero


def _fight(character, enemy="ogre", rolls=()):
    turn = context(character)
    turn.spawn_enemy(enemy)
    turn.state.encounter.enemies[-1].engaged = True
    combat.sync(turn)
    turn.rng = ScriptedRng(*rolls, fallback=15)
    return turn


def test_every_ability_spends_a_known_resource():
    # A few cost nothing but the bonus action.
    assert {a.resource for a in ABILITIES.values()} == {
        "", *(key for key, r in RESOURCES.items() if not r.invocation)}
    assert {r.class_name for r in RESOURCES.values()} <= set(CLASSES)


@pytest.mark.parametrize(("class_name", "level", "key", "count"), [
    ("barbarian", 1, "rage", 2), ("barbarian", 3, "rage", 3),
    ("monk", 1, "ki", 0), ("monk", 4, "ki", 4), ("paladin", 3, "lay_on_hands", 15),
    ("sorcerer", 5, "sorcery", 5), ("fighter", 1, "action_surge", 0),
])
def test_resources_follow_the_class_tables(class_name, level, key, count):
    assert maximum(hero(class_name, level=level), key) == count


def test_rage_adds_damage_halves_wounds_and_ends_with_the_fight():
    barbarian = hero("barbarian")
    barbarian.hp = barbarian.max_hp = 100
    barbarian.armor_class = 5
    turn = _fight(barbarian)
    plain = sheet_figures(turn.actor)["attacks"][0]["damage"]
    assert abilities.use(turn, "rage") is False
    assert sheet_figures(turn.actor)["attacks"][0]["damage"] != plain
    turn.enemy_turn("ogre-1", "c1")
    assert turn.actor.hp == 90  # an ogre's 20 damage, halved
    turn.end_encounter("over")
    assert turn.actor.effects == {} and remaining(turn.actor, "rage") == 1


def test_one_bonus_action_a_turn_and_uses_run_out():
    turn = _fight(hero("monk", level=2))
    abilities.use(turn, "patient_defense")
    with pytest.raises(RuleError, match="bonus action"):
        abilities.use(turn, "flurry", "ogre-1")
    turn.state.encounter.bonus_used = False
    abilities.use(turn, "flurry", "ogre-1")
    assert not turn.action_used and remaining(turn.actor, "ki") == 0
    turn.state.encounter.bonus_used = False
    with pytest.raises(RuleError, match="Not enough"):
        abilities.use(turn, "patient_defense")


def test_a_short_rest_returns_ki_but_not_rage():
    monk, barbarian = hero("monk", level=2), hero("barbarian")
    monk.resources_used, barbarian.resources_used = {"ki": 2}, {"rage": 2}
    monk.short_rest()
    barbarian.short_rest()
    assert remaining(monk, "ki") == 2 and remaining(barbarian, "rage") == 0
    barbarian.long_rest()
    assert remaining(barbarian, "rage") == 2


def test_second_wind_and_lay_on_hands_heal():
    fighter = hero()
    fighter.hp = 1
    turn = context(fighter, 6)
    abilities.use(turn, "second_wind")
    assert turn.actor.hp == min(turn.actor.max_hp, 1 + 7)
    paladin = hero("paladin", level=2)
    paladin.hp = 1
    turn = context(paladin)
    assert abilities.use(turn, "lay_on_hands", "c1", amount=4) is True
    assert turn.actor.hp == 5 and remaining(turn.actor, "lay_on_hands") == 6
    with pytest.raises(RuleError, match="Not enough"):
        abilities.use(turn, "lay_on_hands", "c1", amount=7)


def test_sorcery_points_and_slots_convert():
    sorcerer = hero("sorcerer", level=3)
    sorcerer.spell_slots = {"1": SlotPool(max=4, used=1)}
    turn = context(sorcerer)
    abilities.use(turn, "create_slot", slot=1)
    assert turn.actor.spell_slots["1"].used == 0
    assert remaining(turn.actor, "sorcery") == 1
    abilities.use(turn, "convert_slot", slot=1)
    assert remaining(turn.actor, "sorcery") == 2
    assert turn.actor.spell_slots["1"].used == 1


def test_arcane_recovery_returns_slots_within_its_budget():
    wizard = hero("wizard", level=3)
    wizard.spell_slots = {"1": SlotPool(max=4, used=3), "2": SlotPool(max=2, used=2)}
    turn = context(wizard)
    abilities.use(turn, "arcane_recovery")
    assert [p.used for p in turn.actor.spell_slots.values()] == [3, 1]


def test_inspiration_is_added_once():
    turn = context(hero("bard"))
    turn.state.characters["c2"] = hero(character_id="c2")
    abilities.use(turn, "inspire", "c2")
    friend = turn.state.characters["c2"]
    first = friend.check("athletics", rng=ScriptedRng(10, 4))
    assert "inspiration" in first.breakdown
    assert "inspiration" not in friend.check("athletics", rng=ScriptedRng(10)).breakdown


def test_divine_smite_spends_a_slot_on_a_hit():
    turn = _fight(hero("paladin", level=2), rolls=(19,))
    before = turn.actor.spell_slots["1"].used
    turn.resolve_intent(Intent(type="attack", target_id="ogre-1", smite=1))
    assert turn.actor.spell_slots["1"].used == before + 1
    assert any("Divine Smite" in line for line in turn.log)
    with pytest.raises(RuleError, match="cannot smite"):
        _fight(hero()).resolve_intent(
            Intent(type="attack", target_id="ogre-1", smite=1)
        )


def test_turned_undead_lose_their_turn():
    turn = _fight(hero("cleric", level=2), "skeleton", rolls=(1,))
    abilities.use(turn, "turn_undead")
    hp = turn.actor.hp
    turn.log.clear()
    turn.enemy_turn("skeleton-1", "c1")
    assert turn.actor.hp == hp and "does nothing" in turn.log[-1]


def test_others_cannot_use_a_class_ability():
    with pytest.raises(RuleError, match="no such ability"):
        abilities.use(context(hero()), "rage")


def test_the_sheet_lists_resources_and_figures():
    assert resource_view(hero("barbarian"))[0]["name"] == "Rage"
    figures = sheet_figures(hero("wizard", level=3))
    assert figures["spellcasting"]["ability"] == "int" and figures["speed"] == 30
    assert figures["attacks"][-1]["name"] == "Unarmed strike"


def test_an_ability_is_used_through_the_api_without_the_dm(client, fake):
    host = host_game(client)
    character = host.character()
    assert character["resources"][0]["key"] == "second_wind"
    assert character["attacks"] and character["proficiencies"]["saves"]
    body = {"ability": "second_wind"}
    used = host.call("POST", "/api/character/abilities", json=body)
    assert used.status_code == 200, used.text
    assert used.json()["characters"][0]["resources"][0]["left"] == 0
    assert "second wind" in used.json()["turns"][-1]["narrative"] and fake.prompts == []
    assert host.call("POST", "/api/character/abilities", json=body).status_code == 422
