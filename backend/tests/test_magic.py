"""Spells that last: what each one changes, concentration, and how they end."""

import pytest

from app.game import combat, magic, prose, rest
from app.game.prompt_state import state_json
from app.game.engine import Intent, RestProposal
from app.game.repository import tidy
from app.llm.base import LLMError
from app.rules import srd
from app.rules.character import RuleError
from app.rules.data import CLASSES, MONSTERS
from app.rules.spell_effects import CHOICES, EFFECTS, SUSTAINED
from app.rules.spells import SPELLS
from tests.conftest import ScriptedRng, Step, auto_choices
from tests.test_game import (  # noqa: F401 (fixtures)
    Seat, client, fake, host_game, spawn, turn_of,
)
from tests.test_gear import carry
from tests.test_rules import context, hero, item


def caster(class_name="cleric", *spells, level=5, enemies=("ogre",), allies=0, rolls=()):
    """A turn in a fight in which the caster (c1) may act."""
    character = hero(class_name, level=level)
    character.spells = [*character.spells, *spells]
    turn = context(character)
    for number in range(allies):
        turn.state.characters[f"c{number + 2}"] = hero(character_id=f"c{number + 2}")
    for enemy in enemies:
        turn.spawn_enemy(enemy)
        turn.state.encounter.enemies[-1].engaged = True  # test_archery.py has the bows
    if enemies:
        combat.sync(turn)
    turn.log.clear()
    turn.outcomes.clear()
    turn.rng = ScriptedRng(*rolls, fallback=10)
    return turn


def again(turn, *rolls, fallback=10):
    """The same character's next turn."""
    turn.action_used = False
    turn.state.encounter.bonus_used = turn.state.encounter.bonus_spell = False
    turn._enemies_acted.clear()
    turn.log.clear()
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    return turn


def active(turn):
    return [s.spell for s in turn.state.spells]


def log(turn):
    return "\n".join(turn.log)


# --- the table -------------------------------------------------------------------

def test_the_table_agrees_with_the_srd():
    records = {srd.key_for(r["name"]): r for r in srd.load("Spells")}
    records["protection_from_evil"] = records["protection_from_evil_and_good"]
    unlisted = {"hex", "armor_of_agathys", "paralyzing_ray"}  # the last is a wand's
    assert set(EFFECTS) - set(records) == unlisted
    for key, effect in (EFFECTS | SUSTAINED).items():
        if key in unlisted or key == "witch_bolt":
            continue
        record = records[key]
        assert effect.concentration == record["concentration"], key
        assert effect.bonus_action == (record["casting_time"] == "1 bonus action"), key
        assert effect.reaction == (record["casting_time"] == "1 reaction"), key
        # Of these only the text mentions the save; that of a moonbeam is its spell's own.
        if key not in ("sanctuary", "web", "sleet_storm", "flaming_sphere", "heat_metal"):
            assert effect.save == record.get("dc", {}).get("dc_type", {}).get("index", ""), key
        lasts = {"8 hours": "day", "Up to 1 hour": "hour", "Instantaneous": "instant",
                 "1 hour": "hour", "24 hours": "day", "Up to 8 hours": "day",
                 }.get(record["duration"], "minutes")
        # False Life only gives temporary hit points, and webs do not outlast a fight here.
        lasts = {"false_life": "instant", "web": "minutes"}.get(key, lasts)
        assert effect.lasts == lasts, key


def test_only_spells_outside_the_table_are_story_effects():
    for key, spell in SPELLS.items():
        assert (spell.kind in ("boon", "hinder")) == (key in EFFECTS), key
        assert bool(spell.effect) == (key in EFFECTS or key in SUSTAINED), key


# The last two need something to undo: see test_fields.py.
ELSEWHERE = ("shield", "greater_invisibility", "misty_step", "dispel_magic")
OPEN_TO = {"silence": "priest", "animal_friendship": "wolf"}  # others work on a goblin


