"""What the app takes from the SRD reference data."""

import pytest

from app.game.dm import SYSTEM_PROMPT, DMContext, build_prompt
from app.game.engine import GameState, TurnContext
from app.game.repository import character_view
from app.rules import srd
from app.rules.catalog import rules_catalog
from app.rules.character import RuleError
from app.rules.dice import roll_dice
from app.rules.items import description
from app.rules.monsters import MONSTERS, find_monster
from app.rules.reference import reference_entry, reference_index
from app.rules.spells import SPELLS
from tests.conftest import ScriptedRng
from tests.test_rules import context, hero, item


@pytest.mark.parametrize(("key", "armor_class", "hp", "to_hit", "dice", "xp"), [
    ("goblin", 15, 7, 4, "1d6+2", 50),
    ("skeleton", 13, 13, 4, "1d6+2", 50),
    ("wolf", 13, 11, 4, "2d4+2", 50),
    ("bandit", 12, 11, 3, "1d6+1", 25),
    ("orc", 13, 15, 5, "1d12+3", 100),
    ("ogre", 11, 59, 6, "2d8+4", 450),
])
def test_the_first_monsters_keep_their_statistics(key, armor_class, hp, to_hit, dice, xp):
    monster = MONSTERS[key]
    attack, = monster.attacks
    assert (monster.armor_class, monster.hp, monster.xp) == (armor_class, hp, xp)
    assert (attack.to_hit, attack.damage[0][0]) == (to_hit, dice)


def test_every_monster_and_spell_can_be_rolled():
    assert len(MONSTERS) > 300
    for monster in MONSTERS.values():
        assert monster.attacks
        for attack in monster.attacks:
            for dice, _ in attack.damage:
                roll_dice(dice)
    for spell in SPELLS.values():
        if spell.kind in ("attack", "save", "auto", "heal"):
            roll_dice(spell.dice)
        if spell.kind == "save":
            assert spell.save_ability


@pytest.mark.parametrize("ref", ["brown-bear", "Brown Bear", "brown_bear"])
def test_a_monster_is_found_however_it_is_written(ref):
    assert find_monster(ref).key == "brown-bear"


def test_only_creatures_suited_to_the_party_can_appear():
    turn = context(hero())
    assert "Brown Bear" in turn.spawn_enemy("brown bear")
    with pytest.raises(RuleError, match="too strong"):
        turn.spawn_enemy("troll")
    with pytest.raises(RuleError, match="Unknown monster"):
        turn.spawn_enemy("gazebo")
    context(hero(level=5)).spawn_enemy("troll")


@pytest.mark.parametrize(("hp", "attacks"), [(200, 3), (1, 1)])
def test_multiattack_stops_when_the_target_drops(hp, attacks):
    character = hero(level=5)
    character.armor_class, character.hp, character.max_hp = 5, hp, 200
    turn = context(character)
    turn.spawn_enemy("troll")
    turn.enemy_attack("troll-1", character.id)
    assert len([line for line in turn.log if "attacks" in line]) == attacks


def test_a_skeleton_is_vulnerable_to_bludgeoning():
    character = hero()
    character.items = [item("mace")]
    turn = context(character, 15, 2)
    turn.spawn_enemy("skeleton")
    turn.attack("skeleton-1", "Mace")
    assert turn.enemy("skeleton-1").hp == 13 - (2 + 3) * 2
    assert "vulnerable to bludgeoning" in turn.log[-1]


def test_an_immune_creature_ignores_the_damage():
    turn = context(hero("wizard"), 18, 9)
    turn.spawn_enemy("skeleton")
    turn.cast("poison_spray", 0, "skeleton-1")
    assert turn.enemy("skeleton-1").hp == 13
    assert "immune to poison" in turn.log[-1]


def test_ordinary_weapons_can_still_wound_every_creature():
    werewolf = MONSTERS["werewolf-human"]
    assert werewolf.defence("slashing", magical=False) == "resistant"
    for monster in MONSTERS.values():
        assert any(
            monster.defence(kind, magical=False) != "immune"
            for kind in ("bludgeoning", "piercing", "slashing")
        )


def test_a_spell_from_the_data_can_be_cast():
    turn = context(hero("wizard", level=3), 18, 4, 4, 4, 4)
    turn.spawn_enemy("ogre")
    turn.cast("acid_arrow", 2, "ogre-1")
    assert turn.enemy("ogre-1").hp == 59 - 16


def test_granted_equipment_has_real_statistics():
    character = hero()
    turn = context(character)
    turn.grant_item(character.id, "chain mail", 1, "gear")
    turn.wear("chain mail", True)
    assert turn.state.characters[character.id].armor_class >= 16
    turn.grant_item(character.id, "Potion of Greater Healing", 1, "potion")
    owner = turn.state.characters[character.id]
    assert owner.find_item("Potion of Greater Healing").properties == {"healing": "4d4+4"}


