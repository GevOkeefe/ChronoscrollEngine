import pytest

from app.game import combat
from app.game.encounter import resolve_departure
from app.game.engine import GameState, Intent, RestPlan, RestProposal, TurnContext
from app.game.rest import resolve_night
from app.rules.character import Item, RuleError, SlotPool, calculate_modifier
from app.rules.creation import Choices, create_character, roll_ability_set
from app.rules.data import CLASSES, SUBCLASSES
from app.rules.dice import DiceError, roll_d20, roll_dice
from app.rules.equipment import SHOP
from app.game.engine import LootItem
from app.rules.data import MONSTERS
from app.game.engine import Remains
from app.game.loot import CHANCE, carried, rarity_of, search, search_blocker, take
from app.rules import items
from app.rules.origins import BACKGROUNDS, FEATS, RACES
from app.rules.progression import can_level_up, level_up, level_up_choices, next_level_xp
from app.rules.spells import SPELLS
from tests.conftest import ScriptedRng, auto_choices

ABILITIES = {"str": 16, "dex": 14, "con": 14, "int": 16, "wis": 12, "cha": 8}
# What a Heartlander human adds, so that the final scores equal ABILITIES.
HUMAN_BONUS = {"str": 1, "dex": 1, "con": 1, "int": 1, "wis": 0, "cha": 1}


def item(key, quantity=1):
    stock = SHOP[key]
    return Item(name=stock.name, quantity=quantity, item_type=stock.item_type,
                properties=dict(stock.properties))


def hero(class_name="fighter", level=1, character_id="c1", **abilities):
    scores = {**ABILITIES, **abilities}
    character = create_character(
        character_id=character_id, player_id="p1", name="Ada",
        choices=Choices(**auto_choices(class_name, level)),
        rolled=[scores[a] - HUMAN_BONUS[a] for a in ABILITIES],
    )
    character.background = "noble"  # its feat changes no dice rolls
    character.items = [item("longsword"), item("potion_of_healing", 2)]
    character.masteries = []
    character.spells = [s.key for s in SPELLS.values() if class_name in s.classes]
    return character


def context(character, *rolls, fallback=10):
    state = GameState(characters={character.id: character})
    return TurnContext(state, character.id, ScriptedRng(*rolls, fallback=fallback))


# --- dice -------------------------------------------------------------------

def test_roll_dice_returns_total_and_breakdown():
    result = roll_dice("2d6+3", ScriptedRng(4, 5))
    assert result.total == 12
    assert result.terms[0].rolls == [4, 5]
    assert result.modifier == 3
    assert result.breakdown == "2d6 [4, 5] + 3 = 12"


def test_roll_dice_handles_subtraction_and_implicit_count():
    assert roll_dice(" d20 - 1d4 - 2 ", ScriptedRng(15, 3)).total == 10


@pytest.mark.parametrize("notation", [
    "", "d", "2d", "abc", "2d6+", "2d6++1", "0d6", "101d6", "2d1", "1d1001",
    "60d6+60d6", "1d6;drop", "+".join(["1"] * 11), "999999",
])
def test_roll_dice_rejects_bad_or_oversized_notation(notation):
    with pytest.raises(DiceError):
        roll_dice(notation)


def test_real_rolls_stay_in_range():
    for _ in range(200):
        assert 2 <= roll_dice("2d6").total <= 12


@pytest.mark.parametrize("mode,natural", [("advantage", 17), ("disadvantage", 4), ("none", 4)])
def test_d20_advantage(mode, natural):
    assert roll_d20(2, mode, ScriptedRng(4, 17)).total == natural + 2


# --- modifiers and sheets ---------------------------------------------------

@pytest.mark.parametrize("score,expected", [(1, -5), (9, -1), (10, 0), (11, 0), (16, 3), (30, 10)])
def test_calculate_modifier(score, expected):
    assert calculate_modifier("str", score) == expected


@pytest.mark.parametrize("name,score", [("luck", 10), ("str", 0), ("str", 31)])
def test_calculate_modifier_rejects_bad_input(name, score):
    with pytest.raises(RuleError):
        calculate_modifier(name, score)


def test_character_creation_derives_values():
    fighter = hero(level=5)
    assert fighter.max_hp == 12 + 4 * 8
    assert fighter.armor_class == 13  # unarmored 10 + Dex 2, Bulwark +1
    assert fighter.proficiency_bonus == 3
    assert fighter.skill_modifier("athletics") == 6  # from the Soldier background
    assert fighter.spell_slots == {}
    assert hero("wizard", 5).spell_slots["3"].remaining == 2


# --- healing, damage and rest ----------------------------------------------

def test_heal_character_never_exceeds_maximum():
    character = hero()
    character.take_damage(5)
    assert character.heal_character(100) == 5
    assert character.hp == character.max_hp


def test_heal_wakes_a_dying_character():
    character = hero()
    character.take_damage(character.max_hp)
    assert character.status == "dying" and "unconscious" in character.conditions
    character.death_failures = 2
    character.heal_character(1)
    assert character.status == "ok" and character.death_failures == 0
    assert "unconscious" not in character.conditions


def test_heal_cannot_revive_the_dead_or_be_negative():
    character = hero()
    with pytest.raises(RuleError):
        character.heal_character(-1)
    character.take_damage(character.max_hp * 2)
    assert character.status == "dead"
    with pytest.raises(RuleError):
        character.heal_character(5)


def test_temporary_hit_points_absorb_first():
    character = hero()
    character.temp_hp = 4
    character.take_damage(6)
    assert character.temp_hp == 0 and character.hp == character.max_hp - 2


@pytest.mark.parametrize("roll,successes,failures,hp", [
    (15, 1, 0, 0), (5, 0, 1, 0), (1, 0, 2, 0), (20, 0, 0, 1),
])
def test_death_saves(roll, successes, failures, hp):
    character = hero()
    character.take_damage(character.max_hp)
    character.death_save(ScriptedRng(roll))
    assert (character.death_successes, character.death_failures, character.hp) == (
        successes, failures, hp)


def test_short_rest_spends_hit_dice():
    character = hero(level=3)
    character.take_damage(20)
    character.short_rest(2, ScriptedRng(6, 6))
    assert character.hit_dice_remaining == 1
    assert character.hp == character.max_hp - 20 + 16
    with pytest.raises(RuleError):
        character.short_rest(2)