@pytest.mark.parametrize("key", [k for k in EFFECTS if k not in ELSEWHERE])
def test_every_spell_of_the_table_leaves_a_mark(key):
    effect = EFFECTS[key]
    who = OPEN_TO.get(key, "goblin")
    turn = caster("wizard", key, enemies=(who,), allies=1)
    turn.state.encounter.enemies[0].engaged = not effect.spikes
    turn.actor.items = [item("dagger")]
    turn.actor.conditions = ["poisoned"]
    turn.rng = ScriptedRng(fallback=1)  # the creature fails its save
    if effect.pool or effect.spell_attack:
        turn.rng = ScriptedRng(fallback=8)
        turn.state.encounter.enemies[0].armor_class = 10
    target = {"enemy": f"{who}-1", "other": "c2"}.get(effect.aim, "c1")
    if key == "remove_curse":
        carry(turn.actor, "Berserker Axe (Greataxe)")
        turn.actor.put_on("Berserker Axe (Greataxe)")
    turn.cast(key, 0, target, next(iter(CHOICES.get(key, {})), ""))
    assert "plays out in the story" not in log(turn)
    if effect.lasts != "instant":
        assert active(turn) == [key] and turn.spells_on(turn.state.spells[0].targets[0])
        assert magic.view(turn.state)[0]["tag"] == turn.spells_on(
            turn.state.spells[0].targets[0])[0][1].tag


# --- the party -------------------------------------------------------------------

def test_bless_helps_attacks_and_saves_but_not_checks():
    turn = caster(allies=3)
    turn.cast("bless", 1, "c3")
    assert turn.state.spells[0].targets == ["c3", "c1", "c2"]  # the chosen one, then in order
    again(turn, 10, 3)
    turn.attack("ogre-1", "longsword")
    assert "+ 3 bless" in log(turn)
    turn.rng = ScriptedRng(10, 4)
    plain = turn.actor.save_modifier("wis") + 10
    assert turn.check(turn.actor, "wis", save=True).total == plain + 4
    assert "bless" not in turn.check(turn.actor, "wis").breakdown


def test_a_higher_slot_blesses_one_more():
    turn = caster(allies=4)
    turn.cast("bless", 2, "c1")
    assert len(turn.state.spells[0].targets) == 4


def test_the_die_of_bless_can_turn_a_miss_into_a_hit():
    turn = caster()
    turn.cast("bless", 1, "c1")
    turn.rng = ScriptedRng(10, 4)
    assert turn._attack_roll(5, 19, "none", roller="c1")[0] is True
    turn.rng = ScriptedRng(10, 4)
    assert turn._attack_roll(5, 19, "none")[0] is False


def test_two_blessings_do_not_stack_but_other_spells_do():
    turn = caster(allies=1)
    turn.cast("bless", 1, "c1")
    turn.state.spells.append(turn.state.spells[0].model_copy(update={"caster_id": "c2"}))
    turn.rng = ScriptedRng(10, 4, 4)
    assert turn.check(turn.actor, "wis", save=True).breakdown.count("bless") == 1
    before = turn.armor_class(turn.actor)
    for spell in ("shield_of_faith", "haste"):
        turn.state.spells.append(turn.state.spells[0].model_copy(update={"spell": spell}))
    assert turn.armor_class(turn.actor) == before + 4


def test_guidance_helps_one_check_and_is_gone():
    turn = caster(enemies=())
    turn.cast("guidance", 0, "c1")
    again(turn, 10, 4)
    turn.resolve_intent(Intent(type="check", skill="wis", save=True))
    assert "guidance" not in log(turn)
    again(turn, 10, 4)
    turn.resolve_intent(Intent(type="check", skill="medicine"))
    assert "+ 4 guidance" in log(turn) and not active(turn)


def test_magic_weapon_and_divine_favor_strengthen_weapons():
    turn = caster("paladin", "magic_weapon", level=5)
    ogre = turn.enemy("ogre-1")
    ogre.hp = ogre.max_hp = 200
    turn.cast("divine_favor", 1, None)
    again(turn, 15, 4, 3)
    turn.attack("ogre-1", "longsword")
    assert "Divine Favor: " in log(turn) and "takes 3 damage" in log(turn)
    again(turn, 15)
    turn.attack("ogre-1", "unarmed")
    assert "Divine Favor" in log(turn)  # a fist is a weapon attack too
    again(turn).cast("magic_weapon", 2, "c1")
    assert active(turn) == ["magic_weapon"]  # both need concentration
    again(turn, 10)
    turn.attack("ogre-1", "longsword")
    assert "+ 1 magic weapon" in log(turn)
    again(turn, 10)
    turn.attack("ogre-1", "unarmed")
    assert "magic weapon" not in log(turn)


