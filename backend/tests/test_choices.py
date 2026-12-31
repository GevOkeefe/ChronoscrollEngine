"""Spells whose caster chooses the effect, and the ones that came with them."""

import pytest

from app.game import combat, magic
from app.game.dm import DMContext, build_prompt, execute_tool
from app.game.engine import Intent
from app.game.repository import tidy
from app.llm.base import ToolCall
from app.rules import casting
from app.rules.character import RuleError
from app.rules.monsters import ALL_MONSTERS
from app.rules.spell_effects import CHOICES
from app.rules.spells import SPELLS
from tests.conftest import ScriptedRng
from tests.test_enemy_magic import acts, foe
from tests.test_gear import carry
from tests.test_magic import again, caster, log
from tests.test_rules import item


def cast(spell, choice="", target="c1", slot=0, enemies=("ogre",), allies=0, fallback=1):
    turn = caster("wizard", spell, enemies=enemies, allies=allies)
    turn.actor.max_hp = turn.actor.hp = 60
    turn.rng = ScriptedRng(fallback=fallback)
    turn.cast(spell, slot, target, choice)
    return again(turn)


def test_the_catalog_lists_every_choice():
    for spell, options in CHOICES.items():
        listed = SPELLS[spell].choices
        assert [c["key"] for c in listed] == list(options)
        assert all(c["label"] and c["effect"] and c["aim"] in ("ally", "enemy") for c in listed)
    assert not SPELLS["bless"].choices


@pytest.mark.parametrize("words, key", [
    ("bull", "bull"), ("Bull's Strength", "bull"), ("strength", "bull"), ("Dexterity", "cat"),
])
def test_a_choice_may_be_named_in_other_words(words, key):
    assert magic.choose("enhance_ability", words)[0] == key


@pytest.mark.parametrize("wrong", ["", "s", "dragon", "a"])
def test_without_a_clear_choice_nothing_is_spent(wrong):
    turn = caster("cleric", "enhance_ability")
    with pytest.raises(RuleError, match="Choose the effect of Enhance Ability: bear"):
        turn.cast("enhance_ability", 2, "c1", wrong)
    assert turn.actor.spell_slots["2"].used == 0 and not turn.action_used


@pytest.mark.parametrize("choice, ability, skill", [
    ("bear", "con", "con"), ("bull", "str", "athletics"), ("cat", "dex", "stealth"),
    ("eagle", "cha", "persuasion"), ("fox", "int", "arcana"), ("owl", "wis", "perception"),
])
def test_enhance_ability_helps_checks_but_not_saves(choice, ability, skill):
    turn = cast("enhance_ability", choice)
    turn.actor.items = []  # no noisy armor
    other = "wis" if ability != "wis" else "str"
    for name, save, helped in ((skill, False, True), (ability, True, False), (other, False, False)):
        turn.rng = ScriptedRng(4, 17, fallback=1)
        assert (turn.check(turn.actor, name, save=save).natural == 17) == helped, name


def test_bears_endurance_lends_hit_points_until_it_ends():
    turn = cast("enhance_ability", "bear", fallback=4)
    assert turn.actor.temp_hp == 8
    turn.stop_concentrating()
    assert turn.actor.temp_hp == 0


def test_cats_grace_helps_initiative():
    turn = cast("enhance_ability", "cat", enemies=())
    turn.rng = ScriptedRng(3, 18)
    assert combat._roll_character(turn, turn.actor, False).initiative >= 18


def test_a_higher_slot_reaches_one_more():
    turn = cast("enhance_ability", "owl", target="c2", slot=3, allies=2)
    assert turn.state.spells[0].targets == ["c2", "c1"]


def test_enlarge_adds_to_weapon_hits_and_not_twice():
    turn = cast("enlarge_reduce", "enlarge", fallback=20)
    turn.actor.items = [item("longsword")]
    carry(turn.actor, "Potion of Growth")
    turn.use_item("Potion of Growth", None)
    again(turn, 15, fallback=3)
    turn.attack("ogre-1", None)
    assert log(turn).count("takes 3 damage") == 1
    turn.rng = ScriptedRng(2, 19)
    assert turn.check(turn.actor, "str", save=True).natural == 19