def test_long_rest_restores_resources():
    wizard = hero("wizard", 4)
    wizard.hit_dice_remaining = 0
    wizard.spend_slot(1)
    wizard.take_damage(3)
    wizard.long_rest()
    assert wizard.hp == wizard.max_hp
    assert wizard.spell_slots["1"].used == 0
    assert wizard.hit_dice_remaining == 4  # every spent hit die returns


def test_cannot_rest_at_zero_hit_points():
    character = hero()
    character.take_damage(character.max_hp)
    with pytest.raises(RuleError):
        character.long_rest()


# --- engine -----------------------------------------------------------------

def test_attack_hits_and_damages_enemy():
    turn = context(hero(), 15, 6)
    turn.spawn_enemy("goblin")
    turn.attack("goblin-1", None)
    assert turn.state.encounter.enemies[0].hp == 0  # 6 + 3 against 7 HP


def test_only_one_action_per_turn():
    turn = context(hero(), 2)
    turn.spawn_enemy("ogre")
    turn.resolve_intent(Intent(type="attack", target_id="ogre-1"))
    with pytest.raises(RuleError):
        turn.attack("ogre-1", None)


def test_cast_spends_a_slot_and_scales_when_upcast():
    turn = context(hero("wizard", 3), fallback=4)
    turn.spawn_enemy("ogre")
    turn.cast("magic_missile", 2, "ogre-1")
    assert turn.actor.spell_slots["2"].used == 1
    assert turn.enemy("ogre-1").hp == 59 - (4 * 4 + 3 + 1)


def test_area_spell_hits_every_enemy():
    turn = context(hero("wizard", 5), fallback=3)
    turn.spawn_enemy("ogre")
    turn.spawn_enemy("ogre")
    turn.cast("fireball", 3, None)
    assert all(e.hp == 59 - 24 for e in turn.living_enemies())


@pytest.mark.parametrize("spell,slot,target", [
    ("cure_wounds", 1, None),  # not a wizard spell
    ("fireball", 3, None),  # no level 3 slot at level 1
    ("magic_missile", 1, "nobody"),
])
def test_invalid_casts_cost_nothing(spell, slot, target):
    turn = context(hero("wizard"))
    turn.spawn_enemy("goblin")
    with pytest.raises(RuleError):
        turn.atomically(lambda: turn.cast(spell, slot, target))
    assert turn.actor.spell_slots["1"].used == 0 and not turn.action_used


def test_potion_heals_and_is_consumed():
    character = hero()
    character.take_damage(8)
    turn = context(character, 4, 4)
    turn.resolve_intent(Intent(type="use_item", item="potion of healing"))
    assert turn.actor.hp == character.max_hp
    assert turn.actor.find_item("Potion of Healing").quantity == 1
    assert character.find_item("Potion of Healing").quantity == 2  # original untouched


def test_unnamed_effect_potion_is_used_up_without_healing():
    character = hero()
    character.take_damage(5)
    character.add_item("Potion of Climbing", 1, "potion")
    turn = context(character, 4)
    turn.resolve_intent(Intent(type="use_item", item="potion of climbing"))
    assert turn.actor.hp == character.hp
    with pytest.raises(RuleError):
        turn.actor.find_item("Potion of Climbing")


def test_items_are_found_by_their_distinctive_words():
    character = hero()
    assert character.find_item("healing potion").name == "Potion of Healing"


def test_staffs_are_weapons():
    assert items.stock("Staff").item_type == "weapon"
    staffs = [f for r in ("uncommon", "rare", "very rare", "legendary")
              for f in items.magic_finds(r) if f.name.startswith("Staff of")]
    assert staffs
    assert all(f.item_type == "weapon" and f.properties.get("damage") == "1d6" for f in staffs)


def test_dying_characters_may_only_make_death_saves():
    character = hero()
    character.take_damage(character.max_hp)
    with pytest.raises(RuleError):
        context(character).resolve_intent(Intent(type="free"))
    context(character).resolve_intent(Intent(type="death_save"))


def test_model_driven_effects_are_limited():
    turn = context(hero())
    with pytest.raises(RuleError):
        turn.damage_character("c1", "100d100", "meteor")
    turn.spawn_enemy("goblin")
    turn.enemy_attack("goblin-1", "c1")
    with pytest.raises(RuleError):
        turn.enemy_attack("goblin-1", "c1")
    for number in range(3):
        turn.grant_item("c1", f"Gem {number}", 1, "gear")
    with pytest.raises(RuleError):
        turn.grant_item("c1", "Crown", 1, "gear")
    turn.dm_heal("c1", "1d4")
    with pytest.raises(RuleError):
        turn.dm_heal("c1", "1d4")


# --- character creation -----------------------------------------------------

def build(rolled=(15, 14, 13, 12, 10, 8), **choices):
    options = auto_choices(**choices)
    return create_character(
        character_id="c9", player_id="p9", name="New", choices=Choices(**options),
        rolled=list(rolled))


def test_twelve_classes_and_every_option_combination_can_be_created():
    assert len(CLASSES) == 12
    for subclass in SUBCLASSES.values():
        for level in (1, 5):
            made = build(class_name=subclass.class_name, subclass=subclass.key, level=level)
            assert made.max_hp > 0
    for race in RACES.values():
        assert len(race.subraces) >= 2
        for subrace in race.subraces:
            for background in BACKGROUNDS:
                build(race=race.key, subrace=subrace, background=background)
    for key in CLASSES:
        assert sum(s.class_name == key for s in SUBCLASSES.values()) >= 2


def test_rolling_drops_the_lowest_die():
    assert roll_ability_set(ScriptedRng(1, 4, 5, 6, fallback=3)) == [15, 9, 9, 9, 9, 9]


def test_racial_bonuses_apply_and_cap_at_twenty():
    orc = build(rolled=(18,) * 6, race="orc", subrace="mountain_orc")
    assert orc.abilities["str"] == 20 and orc.abilities["con"] == 20
    assert {"common", "orc", "giant"} <= set(orc.languages)
    assert {"common", "elvish"} <= set(build(race="elf", subrace="wood_elf").languages)