def test_a_magic_weapon_gets_past_resistance():
    dealt = []
    for spells in ([], ["magic_weapon"]):
        turn = caster("paladin", "magic_weapon", level=5, enemies=("wererat-human",))
        if spells:
            turn.cast("magic_weapon", 2, "c1")
        rat = turn.living_enemies()[0]
        again(turn, 15, 4)
        turn.attack(rat.id, "longsword")
        dealt.append(rat.max_hp - rat.hp)
    assert 0 < dealt[0] < dealt[1]


def test_armor_class_spells():
    turn = caster("wizard", "barkskin", "shield_of_faith")
    actor = turn.actor
    actor.items = []
    actor.refit(actor.lent_hp)
    plain = actor.armor_class  # 10 + DEX, and what the subclass adds
    turn.cast("mage_armor", 1, None)
    assert turn.armor_class(actor) == plain + 3 and actor.armor_class == plain
    again(turn).cast("shield_of_faith", 1, None)
    assert turn.armor_class(actor) == plain + 5
    again(turn).cast("barkskin", 2, None)
    assert turn.armor_class(actor) == max(16, plain + 3)
    assert set(active(turn)) == {"mage_armor", "barkskin"}


def test_mage_armor_is_not_for_those_in_armor():
    turn = caster("wizard", allies=1)
    turn.state.characters["c2"].items.append(item("chain_mail"))
    turn.state.characters["c2"].put_on("Chain Mail")
    slots = turn.actor.spell_slots["1"].used
    with pytest.raises(RuleError, match="no armor"):
        turn.cast("mage_armor", 1, "c2")
    assert turn.actor.spell_slots["1"].used == slots and not turn.action_used
    turn.state.characters["c2"].items = []
    turn.cast("mage_armor", 1, "c2")
    turn.state.characters["c2"].add_item("Chain Mail", 1, "armor", item("chain_mail").properties)
    turn.state.characters["c2"].put_on("Chain Mail")
    worn = turn.state.characters["c2"].armor_class
    assert turn.armor_class(turn.state.characters["c2"]) == worn
    tidy(turn.state)
    assert not active(turn)


def test_blur_and_protection_hinder_attackers():
    turn = caster("wizard", enemies=("ogre", "skeleton"))
    ogre, skeleton = turn.living_enemies()
    turn.cast("blur", 2, None)
    assert turn.enemy_attack_mode(ogre, "c1") == "disadvantage"
    again(turn).cast("protection_from_evil", 1, "c1")
    assert turn.enemy_attack_mode(ogre, "c1") == "none"  # a giant
    assert turn.enemy_attack_mode(skeleton, "c1") == "disadvantage"
    again(turn, 18, 2)
    turn.enemy_turn(skeleton.id, "c1")
    assert "disadvantage" in log(turn)


def test_haste_quickens():
    turn = caster("sorcerer", level=5)
    turn.cast("haste", 3, "c1")
    again(turn)
    turn.attack("ogre-1", "longsword")
    assert log(turn).count("attacks Ogre") == 2
    turn.rng = ScriptedRng(3, 17)
    assert turn.check(turn.actor, "dex", save=True).natural == 17


def test_invisibility_ends_with_the_first_blow_or_spell():
    turn = caster("wizard")
    turn.cast("invisibility", 2, "c1")
    ogre = turn.enemy("ogre-1")
    assert turn.enemy_attack_mode(ogre, "c1") == "disadvantage"
    again(turn, 3, 17)
    turn.cast("fire_bolt", 0, ogre.id)
    assert "(advantage)" in log(turn) and "visible again" in log(turn) and not active(turn)
    again(turn).cast("invisibility", 2, "c1")
    again(turn, 3, 17)
    turn.attack(ogre.id, "longsword")
    assert "(advantage)" in log(turn) and not active(turn)