def test_descriptions_reach_the_sheet_but_not_the_model():
    character = hero()
    character.add_item("Bag of Holding")
    described = {i["name"]: i["description"] for i in character_view(character)["items"]}
    assert "Wondrous item" in described["Bag of Holding"]
    assert "damage" in described["Longsword"]

    dm = DMContext(provider=None, model="", turn=context(character), title="t")
    prompt = build_prompt(dm, "I look around")
    assert "Wondrous item" not in prompt
    # The prompt names a handful of creatures, not all of them.
    assert "challenge rating 2" in prompt and "tarrasque" not in prompt + SYSTEM_PROMPT


def test_the_catalog_describes_skills_conditions_and_spells():
    catalog = rules_catalog()
    assert set(catalog["skill_descriptions"]) == set(catalog["skills"])
    assert "unconscious" in catalog["condition_descriptions"]
    assert catalog["spells"]["fireball"]["description"]


def _pages():
    return {
        (section["key"], entry["key"]): reference_entry(section["key"], entry["key"])
        for section in reference_index() for entry in section["entries"]
    }


def test_the_data_holds_no_links():
    for path in srd.ROOT.glob("20*/*.json"):
        text = path.read_text(encoding="utf-8")
        assert not any(mark in text for mark in ('"url"', '"image"', "/api/")), path.name


def test_every_data_file_is_used():
    rules_catalog()
    _pages()
    assert srd.LOADED == set(srd.ROOT.glob("20*/*.json"))


def test_every_rulebook_page_reads_as_text():
    pages = _pages()
    assert len(pages) > 1300
    for where, page in pages.items():
        assert page["text"].strip(), where
        # No raw data structures may leak into the text.
        assert not any(mark in page["text"] for mark in ("{'", "['", "option_type")), where


@pytest.mark.parametrize("data_file", ["Features", "Traits", "Rule-Sections", "Subraces"])
def test_nested_records_appear_in_the_rulebook(data_file):
    everything = "\n".join(page["text"] for page in _pages().values())
    for record in srd.load(data_file):
        assert (srd.text(record) or record["name"]) in everything, record["name"]


def test_a_stat_block_says_how_often_an_action_can_be_used():
    page = reference_entry("monsters", "young-white-dragon")["text"]
    assert "Cold Breath (Recharge 5-6)" in page


def test_an_unknown_rulebook_page_is_nothing():
    assert reference_entry("monsters", "gazebo") is None
    assert reference_entry("../../etc", "passwd") is None


def test_the_sheet_gets_rulebook_text():
    catalog = rules_catalog()
    assert any(f["name"] == "Rage" for f in catalog["class_features"]["barbarian"])
    assert all(f["level"] <= 5 for f in catalog["class_features"]["wizard"])
    assert catalog["subclass_features"]["evoker"]
    assert any(t["name"] == "Darkvision" for t in catalog["race_traits"]["elf"])
    assert catalog["subrace_traits"]["hill_dwarf"]
    assert set(catalog["language_descriptions"]) == set(catalog["languages"])
    assert set(catalog["alignment_descriptions"]) == set(catalog["alignments"])


def test_item_descriptions_explain_what_the_data_says():
    assert "Contains:" in description("Explorer's Pack")
    longsword = description("Longsword")
    assert "Cost: 15 gp" in longsword and "Sap:" in longsword
    assert "Armor Class: 18" in description("Plate Armor")


def test_a_breath_weapon_catches_the_party_and_must_recharge():
    first, second = hero(level=5), hero(level=5, character_id="c2")
    for character in (first, second):
        character.hp = character.max_hp = 200
    state = GameState(characters={"c1": first, "c2": second})
    # Saves of 1 and 20 either side of ten d8 of damage.
    turn = TurnContext(state, "c1", ScriptedRng(*[4] * 10, 1, 20, fallback=1))
    turn.spawn_enemy("young white dragon")
    dragon = turn.state.encounter.enemies[0]
    turn.enemy_attack(dragon.id, "c1")
    assert [c.hp for c in turn.state.characters.values()] == [160, 180]
    assert "Cold Breath" in " ".join(turn.log)

    # A recharge roll of 1 fails, so it bites and claws instead.
    turn.log.clear()
    turn.enemy_turn(dragon.id, "c1")
    assert "Cold Breath" not in " ".join(turn.log)
    turn.log.clear()
    turn.rng = ScriptedRng(6, fallback=1)
    turn.enemy_turn(dragon.id, "c1")
    assert "Cold Breath" in " ".join(turn.log)


def test_the_model_is_told_what_the_creatures_are():
    turn = context(hero())
    turn.spawn_enemy("ogre")
    dm = DMContext(provider=None, model="", turn=turn, title="t")
    assert "Ogre is a large giant, chaotic evil" in build_prompt(dm, "I wait")