@pytest.mark.parametrize("change", [
    {"subclass": "evoker"},
    {"subrace": "high_elf"},
    {"skills": []},
    {"skills": ["athletics", "perception"]},  # athletics already comes from Soldier
    {"languages": []},
    {"languages": ["druidic"]},
    {"masteries": ["longsword", "longsword", "mace"]},
    {"spells": ["fireball"]},
    {"alignment": "evil"},
    {"purchases": [{"item": "longsword", "quantity": 4}]},  # 60 gp
    {"purchases": [{"item": "excalibur"}]},
])
def test_invalid_choices_are_rejected(change):
    with pytest.raises(RuleError):
        create_character(
            character_id="c9", player_id="p9", name="New",
            choices=Choices(**{**auto_choices(), **change}), rolled=[10] * 6)


def test_spell_choices_are_limited_to_the_class_and_level():
    options = auto_choices("wizard", 1)
    for spells in (options["spells"][:-1], [*options["spells"][:-1], "cure_wounds"],
                   [*options["spells"][:-1], "fireball"]):
        with pytest.raises(RuleError):
            build(class_name="wizard", spells=spells)


def test_starting_budget_becomes_equipment_and_coin():
    made = build(purchases=[{"item": "leather_armor"}, {"item": "shield"},
                            {"item": "longsword"}])
    assert made.gold_cp == 5000 - 3500
    assert made.armor_class == 11 + made.modifier("dex") + 2 + 1
    assert build(purchases=[{"item": "potion_of_healing"}]).gold_cp == 0


def test_armor_requires_training():
    with pytest.raises(RuleError, match="not trained"):
        build(class_name="wizard", purchases=[{"item": "leather_armor"}])


# --- weapon mastery ---------------------------------------------------------

def armed(weapon, *rolls, enemies=1, fallback=10):
    character = hero()
    character.items = [item(weapon)]
    character.masteries = [weapon]
    turn = context(character, *rolls, fallback=fallback)
    for _ in range(enemies):
        turn.spawn_enemy("ogre")
    turn.attack("ogre-1", None)
    return turn


def test_graze_damages_on_a_miss():
    assert armed("greatsword", 2).enemy("ogre-1").hp == 59 - 3


def test_vex_and_sap_mark_the_target():
    assert armed("rapier", 15).enemy("ogre-1").vexed_by == ["c1"]
    turn = armed("longsword", 15)
    assert turn.enemy("ogre-1").sapped
    turn.enemy_attack("ogre-1", "c1")
    assert "(disadvantage)" in turn.log[-1] and not turn.enemy("ogre-1").sapped


def test_topple_knocks_prone_on_a_failed_save():
    assert armed("maul", 15, 3, 3, 2).enemy("ogre-1").prone


def test_cleave_hits_a_second_enemy():
    turn = armed("greataxe", 15, 6, 15, 6, enemies=2)
    assert turn.enemy("ogre-2").hp == 59 - 6


def test_nick_adds_a_strike_without_the_modifier():
    turn = armed("dagger", 15, 3, 15, 3)
    assert turn.enemy("ogre-1").hp == 59 - (3 + 3) - 3


def test_unmastered_weapons_have_no_extra_effect():
    character = hero()
    character.items = [item("greatsword")]
    turn = context(character, 2)
    turn.spawn_enemy("ogre")
    turn.attack("ogre-1", None)
    assert turn.enemy("ogre-1").hp == 59


def test_gold_changes_are_limited():
    turn = context(hero())
    turn.change_gold("c1", 20, "reward")
    assert turn.actor.gold_cp == 7000
    with pytest.raises(RuleError):
        turn.change_gold("c1", 1, "again")
    with pytest.raises(RuleError):
        context(hero()).change_gold("c1", -100, "too poor")


# --- background feats -------------------------------------------------------

def test_every_background_grants_its_feat():
    from_free_rules = {
        "acolyte": "magic_initiate_cleric", "criminal": "alert",
        "sage": "magic_initiate_wizard", "soldier": "savage_attacker",
    }
    for key, background in BACKGROUNDS.items():
        assert background.feat in FEATS
        assert build(background=key).feat == from_free_rules.get(key, background.feat)


def test_skilled_grants_three_more_skills():
    options = auto_choices(background="merchant")
    made = build(background="merchant")
    assert set(options["feat_skills"]) <= set(made.skills)
    assert len(options["feat_skills"]) == 3


@pytest.mark.parametrize("change", [
    {"feat_spells": []},
    {"feat_ability": ""},
    {"feat_ability": "str"},
    {"feat_spells": ["fire_bolt", "light", "fireball"]},
    {"feat_spells": ["sacred_flame", "light", "shield"]},
    {"feat_skills": ["perception"]},
])
def test_invalid_feat_choices_are_rejected(change):
    options = auto_choices(background="sage")
    with pytest.raises(RuleError):
        create_character(
            character_id="c9", player_id="p9", name="New",
            choices=Choices(**{**options, **change}), rolled=[10] * 6)


def magic_fighter():
    character = hero()
    character.background = "sage"
    character.feat_spells = ["fire_bolt", "light", "magic_missile"]
    character.feat_ability = "int"
    return character


def test_magic_initiate_casts_once_for_free_until_a_long_rest():
    turn = context(magic_fighter(), fallback=2)
    turn.spawn_enemy("ogre")
    turn.cast("magic_missile", 0, "ogre-1")
    assert turn.actor.feat_cast_used and any("no slot" in line for line in turn.log)
    again = context(turn.actor, fallback=2)
    again.spawn_enemy("ogre")
    with pytest.raises(RuleError, match="slot"):
        again.cast("magic_missile", 0, "ogre-1")
    again.actor.long_rest()
    assert not again.actor.feat_cast_used


def test_magic_initiate_uses_its_own_ability_for_non_casters():
    turn = context(magic_fighter(), 10)
    turn.spawn_enemy("goblin")
    turn.cast("fire_bolt", 0, "goblin-1")
    assert "+5 = 15" in turn.log[-1]  # Int +3 and proficiency +2


def test_savage_attacker_keeps_the_better_weapon_roll_once():
    # two attacks at level 5: hit, 2, 7 (rolled twice), hit, 3
    veteran = hero(level=5)
    veteran.background = "soldier"
    turn = context(veteran, 15, 2, 7, 15, 3)
    turn.spawn_enemy("ogre")
    turn.attack("ogre-1", None)
    assert sum("Savage Attacker" in line for line in turn.log) == 1
    assert turn.enemy("ogre-1").hp == 59 - (7 + 3) - (3 + 3)


def test_alert_adds_proficiency_when_listening_at_night():
    turn, proposal = party(1, 1, 5)
    turn.state.characters["c1"].background = "criminal"
    resolve_night(turn, proposal)
    line = next(line for line in turn.log if "perception" in line)
    assert "+3 = 8" in line  # Wis +1 and Alert +2