def test_aid_lends_hit_points_and_takes_them_back():
    turn = caster(allies=3, enemies=())
    friend = turn.state.characters["c2"]
    most = friend.max_hp
    friend.hp = 0
    friend.death_failures = 2
    turn.cast("aid", 3, "c2")
    assert (friend.hp, friend.max_hp, friend.status) == (10, most + 10, "ok")
    again(turn).cast("aid", 2, "c2")  # it does not stack
    assert friend.max_hp == most + 5
    friend.short_rest()
    turn.end_encounter("over")
    assert friend.max_hp == most + 5
    friend.hp = friend.max_hp
    turn.end_lasting("day")
    assert (friend.hp, friend.max_hp) == (most, most) and friend.effects == {}


def test_aid_ends_for_someone_who_was_away():
    turn = caster(allies=1, enemies=())
    turn.cast("aid", 2, "c2")
    away = turn.state.characters.pop("c2")
    tidy(turn.state)
    turn.state.characters["c2"] = away
    tidy(turn.state)
    assert away.effects == {} and away.hp <= away.max_hp


def test_false_life_and_lesser_restoration():
    turn = caster("wizard", "lesser_restoration", enemies=(), rolls=(3,))
    turn.cast("false_life", 2, None)
    assert turn.actor.temp_hp == 3 + 4 + 5
    turn.actor.conditions = ["poisoned", "blinded"]
    again(turn).cast("lesser_restoration", 2, "c1")
    assert turn.actor.conditions == ["poisoned"]
    again(turn).cast("lesser_restoration", 2, "c1")
    again(turn, fallback=1)
    turn.actor.spell_slots["2"].used = 0
    turn.cast("lesser_restoration", 2, "c1")  # an illness is the story's business
    assert "plays out in the story" in log(turn)


# --- enemies ---------------------------------------------------------------------

def test_a_mark_adds_damage_and_moves_when_its_target_falls():
    turn = caster("ranger", level=3, enemies=("goblin", "goblin"))
    turn.cast("hunters_mark", 1, "goblin-1")
    first, second = turn.living_enemies()
    first.hp = first.max_hp = 40
    again(turn, 15, 4, 6)
    turn.attack(first.id, "longsword")
    assert "Hunter's Mark: " in log(turn) and "takes 6 damage" in log(turn)
    first.hp = 1
    again(turn, 15)
    turn.attack(first.id, "longsword")
    assert first.hp == 0 and turn.state.spells[0].targets == []
    again(turn, 2)
    turn.attack(second.id, "longsword")
    assert "moves to" in log(turn) and turn.state.encounter.bonus_used
    assert turn.state.spells[0].targets == [second.id]


def test_a_mark_stays_put_without_a_bonus_action():
    turn = caster("ranger", level=3, enemies=("goblin",))
    turn.cast("hunters_mark", 1, "goblin-1")
    turn.state.spells[0].targets = []
    again(turn, 2)
    turn.state.encounter.bonus_used = True
    turn.attack("goblin-1", "longsword")
    assert turn.state.spells[0].targets == []


def test_hex_works_with_spells_too():
    turn = caster("warlock")
    turn.cast("hex", 0, "ogre-1")
    again(turn, 15, 5, 5, 6)
    turn.cast("eldritch_blast", 0, "ogre-1")
    assert "Hex: " in log(turn)


def test_a_held_creature_loses_turns_and_is_struck_critically():
    turn = caster("cleric", enemies=("bandit",), rolls=(1,))
    turn.cast("hold_person", 2, "bandit-1")
    bandit = turn.enemy("bandit-1")
    hp = turn.actor.hp
    turn.enemy_turn(bandit.id, "c1")
    assert "held and does nothing" in log(turn) and turn.actor.hp == hp
    with pytest.raises(RuleError, match="cannot act"):
        turn.enemy_attack(bandit.id, "c1")
    bandit.hp = bandit.max_hp = 90
    again(turn, 10, 12, 4)
    turn.attack(bandit.id, "longsword")
    assert "(advantage)" in log(turn) and "critical hit" in log(turn)
    turn.rng = ScriptedRng(20)
    assert turn.enemy_save(bandit, "dex", 10)[0] is False
    turn.end_enemy_turn(bandit.id)  # a new saving throw, and a 20
    assert "breaks free of Hold Person" in log(turn) and not active(turn)


