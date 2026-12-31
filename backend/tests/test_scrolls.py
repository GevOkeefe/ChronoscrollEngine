"""Spell scrolls: who can read them, what they cast, and what is found."""

import pytest

from app.game import magic
from app.game.prose import tell
from app.game.repository import character_view
from app.rules import gear, items
from app.rules.character import RuleError
from app.rules.spells import SPELLS
from tests.conftest import ScriptedRng
from tests.test_gear import carry
from tests.test_magic import log
from tests.test_rules import context, hero
from tests.test_wearing import ready


def scroll(spell, class_name="wizard", **kwargs):
    return ready(f"Spell Scroll ({spell})", class_name=class_name, **kwargs)


def read(turn, *rolls, target=None, fallback=10, quick=False):
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    return turn.use_item(turn.actor.items[0].name, target, quick=quick)


@pytest.mark.parametrize("name", [
    "Spell Scroll (Fireball)", "Scroll of Fireball", "spell scroll of fireball",
])
def test_a_scroll_is_known_by_its_spell(name):
    stock = items.stock(name)
    assert stock.name == "Spell Scroll (Fireball)"
    assert items.magic_rarity(name) == "uncommon"
    assert "DC 15, +7" in gear.works(stock.name)
    assert items.description(stock.name).startswith("Fireball:")


def test_scrolls_of_unknown_things_are_ordinary():
    assert items.scroll_spell("Scroll of the Old King") is None
    assert not gear.look_up("Scroll of the Old King").scroll


@pytest.mark.parametrize("name, level", [
    ("Spell Scroll (Cantrip)", 0), ("Spell Scroll (1st)", 1), ("Spell Scroll (2nd)", 2),
    ("Spell Scroll (3rd)", 3), ("Spell Scroll", 3),
])
def test_the_server_picks_the_spell(name, level):
    for pick in (lambda n: n, lambda n: (n + 1) // 2 if n > 4 else n):
        found = gear.concrete(items.magic_item(name), pick, lambda dice: 1)
        spell = items.scroll_spell(found.name)
        assert spell.level == level and not spell.reaction


def test_the_pools_hold_nothing_that_cannot_be_read():
    for level in range(4):
        for spell in items.scroll_pool(level):
            assert spell.classes and not hero(spell.classes[0]).scroll_blocker(
                hero().add_item(items.scroll_name(spell)))


def test_higher_scrolls_stay_as_they_are():
    found = gear.concrete(items.magic_item("Spell Scroll (5th)"), lambda n: n, lambda dice: 1)
    assert found.name == "Spell Scroll (5th)" and not gear.look_up(found.name).scroll


def test_reading_costs_the_scroll_and_no_slot():
    turn = scroll("Fireball")
    slots = {k: p.used for k, p in turn.actor.spell_slots.items()}
    read(turn)
    assert not turn.actor.items and turn.action_used
    assert {k: p.used for k, p in turn.actor.spell_slots.items()} == slots
    assert "vs DC 15" in log(turn) and "to read the scroll" not in log(turn)


def test_an_attack_uses_the_scrolls_own_bonus():
    turn = scroll("Fire Bolt")
    read(turn, target=turn.state.encounter.enemies[0].id)
    assert "+5 = 15 vs AC" in log(turn).replace("+ 5", "+5")


@pytest.mark.parametrize("class_name, spell, why", [
    ("fighter", "Fireball", "not on the fighter"), ("cleric", "Fireball", "not on the cleric"),
    ("wizard", "Shield", "reaction"), ("wizard", "Find Familiar", "Companions"),
])
def test_what_cannot_be_read_is_kept(class_name, spell, why):
    turn = scroll(spell, class_name)
    with pytest.raises(RuleError, match=why):
        read(turn)
    assert turn.actor.items and not turn.action_used
    assert why in character_view(turn.actor)["items"][0]["cannot_read"]


def test_a_hard_scroll_needs_a_check():
    turn = scroll("Fireball", level=1)
    read(turn, 1)
    assert "vs DC 13" in log(turn) and "writing fades" in log(turn)
    assert not turn.actor.items and turn.action_used
    assert all(e.hp == e.max_hp for e in turn.state.encounter.enemies)
    assert "cannot make out the script" in tell(turn.log)

    turn = scroll("Fireball", level=1)
    read(turn, 19)
    assert turn.state.encounter.enemies[0].hp < turn.state.encounter.enemies[0].max_hp
    assert "Fireball from a scroll" in tell(turn.log)


def test_a_wrong_target_costs_nothing_and_rolls_nothing():
    turn = scroll("Hold Person", level=1)
    with pytest.raises(RuleError):
        read(turn, target=turn.state.encounter.enemies[0].id)  # an ogre is no humanoid
    assert turn.actor.items and not log(turn)


def test_a_failed_reading_leaves_the_old_concentration_alone():
    turn = ready("Spell Scroll (Haste)", class_name="wizard", level=1)
    turn.actor.spells = [*turn.actor.spells, "resistance", "blur"]
    turn.state.spells = [magic.ActiveSpell(spell="blur", caster_id="c1", targets=["c1"])]
    read(turn, 1)
    assert [s.spell for s in turn.state.spells] == ["blur"]


def test_a_lasting_spell_needs_concentration():
    turn = scroll("Haste")
    read(turn)
    assert magic.concentration_of(turn.state, "c1").spell == "haste"


def test_a_quick_spell_leaves_the_action():
    turn = scroll("Shield of Faith", "cleric")
    read(turn, quick=True)
    assert turn.state.encounter.bonus_used and turn.state.encounter.bonus_spell
    carry(turn.actor, "Spell Scroll (Shield of Faith)")
    turn.action_used = False
    with pytest.raises(RuleError, match="bonus action"):
        turn.use_item("Spell Scroll (Shield of Faith)", None, quick=True)


def test_a_story_spell_can_be_read_too():
    turn = scroll("Detect Magic", enemies=())
    read(turn)
    assert "plays out in the story" in log(turn) and not turn.actor.items


def test_one_of_a_stack_is_used():
    turn = scroll("Fireball")
    turn.actor.items[0].quantity = 3
    read(turn)
    assert turn.actor.items[0].quantity == 2


def test_a_dungeon_master_hands_out_a_real_scroll():
    turn = context(hero("wizard"))
    turn.grant_item("c1", "Scroll of Magic Missile", 1, "gear")
    turn.grant_item("c1", "Spell Scroll (1st)", 1, "gear")
    found = [i for i in turn.actor.items if i.gear.scroll]
    assert found[0].name == "Spell Scroll (Magic Missile)" and len(found) == 2
    assert SPELLS[found[1].gear.scroll].level == 1
    with pytest.raises(RuleError, match="too powerful"):
        turn.grant_item("c1", "Spell Scroll (5th)", 1, "gear")