# --- experience and levels --------------------------------------------------

def test_defeated_monsters_share_experience_once():
    first, second = hero(), hero(character_id="c2")
    turn = TurnContext(GameState(characters={"c1": first, "c2": second}), "c1", ScriptedRng())
    turn.spawn_enemy("goblin")
    turn.damage_enemy("goblin-1", "10d2")
    assert "gains 25 XP" in turn.log[-1]
    turn.end_if_won()
    assert [c.xp for c in turn.state.characters.values()] == [25, 25]


def test_talking_past_monsters_earns_experience_but_fleeing_does_not():
    turn, proposal = fight("goblin", 18, kind="negotiate", approach="persuasion")
    resolve_departure(turn, proposal)
    assert turn.actor.xp == 25
    turn, proposal = fight("goblin", 15, 15)
    resolve_departure(turn, proposal)
    assert turn.actor.xp == 0


def test_levelling_needs_experience_and_raises_hit_points():
    fighter = hero()
    with pytest.raises(RuleError, match="experience"):
        level_up(fighter, [])
    fighter.xp = 300
    fighter.take_damage(4)
    level_up(fighter, [])
    assert (fighter.level, fighter.max_hp, fighter.hp) == (2, 20, 16)  # +6 and Con +2
    assert fighter.hit_dice_remaining == 2 and not can_level_up(fighter)


def test_casters_choose_new_spells_and_gain_slots():
    wizard = create_character(
        character_id="c1", player_id="p1", name="W",
        choices=Choices(**auto_choices("wizard", 2)), rolled=[12] * 6)
    wizard.spend_slot(1)
    wizard.xp = 900
    offer = level_up_choices(wizard)
    assert offer["spells"] == 1 and offer["level"] == 3
    with pytest.raises(RuleError):
        level_up(wizard, [])
    with pytest.raises(RuleError):
        level_up(wizard, ["fireball"])
    level_up(wizard, ["scorching_ray"])
    assert wizard.spell_slots["1"].max == 4 and wizard.spell_slots["1"].used == 1
    assert wizard.spell_slots["2"].max == 2 and "scorching_ray" in wizard.spells


def test_every_class_can_climb_to_level_five():
    for key in CLASSES:
        character = create_character(
            character_id="c1", player_id="p1", name="Climber",
            choices=Choices(**auto_choices(key)), rolled=[12] * 6)
        character.xp = 6500
        while can_level_up(character):
            offer = level_up_choices(character)
            raise_by = {"str": 2} if offer["ability_points"] else {}
            level_up(character, [
                *offer["cantrip_options"][:offer["cantrips"]],
                *offer["spell_options"][:offer["spells"]],
            ], raise_by)
        assert character.level == 5 and next_level_xp(5) is None


def test_an_interrupted_long_rest_counts_as_short_after_the_first_watch():
    # no encounter on the first watch, one on the second; wolves; heard; hit die 6
    turn, proposal = party(20, 1, 1, 18, 6, kind="long")
    proposal.plans["c1"] = RestPlan(activity="watch_2", hit_dice=1, ready=True)
    assert not resolve_night(turn, proposal)
    assert turn.actor.hit_dice_remaining == 0 and turn.actor.hp == turn.actor.max_hp


def test_a_short_rest_without_hit_dice_says_why_nothing_healed():
    character = hero()
    character.take_damage(5)
    assert "spends no hit dice" in character.short_rest(0)[-1]


# --- party checks -----------------------------------------------------------

def _party(*rolls, size=3):
    members = {f"c{n}": hero(character_id=f"c{n}") for n in range(1, size + 1)}
    return TurnContext(GameState(characters=members), "c1", ScriptedRng(*rolls))


@pytest.mark.parametrize(("rolls", "verdict"), [
    ((20, 20, 1), "2 of 3 succeed, so the party succeeds"),
    ((20, 1, 1), "1 of 3 succeed, so the party fails"),
])
def test_a_group_check_needs_at_least_half(rolls, verdict):
    turn = _party(*rolls)
    turn.party_check("athletics", 12)
    assert len([line for line in turn.log if " vs DC 12" in line]) == 3
    assert verdict in turn.log[-1]


def test_exactly_half_is_enough():
    turn = _party(20, 1, size=2)
    turn.party_check("athletics", 12)
    assert "so the party succeeds" in turn.log[-1]


def test_the_helpless_do_not_roll_a_check_but_still_save():
    turn = _party()
    turn.state.characters["c2"].set_condition("stunned", True)
    turn.state.characters["c3"].hp = 0
    turn.party_check("stealth", 10)
    assert "of 1 succeed" in turn.log[-1]
    turn.log.clear()
    turn.party_check("dex", 10, save=True)
    # Saving throws have no group result.
    assert len(turn.log) == 2 and not any("Group" in line for line in turn.log)


def test_a_party_check_is_made_once_and_not_as_a_group_in_a_fight():
    turn = _party()
    turn.party_check("athletics", 12)
    with pytest.raises(RuleError, match="already"):
        turn.party_check("athletics", 5)
    turn.spawn_enemy("goblin")
    with pytest.raises(RuleError, match="own turn"):
        turn.party_check("stealth", 10)
    turn.party_check("dex", 10, save=True)


def test_a_player_can_declare_a_check_for_the_whole_party():
    turn = _party()
    turn.resolve_intent(Intent(type="check", skill="survival", group=True))
    assert turn.action_used and "Group survival check" in turn.log[-1]


# --- loot -------------------------------------------------------------------

def test_every_possible_find_has_a_chance():
    for rarity in ("common", "uncommon", "rare", "very rare", "legendary", "artifact"):
        for found in items.magic_finds(rarity):
            assert rarity_of(found) == rarity
    ordinary = [*items.supplies(2500), *(i for m in MONSTERS.values() for i in carried(m))]
    assert ordinary
    assert all(rarity_of(found) in CHANCE for found in ordinary)


@pytest.mark.parametrize(("name", "rarity"), [
    ("Torch", "cheap"), ("Dagger", "cheap"), ("Longsword", "standard"),
    ("Chain Mail", "costly"), ("Plate Armor", "precious"),
    ("Potion of Healing", "common"), ("Bag of Holding", "uncommon"),
])
def test_items_are_rated_by_the_data(name, rarity):
    assert rarity_of(items.stock(name) or items.magic_finds(rarity)[0]) == rarity