def test_hold_person_needs_a_person_and_costs_nothing_otherwise():
    turn = caster("cleric", enemies=("wolf",))
    with pytest.raises(RuleError, match="only on a humanoid"):
        turn.cast("hold_person", 2, "wolf-1")
    assert turn.actor.spell_slots["2"].used == 0 and not turn.action_used


def test_a_successful_save_still_costs_the_slot():
    turn = caster("cleric", enemies=("bandit",), rolls=(20,))
    turn.cast("hold_person", 2, "bandit-1")
    assert "Nobody is affected" in log(turn) and not active(turn)
    assert turn.actor.spell_slots["2"].used == 1 and turn.action_used


@pytest.mark.parametrize(("key", "exposed", "hampered"), [
    ("entangle", True, "disadvantage"), ("faerie_fire", True, "none"),
])
def test_area_spells_catch_every_enemy(key, exposed, hampered):
    turn = caster("druid", enemies=("ogre", "goblin", "goblin"), rolls=(1, 1, 20))
    turn.cast(key, 1, None)
    assert turn.state.spells[0].targets == ["ogre-1", "goblin-2"]
    ogre = turn.enemy("ogre-1")
    assert (turn.attack_mode(ogre.id) == "advantage") is exposed
    assert turn.enemy_attack_mode(ogre, "c1") == hampered


def test_bane_subtracts():
    turn = caster("cleric", rolls=(1,))
    turn.cast("bane", 1, "ogre-1")
    ogre = turn.enemy("ogre-1")
    turn.rng = ScriptedRng(10, 3)
    saved, total, note = turn.enemy_save(ogre, "wis", 5)
    assert total == 10 + MONSTERS["ogre"].save_modifiers["wis"] - 3 and note == " (bane -3)"
    again(turn, 10, 3)
    turn.enemy_attack(ogre.id, "c1")
    assert "- 3 bane" in log(turn)


def test_blindness_needs_no_concentration():
    turn = caster("cleric", rolls=(1,))
    turn.cast("shield_of_faith", 1, "c1")
    again(turn, 1).cast("blindness_deafness", 2, "ogre-1")
    assert set(active(turn)) == {"shield_of_faith", "blindness_deafness"}
    assert turn.enemy_attack_mode(turn.enemy("ogre-1"), "c1") == "disadvantage"


def test_sleep_takes_the_weakest_first_and_harm_wakes():
    turn = caster("wizard", enemies=("ogre", "goblin", "skeleton", "goblin"))
    turn.enemy("goblin-2").hp = 3
    turn.rng = ScriptedRng(fallback=2)  # 10 hit points: 3 and 7, not the ogre
    turn.cast("sleep", 1, None)
    assert turn.state.spells[0].targets == ["goblin-2", "goblin-4"]
    goblin = turn.enemy("goblin-4")
    goblin.hp = goblin.max_hp = 50
    again(turn, 15, 12)
    turn.attack(goblin.id, "longsword")
    assert "critical hit" in log(turn) and "comes to its senses" in log(turn)
    assert turn.state.spells[0].targets == ["goblin-2"]


def test_hypnotic_pattern_holds_until_harmed():
    turn = caster("wizard", rolls=(1,))
    turn.cast("hypnotic_pattern", 3, None)
    ogre = turn.enemy("ogre-1")
    turn.enemy_turn(ogre.id, "c1")
    assert "entranced and does nothing" in log(turn)
    assert turn.attack_mode(ogre.id) == "none"
    turn.damage_enemy(ogre.id, "1d4")
    assert not active(turn)


def test_outside_a_fight_a_hindering_spell_is_part_of_the_story():
    turn = caster("wizard", enemies=())
    turn.cast("sleep", 1, None)
    assert "plays out in the story" in log(turn)
    with pytest.raises(RuleError, match="needs an enemy"):
        caster("ranger", enemies=()).cast("hunters_mark", 1, None)


# --- concentration ---------------------------------------------------------------

def test_a_new_concentration_spell_ends_the_old():
    turn = caster()
    turn.cast("bless", 1, "c1")
    again(turn).cast("shield_of_faith", 1, "c1")
    assert active(turn) == ["shield_of_faith"] and "Bless ends" in log(turn)


