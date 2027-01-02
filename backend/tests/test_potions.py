"""Potions and oils that change the dice, and how they end."""

import pytest

from app.game import magic
from app.game.repository import tidy
from app.rules import gear, items, potions
from app.rules.character import RuleError
from app.rules.items import HEALING_POTIONS, MAGIC_ITEMS
from app.rules.progression import level_up
from app.rules.spell_effects import EFFECTS
from tests.conftest import ScriptedRng
from tests.test_enemy_magic import fight
from tests.test_gear import carry
from tests.test_magic import again, log
from tests.test_rules import context, hero
from tests.test_wearing import ready, struck

STORY = {
    "oil of etherealness", "oil of slipperiness", "philter of love", "potion of animal friendship",
    "potion of clairvoyance", "potion of climbing", "potion of diminution",
    "potion of gaseous form", "potion of mind reading", "potion of water breathing",
}
FAMILIES = {"potion of giant strength", "potion of resistance"}


def drunk(name, enemies=("ogre",), target=None, **kwargs):
    turn = ready(name, enemies=enemies, **kwargs)
    turn.use_item(name, target)
    return again(turn)


def test_every_potion_works_or_is_left_to_the_story_on_purpose():
    known = {
        name for name, record in MAGIC_ITEMS.items()
        if record["equipment_category"]["index"] == "potion"
    }
    healing = {name.lower() for name in HEALING_POTIONS}
    assert known == set(potions.POTIONS) | STORY | FAMILIES | healing
    for name, potion in potions.POTIONS.items():
        assert potion.effect or potion.poison
        if potion.effect:
            assert not potion.effect.concentration
            assert (potion.key in EFFECTS) == (
                name.split()[-1] in ("heroism", "speed", "invisibility", "flying"))
        assert gear.works(name, "potion") and "story" not in gear.works(name, "potion")


def test_the_strength_of_each_giant_is_the_books():
    for name, potion in potions.POTIONS.items():
        if potion.effect and potion.effect.strength:
            assert f"changes to {potion.effect.strength}" in " ".join(MAGIC_ITEMS[name]["desc"])


@pytest.mark.parametrize("family", sorted(FAMILIES))
def test_a_family_is_settled_with_dice(family):
    found = gear.concrete(items.magic_item(family), lambda n: n, lambda dice: 1)
    assert found.name.lower() in potions.POTIONS and found.item_type == "potion"


def test_giant_strength_counts_everywhere_and_leaves_with_the_potion():
    turn = drunk("Potion of Hill Giant Strength", str=14)
    actor = turn.actor
    assert actor.score("str") == 21 and actor.modifier("str") == 5 and not actor.items
    assert magic.view(turn.state)[0]["name"] == "Potion of Hill Giant Strength"
    assert "Potion of Hill Giant Strength on " in magic.told(turn.state)[0]
    turn.end_lasting("hour")
    assert actor.score("str") == 14 and "strength" not in actor.effects


def test_giant_strength_outlasts_the_fight_and_a_reload():
    turn = drunk("Potion of Hill Giant Strength")
    for enemy in turn.state.encounter.enemies:
        enemy.hp = 0
    turn.end_if_won()
    state = type(turn.state).model_validate(turn.state.model_dump())
    tidy(state)
    assert state.characters["c1"].score("str") == 21


def test_a_level_up_uses_the_natural_score():
    turn = drunk("Potion of Fire Giant Strength", enemies=(), level=3, str=14)
    turn.actor.xp = 99999
    level_up(turn.actor, [], {"str": 2})
    assert turn.actor.abilities["str"] == 16 and turn.actor.score("str") == 25


def test_strength_that_would_not_help_is_refused_and_kept():
    turn = ready("Belt of Hill Giant Strength", "Potion of Hill Giant Strength",
                 "Potion of Cloud Giant Strength", enemies=())
    with pytest.raises(RuleError, match="already as strong"):
        turn.use_item("Potion of Hill Giant Strength", None)
    assert len(turn.actor.items) == 3 and not turn.action_used
    turn = again(turn)
    turn.use_item("Potion of Cloud Giant Strength", None)
    assert turn.actor.score("str") == 27


def test_a_stronger_potion_replaces_a_weaker_one():
    turn = drunk("Potion of Hill Giant Strength")
    carry(turn.actor, "Potion of Frost Giant Strength")
    turn.use_item("Potion of Frost Giant Strength", None)
    assert turn.actor.score("str") == 23 and len(turn.state.spells) == 1