def test_rarer_things_are_less_likely():
    ordinary = [CHANCE[k] for k in ("cheap", "standard", "costly", "precious")]
    magic = [CHANCE[k] for k in (
        "common", "uncommon", "rare", "very rare", "legendary", "artifact")]
    for chances in (ordinary, magic):
        assert chances == sorted(chances, reverse=True) and len(set(chances)) == len(chances)


def test_a_creature_carries_what_the_data_says():
    names = {i.name for i in carried(MONSTERS["goblin"])}
    assert names == {"Leather Armor", "Shield", "Scimitar", "Shortbow"}
    assert {i.name for i in carried(MONSTERS["wolf"])} == set()
    assert "Studded Leather" in {i.name for m in MONSTERS.values() for i in carried(m)}


def _body(monster, *rolls, fallback=1000):
    """Search one body in an area already searched; high rolls fail every chance."""
    state = GameState(characters={"c1": hero()})
    state.loot.since_search = 0
    state.loot.remains = [Remains(monster=monster, name="Body")]
    turn = TurnContext(state, "c1", ScriptedRng(*rolls, fallback=fallback))
    search(turn)
    return turn.state.loot


@pytest.mark.parametrize(("roll", "found"), [(100, True), (101, False)])
def test_an_item_is_there_only_if_it_passes_its_chance(roll, found):
    # Chain mail is "costly": 100 in 1000. A hobgoblin wears it first.
    loot = _body("hobgoblin", 6, roll)
    assert ("Chain Mail" in [i.name for i in loot.items]) is found


def test_every_candidate_is_checked_separately():
    # 3 gold, then the goblin's four things: only the second and fourth pass.
    loot = _body("goblin", 3, 1000, 1, 1000, 1)
    assert [i.name for i in loot.items] == ["Shield", "Shortbow"]
    assert loot.gold_cp == 300


def test_beasts_carry_nothing():
    loot = _body("brown-bear", fallback=1)
    assert loot.gold_cp == 0 and loot.items == []


def test_only_strong_foes_may_carry_rare_magic():
    def rarities(monster):
        return {items.magic_rarity(i.name) for i in _body(monster, fallback=1).items}

    assert "rare" in rarities("knight")  # challenge 3
    assert "rare" not in rarities("bugbear")  # challenge 1
    assert "legendary" not in rarities("knight")


def test_a_search_rolls_perception_and_fills_the_pile():
    # Perception 14, 3 + 4 gold, then the first supply passes and nothing else does
    rng = ScriptedRng(14, 3, 4, 1, 1, fallback=1000)
    turn = TurnContext(GameState(characters={"c1": hero()}), "c1", rng)
    assert "nobody has taken" in search(turn)
    assert turn.state.loot.gold_cp == 700
    assert [i.name for i in turn.state.loot.items] == [items.supplies(2500)[0].name]
    assert search_blocker(turn.state) is not None
    with pytest.raises(RuleError, match="searched"):
        search(turn)


def _pile():
    state = GameState(characters={"c1": hero()})
    state.loot.gold_cp = 1300
    state.loot.items = [LootItem(
        id="i1", name="Greataxe", quantity=1, item_type="weapon",
        properties=dict(SHOP["greataxe"].properties),
    )]
    return TurnContext(state, "c1")


def test_the_story_hands_over_loot_without_copying_it():
    turn = _pile()
    before = turn.actor.gold_cp
    turn.grant_item("c1", "greataxe", 3, "gear")
    turn.change_gold("c1", 23, "Looting")
    # One axe and 13 gp were there, so that is all anyone gets.
    assert turn.actor.find_item("Greataxe").quantity == 1
    assert turn.actor.gold_cp == before + 1300
    assert turn.state.loot.items == [] and turn.state.loot.gold_cp == 0


def test_collected_loot_is_not_handed_out_again():
    turn = _pile()
    take(turn.state, turn.actor, "i1")
    take(turn.state, turn.actor, "gold")
    with pytest.raises(RuleError, match="already collected"):
        turn.grant_item("c1", "Greataxe", 1, "weapon")
    with pytest.raises(RuleError, match="already collected"):
        turn.change_gold("c1", 5, "Looting the orc")
    for _ in range(3):
        turn.state.loot.age_claims()
        assert turn.state.loot.claimed
    turn.state.loot.age_claims()
    turn.grant_item("c1", "Greataxe", 1, "weapon")  # long after, a new one is fine


def test_rewards_and_purchases_leave_the_pile_alone():
    turn = _pile()
    before = turn.actor.gold_cp
    turn.change_gold("c1", 50, "Payment for the escort")
    assert turn.actor.gold_cp == before + 5000 and turn.state.loot.gold_cp == 1300

    shop = _pile()
    shop.shopping = True
    shop.grant_item("c1", "Greataxe", 1, "weapon")
    assert shop.state.loot.items


def test_looting_in_your_own_words_invents_nothing():
    turn = _pile()
    turn.loot_only = True
    with pytest.raises(RuleError, match="Search for loot"):
        turn.grant_item("c1", "Plate Armor", 1, "armor")
    turn.state.loot.gold_cp = 0
    with pytest.raises(RuleError, match="Search for loot"):
        turn.change_gold("c1", 50, "found")


def test_a_poor_search_finds_nothing_and_uses_up_the_area():
    turn = TurnContext(GameState(characters={"c1": hero()}), "c1", ScriptedRng(2))
    assert "nothing" in search(turn)
    assert turn.state.loot.gold_cp == 0 and turn.state.loot.since_search == 0


def test_fallen_monsters_can_be_searched_even_in_a_searched_area():
    state = GameState(characters={"c1": hero()})
    state.loot.since_search = 0
    turn = TurnContext(state, "c1", ScriptedRng())
    turn.spawn_enemy("goblin")
    assert search_blocker(turn.state) == "Not while enemies are near."
    turn.damage_enemy("goblin-1", "10d2")
    turn.end_if_won()
    assert [b.monster for b in turn.state.loot.remains] == ["goblin"]
    turn.rng = ScriptedRng(5, 1, fallback=1000)  # 5 gold and its leather armor
    search(turn)
    assert turn.state.loot.gold_cp == 500 and turn.state.loot.remains == []
    assert [i.name for i in turn.state.loot.items] == ["Leather Armor"]