def test_reduce_weakens_an_enemy():
    turn = cast("enlarge_reduce", "reduce", target="ogre-1")
    ogre = foe(turn)
    assert turn.state.spells[0].targets == [ogre.id]
    before = turn.actor.hp
    acts(turn, 19, 1, 1, 4, 20)  # 2d8+4 = 6, less 4; the caster keeps hold of the spell
    assert before - turn.actor.hp == 2 and "4 less damage" in log(turn)
    turn.rng = ScriptedRng(18, 3)
    assert not turn.enemy_save(ogre, "str", 15)[0]
    turn.rng = ScriptedRng(18, 3)
    assert turn.enemy_save(ogre, "con", 15)[0]


def test_reduced_damage_is_at_least_one():
    turn = cast("enlarge_reduce", "reduce", target="rat-1", enemies=("rat",))
    before = turn.actor.hp
    acts(turn, 19, 4)
    assert before - turn.actor.hp == 1


def test_each_choice_has_its_own_targets():
    turn = caster("wizard", "enlarge_reduce")
    with pytest.raises(RuleError):
        turn.cast("enlarge_reduce", 2, "ogre-1", "enlarge")
    with pytest.raises(RuleError):
        turn.cast("enlarge_reduce", 2, "c1", "reduce")
    assert turn.actor.spell_slots["2"].used == 0


def test_an_enemy_that_saves_is_not_reduced():
    turn = cast("enlarge_reduce", "reduce", target="ogre-1", fallback=20)
    assert not turn.state.spells


def test_only_the_harmful_choice_ends_sanctuary():
    for choice, target, left in (("enlarge", "c1", True), ("reduce", "ogre-1", False)):
        turn = caster("wizard", "enlarge_reduce", "sanctuary")
        turn.cast("sanctuary", 1, "c1")
        again(turn).cast("enlarge_reduce", 2, target, choice)
        assert any(s.spell == "sanctuary" for s in turn.state.spells) == left


def test_protection_from_energy_halves_one_kind():
    turn = cast("protection_from_energy", "fire")
    assert turn.harm(turn.actor, [(10, "fire")])[1] == 5
    assert turn.harm(turn.actor, [(10, "cold")])[1] == 10


def test_a_curse_weakens_one_save():
    turn = cast("bestow_curse", "dex", target="ogre-1")
    ogre = foe(turn)
    turn.rng = ScriptedRng(18, 2)
    assert not turn.enemy_save(ogre, "dex", 12)[0]
    turn.rng = ScriptedRng(18, 2)
    assert turn.enemy_save(ogre, "wis", 12)[0]


def test_a_curse_spoils_attacks_on_the_caster_only():
    turn = cast("bestow_curse", "attacks", target="ogre-1", allies=1)
    assert turn.enemy_attack_mode(foe(turn), "c1") == "disadvantage"
    assert turn.enemy_attack_mode(foe(turn), "c2") == "none"


def test_a_curse_wastes_turns():
    turn = cast("bestow_curse", "turns", target="ogre-1")
    assert turn.state.spells
    before = turn.actor.hp
    acts(turn, 1)
    assert "falters under the curse" in log(turn) and turn.actor.hp == before
    acts(turn, 20, 19)
    assert turn.actor.hp < before
    assert not cast("bestow_curse", "turns", target="ogre-1", fallback=20).state.spells


def test_a_curse_adds_harm_to_every_hit_and_harmful_spell_and_stays_put():
    turn = cast("bestow_curse", "harm", target="ogre-1", enemies=("ogre", "ogre"))
    turn.actor.spells = [*turn.actor.spells, "fire_bolt", "magic_missile", "fireball"]
    foe(turn).max_hp = foe(turn).hp = 500
    turn.actor.items = [item("dagger")]
    for act in (
        lambda: turn.attack("ogre-1", None), lambda: turn.cast("fire_bolt", 0, "ogre-1"),
        lambda: turn.cast("magic_missile", 1, "ogre-1"), lambda: turn.cast("fireball", 3, None),
    ):
        again(turn, 15)
        act()
        assert log(turn).count("Bestow Curse: ") == 1, log(turn)
    foe(turn).hp = 1
    again(turn, 15).attack("ogre-1", None)
    assert not turn.state.spells  # it does not pass to the other ogre