@pytest.mark.parametrize(("damage", "dc"), [(4, 10), (21, 10), (22, 11), (40, 20)])
def test_damage_tests_concentration(damage, dc):
    turn = caster()
    turn.actor.hp = turn.actor.max_hp = 200
    turn.cast("shield_of_faith", 1, "c1")
    needed = dc - turn.actor.save_modifier("con")
    turn.rng = ScriptedRng(needed)
    turn.test_concentration(turn.actor, damage)
    assert active(turn) and f"concentration vs DC {dc}" in log(turn)
    turn.rng = ScriptedRng(needed - 1)
    turn.test_concentration(turn.actor, damage)
    assert not active(turn) and "Shield of Faith ends" in log(turn)


def test_every_hit_needs_its_own_save():
    turn = caster(enemies=("brown-bear",))
    turn.actor.hp = turn.actor.max_hp = 200
    turn.actor.armor_class = 5
    turn.cast("shield_of_faith", 1, "c1")
    turn.rng = ScriptedRng(fallback=15)
    turn.enemy_turn("brown-bear-1", "c1")
    assert log(turn).count("concentration vs DC") == log(turn).count(", hit. ") == 2


def test_concentration_ends_with_consciousness_or_a_stunning():
    for harm in (
        lambda t: t.damage_character("c1", "20d6", "A fall"),
        lambda t: t.set_condition("c1", "stunned", True),
    ):
        turn = caster(allies=1)
        turn.human_dm = True
        turn.cast("bless", 1, "c1")
        harm(turn)
        assert not active(turn) and "Bless ends" in log(turn)


def test_a_player_can_stop_at_any_time():
    turn = caster()
    with pytest.raises(RuleError, match="not concentrating"):
        turn.stop_concentrating()
    turn.cast("bless", 1, "c1")
    turn.stop_concentrating()
    assert not active(turn)


# --- the bonus action ------------------------------------------------------------

def test_a_quick_spell_leaves_only_a_cantrip():
    turn = caster()
    turn.cast("shield_of_faith", 1, "c1")
    turn.action_used = False
    with pytest.raises(RuleError, match="only a cantrip"):
        turn.cast("bless", 1, "c1")
    turn.cast("sacred_flame", 0, "ogre-1")
    turn.action_used = False
    with pytest.raises(RuleError, match="already used your bonus action"):
        turn.cast("shield_of_faith", 1, "c1")


# --- how long they last ----------------------------------------------------------

def test_a_minute_is_ten_rounds():
    turn = caster(enemies=("ogre",))
    turn.actor.hp = turn.actor.max_hp = 500
    turn.actor.armor_class = 40  # nothing touches the caster
    turn.cast("bless", 1, "c1")
    turn.rng = ScriptedRng(fallback=10)
    for _ in range(9):
        combat.end_turn(turn)
        assert active(turn)
    combat.end_turn(turn)
    assert not active(turn) and "Bless ends" in log(turn)


def test_short_spells_end_with_the_fight_and_long_ones_with_a_rest():
    turn = caster("wizard", "aid", "bless", "barkskin", enemies=("ogre",))
    turn.actor.items = []
    for spell, slot in (("mage_armor", 1), ("bless", 1)):
        again(turn).cast(spell, slot, "c1")
    turn.end_encounter("over")
    assert active(turn) == ["mage_armor"]
    again(turn).cast("barkskin", 2, "c1")
    for kind, left in (("short", ["mage_armor"]), ("long", [])):
        turn.rng = ScriptedRng(fallback=20)  # a quiet night
        rest.resolve_night(turn, RestProposal(kind=kind, proposed_by="c1"))
        assert active(turn) == left


def test_a_short_spell_covers_three_actions_outside_a_fight():
    turn = caster(enemies=())
    turn.cast("bless", 1, "c1")
    for _ in range(3):
        turn.count_action()
        assert active(turn)
    turn.count_action()
    assert not active(turn)


def test_spells_end_when_their_caster_leaves():
    turn = caster(allies=1)
    turn.cast("bless", 1, "c1")
    del turn.state.characters["c1"]
    tidy(turn.state)
    assert not active(turn)