def test_taking_loot_moves_it_once_and_splits_coins():
    state = GameState(characters={"c1": hero(), "c2": hero(character_id="c2")})
    state.loot.gold_cp = 701
    state.loot.items = [LootItem(id="i1", name="Torch", quantity=2, item_type="gear")]
    first, second = state.characters.values()
    before = first.gold_cp, second.gold_cp
    take(state, first, "split-gold")
    assert (first.gold_cp - before[0], second.gold_cp - before[1]) == (351, 350)
    take(state, second, "i1")
    assert second.find_item("Torch").quantity == 2 and state.loot.items == []
    for gone in ("gold", "i1"):
        with pytest.raises(RuleError, match="already"):
            take(state, first, gone)


def test_loot_is_left_behind_when_the_party_flees():
    turn, proposal = fight("goblin", 15, 15)
    turn.state.loot.gold_cp = 500
    resolve_departure(turn, proposal)
    assert turn.state.loot.gold_cp == 0


# --- regressions from the code review ---------------------------------------

@pytest.mark.parametrize("item_ref", ["Unarmed", None])
def test_unarmed_hits_deal_one_plus_strength(item_ref):
    character = hero()
    character.items = []
    turn = context(character, 18)
    turn.spawn_enemy("ogre")
    turn.attack("ogre-1", item_ref)
    assert turn.enemy("ogre-1").hp == 59 - 4


def test_conditions_decide_disadvantage():
    character = hero()
    character.set_condition("poisoned", True)
    turn = context(character, 18, 17, 16, 15)
    turn.spawn_enemy("ogre")
    turn.attack("ogre-1", None)
    assert "(disadvantage)" in turn.log[-1]
    check = context(character)
    check.resolve_intent(Intent(type="check", skill="athletics"))
    assert "(disadvantage)" in check.log[-1]


@pytest.mark.parametrize("allies,extra", [(0, 0), (1, 3)])
def test_sneak_attack_needs_an_ally_or_advantage(allies, extra):
    rogue = hero("rogue")
    rogue.items = [item("rapier")]
    state = GameState(characters={"c1": rogue})
    if allies:
        state.characters["c2"] = hero(character_id="c2")
    turn = TurnContext(state, "c1", ScriptedRng(18, 3, 3, fallback=3))
    turn.spawn_enemy("ogre")
    turn.attack("ogre-1", None)
    assert turn.enemy("ogre-1").hp == 59 - (3 + 3) - extra  # finesse uses Strength here


def test_hazards_and_removals_are_budgeted_per_turn():
    turn = context(hero())
    turn.spawn_enemy("ogre")
    turn.damage_enemy("ogre-1", "1d4")
    turn.damage_character("c1", "1d4", "trap")
    for call in (
        lambda: turn.damage_enemy("ogre-1", "1d4"),
        lambda: turn.damage_character("c1", "1d4", "again"),
    ):
        with pytest.raises(RuleError):
            call()
    for condition in ("prone", "poisoned", "blinded"):
        turn.set_condition("c1", condition, True)
    with pytest.raises(RuleError):
        turn.set_condition("c1", "stunned", True)


def test_enemies_never_share_a_name_and_the_living_are_found_first():
    turn = context(hero())
    turn.spawn_enemy("goblin", "Snik")
    turn.spawn_enemy("goblin", "Snik")
    turn.spawn_enemy("goblin", "goblin-1")
    names = [e.name for e in turn.state.encounter.enemies]
    assert len(set(names)) == 3 and "goblin-1" not in names
    turn.state.encounter.enemies[1].name = "Snik"
    turn.state.encounter.enemies[0].hp = 0
    assert turn.enemy("snik").id == "goblin-2"


def test_armor_class_follows_the_rules_and_the_inventory():
    clumsy = hero(dex=6)
    plain = clumsy.armor_class
    clumsy.add_item("Ring Mail", 1, "armor", dict(SHOP["ring_mail"].properties))
    assert clumsy.armor_class == plain  # carried is not worn
    clumsy.put_on("Ring Mail")
    assert clumsy.armor_class == 14 + 1  # heavy armor ignores Dexterity; Bulwark +1
    clumsy.remove_item("Ring Mail")
    assert clumsy.armor_class == plain
    turn = context(hero())
    turn.grant_item("c1", "Shield", 1, "gear")
    turn.wear("Shield", True)
    assert turn.actor.armor_class == 13 + 2


def test_spare_the_dying_and_revivify_work():
    cleric = hero("cleric", 5)
    friend = hero(character_id="c2")
    friend.take_damage(friend.hp)
    state = GameState(characters={"c1": cleric, "c2": friend})
    turn = TurnContext(state, "c1", ScriptedRng())
    turn.cast("spare_the_dying", 0, "c2")
    assert turn.state.characters["c2"].status == "stable"
    friend.death_failures = 3
    cleric.spell_slots["3"] = SlotPool(max=1)
    turn = TurnContext(state, "c1", ScriptedRng())
    turn.cast("revivify", 3, "c2")
    assert turn.state.characters["c2"].hp == 1 and turn.actor.spell_slots["3"].used == 1
    with pytest.raises(RuleError):
        TurnContext(state, "c1").cast("spare_the_dying", 0, "c1")


def test_the_turn_never_rests_on_someone_who_cannot_act():
    turn = melee(15, 12, 2, fallback=4)
    state = turn.state
    state.characters["c2"].death_successes = 3
    state.characters["c2"].hp = 0
    del state.characters["c1"]
    combat.leave(state, "c1")
    assert not state.encounter.order  # restarted on the next action
    state.characters["c3"] = hero(character_id="c3")
    combat.sync(turn)
    assert combat.active_id(turn) == "c3"


# --- leaving a fight --------------------------------------------------------

def fight(monster, *rolls, kind="flee", approach="", fallback=10, agree=()):
    first, second = hero(), hero(character_id="c2")
    turn = TurnContext(GameState(characters={"c1": first, "c2": second}), "c1",
                       ScriptedRng(*rolls, fallback=fallback))
    turn.spawn_enemy(monster)
    proposal = RestProposal(
        kind=kind, proposed_by="c1", approach=approach,
        plans={cid: RestPlan(ready=True) for cid in agree})
    return turn, proposal


def test_half_the_party_getting_clear_saves_everyone():
    turn, proposal = fight("goblin", 15, 1)
    assert resolve_departure(turn, proposal)
    assert not turn.state.encounter.enemies