def test_protection_from_poison():
    turn = caster("cleric", "protection_from_poison")
    turn.actor.conditions = ["poisoned"]
    turn.cast("protection_from_poison", 2, "c1")
    assert turn.actor.conditions == [] and turn.hardy(turn.actor)
    assert turn.harm(turn.actor, [(10, "poison")])[1] == 5
    assert magic.concentration_of(turn.state, "c1") is None


def test_a_cloud_of_mist_is_hard_to_hurt_and_can_do_little():
    turn = cast("gaseous_form")
    actor = turn.actor
    assert turn.harm(actor, [(10, "slashing")])[1] == 5
    assert turn.harm(actor, [(10, "fire")], magical=True)[1] == 10
    turn.rng = ScriptedRng(3, 18)
    assert turn.check(actor, "dex", save=True).natural == 18
    carry(actor, "Potion of Healing")
    for act in (
        lambda: turn.attack("ogre-1", None), lambda: turn.cast("light", 0, None),
        lambda: turn.use_item("Potion of Healing", None),
    ):
        with pytest.raises(RuleError, match="cloud of mist"):
            act()
    turn.resolve_intent(Intent(type="check", skill="stealth"))
    assert not turn.can_react(actor)


def test_the_mist_ends_with_its_last_hit_point():
    turn = caster("wizard", "gaseous_form", allies=1)
    turn.cast("gaseous_form", 3, "c2")
    ally = turn.state.characters["c2"]
    ally.hp = 1
    acts(turn, 19, target="c2", fallback=8)
    assert ally.hp == 0 and not turn.state.spells
    turn.state.spells = [magic.ActiveSpell(spell="gaseous_form", caster_id="c1", targets=["c2"])]
    tidy(turn.state)
    assert not turn.state.spells


def test_a_scroll_offers_the_same_choice():
    turn = caster("wizard")
    carry(turn.actor, "Spell Scroll (Protection from Energy)")
    name = "Spell Scroll (Protection from Energy)"
    with pytest.raises(RuleError, match="Choose the effect"):
        turn.use_item(name, None)
    assert not turn.action_used and any(i.name == name for i in turn.actor.items)
    turn.resolve_intent(Intent(type="use_item", item=name, choice="cold"))
    assert turn.state.spells[0].choice == "cold"
    assert turn.harm(turn.actor, [(10, "cold")])[1] == 5


def test_two_different_enhancements_hold_side_by_side():
    turn = cast("enhance_ability", "bear", allies=1, fallback=5)
    turn.state.spells = [*turn.state.spells, magic.ActiveSpell(
        spell="enhance_ability", choice="owl", caster_id="c2", targets=["c1"])]
    assert turn.adept(turn.actor, "con") and turn.adept(turn.actor, "wis")
    turn.stop_concentrating()
    assert turn.actor.temp_hp == 0 and turn.adept(turn.actor, "wis")


def test_the_model_chooses_and_is_told_what_holds():
    turn = caster("cleric", "enhance_ability")
    ctx = DMContext(provider=None, model="", turn=turn, title="t")
    execute_tool(turn, ToolCall("1", "cast_spell", {
        "spell": "enhance_ability", "slot_level": 2, "target_id": "c1",
        "choice": "Owl's Wisdom"}))
    assert turn.state.spells[0].choice == "owl"
    assert "advantage on WIS checks" in build_prompt(ctx, "I look")


def test_an_older_save_has_no_choice():
    active = magic.ActiveSpell.model_validate({"spell": "bless", "caster_id": "c1"})
    assert active.choice == "" and magic.effect_of(active).tag == "blessed"


def test_creatures_do_not_choose():
    known = {k.spell for m in ALL_MONSTERS.values() if m.casting for k in m.casting.spells}
    assert not known & set(CHOICES) and not any(casting.castable(s) for s in CHOICES)