# --- telling it ------------------------------------------------------------------

def test_the_dungeon_master_is_told_and_the_story_has_no_rules_in_it():
    turn = caster("cleric", enemies=("bandit",), rolls=(1,))
    assert "active_spells" not in state_json(turn)
    turn.cast("hold_person", 2, "bandit-1")
    assert "Hold Person by Ada on Bandit 1: a humanoid loses its turns" in state_json(turn)
    story = prose.tell(turn.log)
    assert "is held." in story and "critical" not in story and not any(
        c.isdigit() for c in story.replace("Bandit 1", "").replace("level 2", "")), story


# --- through the API -------------------------------------------------------------

def make_cleric(seat):
    options = [k for k, s in SPELLS.items() if "cleric" in s.classes]
    cantrips = [k for k in options if SPELLS[k].level == 0][:CLASSES["cleric"].cantrips[0]]
    count = CLASSES["cleric"].prepared[0]
    levelled = ["bless", "shield_of_faith", *(
        k for k in options if SPELLS[k].level == 1 and k not in ("bless", "shield_of_faith"))]
    return seat.make_character(
        "cleric", spells=[*cantrips, *levelled[:count]], background="noble",
        **{k: v for k, v in auto_choices("cleric", background="noble").items() if k in (
            "feat_skills", "feat_spells", "feat_ability", "skills", "languages")})


def cleric_game(client):
    response = client.post("/api/session/new", json={"title": "Crypt", "player_name": "Host"})
    host = Seat(client, response.json())
    make_cleric(host)
    return host


def test_a_quick_spell_keeps_the_action_and_can_be_let_go(client, fake):
    host = cleric_game(client)
    host.act()
    early = host.call("POST", "/api/character/spells/quick", json={"spell": "shield_of_faith"})
    assert early.status_code == 409
    fake.script = [spawn("goblin"), Step(text="A goblin appears.")]
    host.act()
    calls, me = len(fake.prompts), host.character_id
    before = host.state()["characters"][0]["armor_class"]
    wrong = host.call("POST", "/api/character/spells/quick", json={"spell": "bless"})
    assert "takes your action" in wrong.json()["detail"]
    done = host.call("POST", "/api/character/spells/quick", json={
        "spell": "shield_of_faith", "slot_level": 1, "target_id": me})
    assert done.status_code == 200, done.text
    state = done.json()
    assert state["characters"][0]["armor_class"] == before + 2
    assert state["spells"][0] | {"about": ""} == {
        "spell": "shield_of_faith", "name": "Shield of Faith", "tag": "shielded", "about": "",
        "caster_id": me, "targets": [me], "caster": "",
        "concentration": True, "helps": True, "left": None, "again": "", "ready": True,
        "bound": False}
    assert turn_of(host) == me and len(fake.prompts) == calls  # still to act, model not asked
    gone = host.call("DELETE", f"/api/session/{host.session_id}/concentration")
    assert gone.status_code == 200 and gone.json()["spells"] == []
    assert host.call("DELETE", f"/api/session/{host.session_id}/concentration").status_code >= 400


def test_a_failed_answer_leaves_no_spell_behind(client, fake):
    host = cleric_game(client)
    fake.script = [LLMError("asleep")]
    cast = {"type": "cast", "spell": "bless", "slot_level": 1, "target_id": host.character_id}
    assert host.act(intent=cast).status_code >= 500
    state = host.state()
    assert state["spells"] == [] and state["characters"][0]["spell_slots"]["1"]["used"] == 0
    fake.script = [Step(text="A calm light settles.")]
    assert host.act(intent=cast).status_code == 200
    assert host.state()["spells"][0]["spell"] == "bless"


def test_a_removed_players_spells_end(client, fake):
    host = host_game(client)
    guest = Seat(client, client.post("/api/session/join", json={
        "join_code": host.join_code, "player_name": "Guest"}).json())
    make_cleric(guest)
    guest.act(intent={"type": "cast", "spell": "bless", "slot_level": 1,
                      "target_id": host.character_id})
    assert host.state()["spells"]
    host.call("DELETE", f"/api/session/{host.session_id}/players/{guest.player_id}")
    assert host.state()["spells"] == []