def test_failed_flight_leaves_the_fight_on():
    turn, proposal = fight("goblin", fallback=2)
    assert not resolve_departure(turn, proposal)
    assert turn.living_enemies()
    assert not any("attacks" in line for line in turn.log)  # monsters wait for their turn


# --- initiative -------------------------------------------------------------

def melee(*rolls, monsters=("goblin",), fallback=10, surprised=()):
    first, second = hero(), hero(character_id="c2")
    second.name = "Bo"
    turn = TurnContext(GameState(characters={"c1": first, "c2": second}), "c1",
                       ScriptedRng(*rolls, fallback=fallback))
    for monster in monsters:
        turn.spawn_enemy(monster)
    turn.state.encounter.surprised = [*surprised]
    combat.sync(turn)
    return turn


def ids(turn):
    return [entry.id for entry in turn.state.encounter.order]


def test_initiative_orders_highest_first_and_ties_go_to_the_party():
    turn = melee(5, 15, 13)  # c1 5+2, c2 15+2, goblin 13+2...
    assert ids(turn) == ["c2", "goblin-1", "c1"]
    assert combat.active_id(turn) == "c2"
    tied = melee(10, 10, 10)
    assert ids(tied) == ["c1", "c2", "goblin-1"]


def test_identical_monsters_share_one_roll():
    turn = melee(10, 10, 12, monsters=("goblin", "goblin"))
    enemies = [e for e in turn.state.encounter.order if e.side == "enemy"]
    assert len(enemies) == 2 and enemies[0].initiative == enemies[1].initiative


def test_faster_monsters_act_before_the_first_player():
    turn = melee(2, 3, 18, 15, fallback=4)
    assert ids(turn)[0] == "goblin-1"
    assert any("Goblin 1 attacks" in line for line in turn.log)
    assert combat.active_id(turn) == "c2"
    assert turn.state.encounter.round == 1


def test_surprised_characters_roll_with_disadvantage():
    turn = melee(18, 2, 10, 10, surprised=("c1",))
    lines = [line for line in turn.log if "rolls initiative" in line]
    assert "(disadvantage)" in lines[0] and "(disadvantage)" not in lines[1]


def test_turns_pass_through_monsters_and_count_rounds():
    turn = melee(15, 12, 2, fallback=4)
    combat.end_turn(turn)
    assert combat.active_id(turn) == "c2"
    combat.end_turn(turn)  # the goblin acts, then a new round starts
    assert combat.active_id(turn) == "c1" and turn.state.encounter.round == 2
    assert sum("Goblin 1 attacks" in line for line in turn.log) == 1


def test_the_dying_keep_their_turn_and_the_stable_lose_it():
    turn = melee(15, 12, 2, fallback=4)
    other = turn.state.characters["c2"]
    other.take_damage(other.hp)
    combat.end_turn(turn)
    assert combat.active_id(turn) == "c2"
    other.death_successes = 3
    combat.sync(turn)
    assert combat.active_id(turn) == "c1"


def test_a_prone_monster_stands_up_on_its_turn():
    turn = melee(15, 12, 2, fallback=4)
    turn.enemy("goblin-1").prone = True
    combat.end_turn(turn)
    combat.end_turn(turn)
    assert not turn.enemy("goblin-1").prone


def test_late_arrivals_join_without_stealing_the_turn():
    turn = melee(10, 8, 5)
    holder = combat.active_id(turn)
    turn.rng = ScriptedRng(20)
    turn.spawn_enemy("wolf")
    combat.sync(turn)
    assert ids(turn)[0] == "wolf-2" and combat.active_id(turn) == holder


def test_combat_ends_with_the_last_enemy():
    turn = melee(15, 12, 2)
    turn.damage_enemy("goblin-1", "10d2")
    combat.sync(turn)
    assert not turn.state.encounter.order and combat.active_id(turn) is None


def test_surrender_costs_coin_and_only_works_on_those_who_talk():
    turn, proposal = fight("bandit", kind="surrender")
    assert resolve_departure(turn, proposal)
    assert all(c.gold_cp == 0 for c in turn.state.characters.values())
    turn, proposal = fight("wolf", kind="surrender")
    with pytest.raises(RuleError, match="surrender"):
        resolve_departure(turn, proposal)


def test_a_party_at_zero_hit_points_is_never_stuck():
    turn, proposal = fight("skeleton", kind="surrender")
    for character in turn.state.characters.values():
        character.take_damage(character.hp)
        character.death_successes = 3
    assert resolve_departure(turn, proposal) and not turn.state.encounter.enemies


@pytest.mark.parametrize("monster,approach", [
    ("skeleton", "persuasion"), ("wolf", "persuasion"), ("goblin", "animal_handling"),
    ("goblin", ""),
])
def test_hopeless_negotiations_are_refused(monster, approach):
    turn, proposal = fight(monster, kind="negotiate", approach=approach)
    with pytest.raises(RuleError):
        resolve_departure(turn, proposal)


def test_negotiation_succeeds_or_provokes():
    turn, proposal = fight("goblin", 18, 3, kind="negotiate", approach="persuasion",
                           agree=("c1", "c2"))
    assert resolve_departure(turn, proposal)
    assert "(advantage)" in turn.log[1]
    turn, proposal = fight("wolf", kind="negotiate", approach="animal_handling", fallback=2)
    assert not resolve_departure(turn, proposal) and turn.living_enemies()


# --- nights -----------------------------------------------------------------

def party(*rolls, kind="long", watch="watch_1", fallback=15, race="human"):
    first, second = hero(), hero(character_id="c2")
    second.race = race
    first.take_damage(6)
    state = GameState(characters={"c1": first, "c2": second})
    turn = TurnContext(state, "c1", ScriptedRng(*rolls, fallback=fallback))
    proposal = RestProposal(kind=kind, proposed_by="c1", plans={
        "c1": RestPlan(activity=watch, hit_dice=1, ready=True)})
    return turn, proposal


def test_quiet_night_restores_the_party():
    turn, proposal = party()
    assert resolve_night(turn, proposal)
    assert turn.actor.hp == turn.actor.max_hp
    assert sum("on guard" in line for line in turn.log) == 3


def test_alert_watch_wakes_the_party_before_wolves_attack():
    # encounter d20, monster d4 (wolf is first), perception d20
    turn, proposal = party(1, 1, 18)
    assert not resolve_night(turn, proposal)
    assert [e.monster for e in turn.living_enemies()] == ["wolf"]
    assert any("alarm is raised" in line for line in turn.log)
    assert any("rolls initiative" in line for line in turn.log)
    assert not any("(disadvantage)" in line for line in turn.log)