def test_heroism_lends_hit_points_and_blesses():
    turn = drunk("Potion of Heroism")
    actor = turn.actor
    assert actor.temp_hp == 10
    turn.rng = ScriptedRng(10, 3)
    assert "3 potion of heroism" in turn.check(actor, "wis", save=True).breakdown
    turn.end_lasting("hour")
    assert actor.temp_hp == 0


def test_a_potion_and_its_spell_do_not_add_up():
    turn = fight("ogre", class_name="cleric", spells=("bless",))
    carry(turn.actor, "Potion of Heroism")
    turn.use_item("Potion of Heroism", None)
    turn = again(turn)
    turn.cast("bless", 1, None)
    assert len(turn.spells_on("c1")) == 1


def test_speed_is_haste_without_concentration_and_ends_with_the_fight():
    turn = ready("Potion of Speed")
    before = turn.armor_class(turn.actor)
    turn.use_item("Potion of Speed", None)
    assert turn.armor_class(turn.actor) == before + 2
    assert magic.concentration_of(turn.state, "c1") is None
    turn.end_lasting("minutes")
    assert not turn.state.spells


def test_speed_wears_off_after_ten_of_the_drinkers_turns():
    turn = drunk("Potion of Speed")
    for _ in range(10):
        assert turn.state.spells
        turn.count_round("c1")
    assert not turn.state.spells


def test_invisibility_ends_with_an_attack():
    turn = drunk("Potion of Invisibility")
    assert turn.under("c1", "hidden")
    turn.attack(turn.state.encounter.enemies[0].id, None)
    assert not turn.under("c1", "hidden") and "visible again" in log(turn)


def test_resistance_halves_one_kind():
    turn = drunk("Potion of Fire Resistance")
    assert turn.harm(turn.actor, [(10, "fire")])[1] == 5
    assert turn.harm(turn.actor, [(10, "cold")])[1] == 10


def test_growth_adds_damage_and_strength():
    turn = drunk("Potion of Growth")
    turn.rng = ScriptedRng(3, 17)
    assert turn.check(turn.actor, "athletics").natural == 17
    turn.rng = ScriptedRng(3, 17)
    assert turn.check(turn.actor, "str", save=True).natural == 17
    turn.rng = ScriptedRng(3, 17)
    assert turn.check(turn.actor, "stealth").natural == 3
    turn.rng = ScriptedRng(15, fallback=2)
    turn.attack(turn.state.encounter.enemies[0].id, None)
    assert "Potion of Growth: Ogre" in log(turn)


def test_oil_needs_a_quiet_minute():
    turn = ready("Oil of Sharpness")
    with pytest.raises(RuleError, match="takes a minute"):
        turn.use_item("Oil of Sharpness", None)
    assert turn.actor.items
    turn = drunk("Oil of Sharpness", enemies=())
    assert turn.weapon_bonus(turn.actor) == 3


def test_poison_hurts_and_a_save_ends_the_sickness():
    turn = ready("Potion of Poison")
    turn.rng = ScriptedRng(4, 4, 4, 1, fallback=1)
    before = turn.actor.hp
    turn.use_item("Potion of Poison", None)
    assert before - turn.actor.hp == 12 and "poisoned" in turn.actor.conditions
    assert turn.state.encounter.afflictions[0].dc == 13
    turn.end_afflictions("hour")
    assert "poisoned" not in turn.actor.conditions


def test_nobody_poisons_a_friend_or_revives_the_dead_with_potions():
    turn = context(hero())
    turn.state.characters["c2"] = friend = hero(character_id="c2")
    carry(turn.actor, "Potion of Poison")
    carry(turn.actor, "Potion of Speed")
    with pytest.raises(RuleError, match="will not poison"):
        turn.use_item("Potion of Poison", "c2")
    friend.hp, friend.death_failures = 0, 3
    turn = again(turn)
    with pytest.raises(RuleError, match="beyond the help"):
        turn.use_item("Potion of Speed", "c2")


def test_a_potion_can_be_given_to_an_ally():
    turn = context(hero())
    turn.state.characters["c2"] = hero(character_id="c2")
    carry(turn.actor, "Potion of Cold Resistance")
    turn.use_item("Potion of Cold Resistance", "c2")
    assert turn.under("c2", "resists") and not turn.under("c1", "resists")
    del turn.state.characters["c1"]  # the giver leaves; the potion stays with the drinker
    magic.tidy(turn.state)
    assert turn.state.spells


def test_other_potions_still_play_out_in_the_story():
    turn = drunk("Potion of Climbing")
    assert not turn.actor.items and not turn.state.spells


def test_a_blow_is_softened_by_the_right_potion():
    plain, warded = ready(), drunk("Potion of Fire Resistance")
    assert struck(plain, 19, 4, 4) == struck(warded, 19, 4, 4)