def test_unwatched_camp_is_ambushed():
    turn, proposal = party(1, 1, 2, 18, 3, 3, watch="sleep", fallback=3)
    assert not resolve_night(turn, proposal)
    assert any("by surprise" in line for line in turn.log)
    initiative = [line for line in turn.log if "rolls initiative" in line]
    assert len(initiative) == 2 and all("(disadvantage)" in line for line in initiative)


def test_a_lone_sleeper_can_be_ambushed():
    solo = hero()
    turn = TurnContext(
        GameState(characters={"c1": solo}), "c1", ScriptedRng(1, 1, 2, fallback=3))
    assert not resolve_night(turn, RestProposal(kind="long", proposed_by="c1"))
    assert any("by surprise" in line for line in turn.log)


def test_trancing_elf_can_notice_attackers():
    turn, proposal = party(1, 1, 19, 19, watch="sleep", race="elf")
    turn.state.characters["c2"].subrace = "wood_elf"
    resolve_night(turn, proposal)
    assert any("perception" in line and "(disadvantage)" in line for line in turn.log)


def test_short_rest_spends_planned_hit_dice():
    turn, proposal = party(20, 6, kind="short")
    assert resolve_night(turn, proposal)
    assert turn.actor.hit_dice_remaining == 0


def test_cannot_rest_in_danger():
    turn, proposal = party()
    turn.spawn_enemy("goblin")
    with pytest.raises(RuleError, match="enemies"):
        resolve_night(turn, proposal)
    turn, proposal = party()
    turn.actor.take_damage(turn.actor.hp)
    with pytest.raises(RuleError, match="stabilised"):
        resolve_night(turn, proposal)


def _tagged(turn):
    return list(zip(turn.log, turn.outcomes))


def test_dice_lines_are_tagged_from_the_party_side():
    turn = TurnContext(GameState(characters={"c1": hero()}), "c1", ScriptedRng(20, 1))
    turn.ability_check("c1", "athletics", 10, "none", False)  # a 20 passes
    turn.ability_check("c1", "athletics", 10, "none", False)  # a 1 fails
    assert [tag for _, tag in _tagged(turn)] == ["passed", "failed"]

    hit = TurnContext(GameState(characters={"c1": hero()}), "c1", ScriptedRng(20))
    hit.spawn_enemy("goblin")
    hit.enemy_attack("goblin-1", "c1")
    assert _tagged(hit)[-1][1] == "failed"  # a monster's hit is bad news, not a green line
    miss = TurnContext(GameState(characters={"c1": hero()}), "c1", ScriptedRng(1))
    miss.spawn_enemy("goblin")
    miss.enemy_attack("goblin-1", "c1")
    assert _tagged(miss)[-1][1] == "passed"
    assert len(miss.log) == len(miss.outcomes)  # untagged lines get ""
    assert miss.outcomes[0] == ""  # "Goblin 1 joins the encounter" settled no roll


def test_death_saves_are_tagged_by_how_they_went():
    character = hero()
    character.take_damage(character.max_hp)
    turn = TurnContext(GameState(characters={"c1": character}), "c1", ScriptedRng(15, 5))
    turn.record_death_save(character)
    turn.record_death_save(character)
    assert turn.outcomes == ["passed", "failed"]


def test_a_rejected_change_takes_its_tags_back_too():
    turn = context(hero())

    def half_done():
        turn.record("Something rolled", "passed")
        raise RuleError("no")

    with pytest.raises(RuleError):
        turn.atomically(half_done)
    assert turn.log == [] and turn.outcomes == []


def _ready_for_four(**scores):
    character = create_character(
        character_id="c1", player_id="p1", name="Ada",
        choices=Choices(**auto_choices("fighter", 3)), rolled=[12] * 6)
    character.abilities = {**character.abilities, **scores}
    character.xp = 2700
    return character


def test_level_four_brings_an_ability_score_improvement():
    two = _ready_for_four(str=15)
    assert level_up_choices(two)["ability_points"] == 2
    told = level_up(two, [], {"str": 2})
    assert two.abilities["str"] == 17 and "raising Strength to 17" in told[0]
    split = _ready_for_four(str=15, dex=13)
    level_up(split, [], {"str": 1, "dex": 1})
    assert (split.abilities["str"], split.abilities["dex"]) == (16, 14)


@pytest.mark.parametrize("choice", [
    {}, {"str": 3}, {"str": 1}, {"str": 1, "dex": 1, "con": 1}, {"str": 2, "dex": 1},
    {"luck": 2}, {"str": 1, "dex": 2},
])
def test_a_wrong_improvement_is_refused_and_changes_nothing(choice):
    character = _ready_for_four(str=15)
    before = (dict(character.abilities), character.level, character.max_hp)
    with pytest.raises(RuleError, match="no score above 20"):
        level_up(character, [], choice)
    assert (character.abilities, character.level, character.max_hp) == before


def test_no_score_goes_above_twenty():
    character = _ready_for_four(str=19)
    with pytest.raises(RuleError):
        level_up(character, [], {"str": 2})
    level_up(character, [], {"str": 1, "con": 1})
    assert character.abilities["str"] == 20


def test_a_better_constitution_raises_hit_points_for_every_level():
    plain = _ready_for_four(con=15, str=14)
    tougher = _ready_for_four(con=15, str=14)
    level_up(plain, [], {"str": 2})
    level_up(tougher, [], {"con": 1, "str": 1})  # 15 -> 16: modifier +2 -> +3
    assert tougher.max_hp - plain.max_hp == 4  # +1 for each level attained, this one included
    odd = _ready_for_four(con=14, str=14)
    level_up(odd, [], {"con": 1, "str": 1})  # 14 -> 15: the modifier stays +2
    assert odd.max_hp == plain.max_hp


def test_other_levels_bring_no_improvement():
    fighter = hero()
    fighter.xp = 300
    assert level_up_choices(fighter)["ability_points"] == 0
    with pytest.raises(RuleError, match="no Ability Score Improvement"):
        level_up(fighter, [], {"str": 2})


@pytest.mark.parametrize("name", ["N/A", "none", " ", None])
def test_a_creature_without_a_real_name_gets_one(name):
    turn = context(hero())
    turn.spawn_enemy("goblin", name)
    assert turn.living_enemies()[0].name == "Goblin 1"
