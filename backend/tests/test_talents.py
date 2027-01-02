"""Class features at work in a fight, with every die given."""

import pytest

from app.game import abilities, combat, prose, rest
from app.game.engine import Intent
from app.game.repository import tidy
from app.rules.blows import blow
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Again, roll_dice
from app.rules.monsters import Attack
from app.rules.resources import ability_view, daily_spells, remaining
from app.rules.sheet import sheet_figures
from tests.conftest import ScriptedRng
from tests.test_features import made
from tests.test_magic import active, again, log
from tests.test_rules import context, hero, item
from tests.test_wards import struck

HIT, MISS, CRIT = 15, 2, 20
BOW = Attack("Longbow", 4, (("1d8+2", "piercing"),), ranged=True)


def fighting(class_name, subclass=None, level=5, weapons=("longsword",), enemies=("ogre",),
             allies=0, chosen=None):
    """A turn of this hero against these creatures, with nothing random left over."""
    actor = made(class_name, subclass, level)
    actor.features = dict(chosen or {})
    actor.background = "noble"
    actor.masteries = []
    actor.items = [item(key) for key in weapons]
    actor.dress()
    actor.refit(actor.lent_hp)
    actor.max_hp = actor.hp = 60
    turn = context(actor)
    for number in range(allies):
        ally = hero(character_id=f"c{number + 2}")
        ally.name, ally.max_hp, ally.hp = f"Ally {number + 1}", 60, 60
        turn.state.characters[ally.id] = ally
    for enemy in enemies:
        turn.spawn_enemy(enemy)
        turn.state.encounter.enemies[-1].engaged = True
    if enemies:
        combat.sync(turn)
    return again(turn)


def foe(turn, number=0):
    return turn.state.encounter.enemies[number]


def strike(turn, *rolls, weapon=None, fallback=1, **extras):
    """An attack on the first enemy; returns the damage it took."""
    again(turn, *rolls, fallback=fallback)
    before = foe(turn).hp
    turn.attack(foe(turn).id, weapon, **extras)
    return before - foe(turn).hp


def refused(turn, why, act):
    with pytest.raises(RuleError, match=why):
        act()
    turn.action_used = False


# --- the dice ---------------------------------------------------------------------

def test_low_dice_are_rolled_once_more():
    assert roll_dice("2d6", ScriptedRng(1, 2, 5, 1), Again(9, most=2)).total == 6
    assert roll_dice("2d6", ScriptedRng(3, 5), Again(9, most=2)).total == 8
    again_ = Again(1)  # half of the sides or less, the lowest first
    assert roll_dice("3d6", ScriptedRng(3, 1, 6, 4), again_).total == 13 and again_.left == 0


# --- the sheet and the engine agree -------------------------------------------------

@pytest.mark.parametrize(("class_name", "subclass", "level", "weapon", "chosen"), [
    ("fighter", "champion", 5, "longbow", {"style": ["archery"]}),
    ("fighter", "champion", 5, "longsword", {"style": ["dueling"]}),
    ("fighter", "champion", 5, "greatsword", {"style": ["dueling"]}),
    ("barbarian", "berserker", 2, "greataxe", {}),
    ("barbarian", "berserker", 3, "greataxe", {}),
    ("monk", "open_hand", 2, "quarterstaff", {}),
    ("monk", "open_hand", 3, "dagger", {}),
    ("monk", "open_hand", 5, "longsword", {}),
    ("warlock", "fiend", 5, "greatsword", {"boon": ["blade"]}),
    ("warlock", "fiend", 5, "greatsword", {}),
    ("rogue", "thief", 5, "shortsword", {}),
])
def test_the_sheet_shows_what_is_rolled(class_name, subclass, level, weapon, chosen):
    turn = fighting(class_name, subclass, level, (weapon,), chosen=chosen)
    row = sheet_figures(turn.actor)["attacks"][0]
    dice, _, plus = row["damage"].partition("+")
    strike(turn, HIT, weapon=turn.actor.items[0].id)
    first = next(line for line in turn.log if " attacks " in line)
    assert f"= {HIT + row['to_hit']} " in first
    count = int(dice.split("d")[0])
    # Every damage die shows 1; the bonus of a rogue's Sneak Attack needs help.
    assert f"takes {count + int(plus or 0)} " in first, (first, row)


def test_great_weapon_fighting():
    turn = fighting("fighter", "champion", 1, ("greatsword",), chosen={"style": ["great_weapon"]})
    plus = turn.actor.modifier("str")
    assert strike(turn, HIT, 1, 2, 6, 5) == 11 + plus
    turn = fighting("fighter", "champion", 1, ("longsword", "shield"),
                    chosen={"style": ["great_weapon"]})
    assert strike(turn, HIT, 1) == 1 + turn.actor.modifier("str")  # one hand only
    assert blow(fighting("fighter", "champion", 1, chosen={"style": ["great_weapon"]}).actor,
                item("longsword")).rerolls


def test_two_weapon_fighting_strengthens_the_second_strike():
    for style, extra in (([], False), (["two_weapon"], True)):
        turn = fighting("fighter", "champion", 1, ("dagger",), chosen={"style": style})
        turn.actor.masteries = ["dagger"]
        plus = max(turn.actor.modifier("str"), turn.actor.modifier("dex"))
        assert strike(turn, HIT, 1, HIT, 1) == 2 + plus * (2 if extra else 1)


def test_protection_shields_someone_else():
    turn = fighting("fighter", "champion", 1, ("longsword", "shield"), allies=1,
                    chosen={"style": ["protection"]})
    struck(turn, HIT, MISS, target="c2", enemy=foe(turn).id)
    assert "holds a shield before Ally 1" in log(turn) and "miss" in log(turn)
    struck(turn, HIT, MISS, target="c2", enemy=foe(turn).id)  # one reaction a round
    assert "holds a shield" not in log(turn) and "hit" in log(turn)
    turn.state.encounter.reacted = []
    struck(turn, HIT, MISS, target="c1", enemy=foe(turn).id)  # not for oneself
    assert "holds a shield" not in log(turn)


# --- barbarian --------------------------------------------------------------------

def test_reckless_attack_cuts_both_ways():
    turn = fighting("barbarian", "berserker", 2, ("greataxe", "shortbow"))
    strike(turn, MISS, HIT, 5, reckless=True)
    assert "hit" in log(turn) and turn.actor.effects["reckless"]
    struck(turn, MISS, HIT, enemy=foe(turn).id)
    assert ", hit" in log(turn)
    again(turn)
    refused(turn, "melee attack", lambda: turn.attack(foe(turn).id, "Shortbow", reckless=True))
    fighter = fighting("fighter")
    refused(fighter, "no Reckless", lambda: fighter.attack(foe(fighter).id, None, reckless=True))


def test_reckless_ends_when_the_next_turn_begins():
    turn = fighting("barbarian", "berserker", 2, ("greataxe",))
    turn.actor.effects = {"reckless": "yes", "hidden": "yes"}
    for _ in range(4):
        combat.end_turn(turn)
        if not {"reckless", "hidden"} & set(turn.actor.effects):
            break
    assert not {"reckless", "hidden"} & set(turn.actor.effects)


def test_a_rage_helps_strength_and_forbids_spells():
    turn = fighting("barbarian", "berserker", 2, ("greataxe",))
    turn.actor.spells = ["fire_bolt"]
    abilities.use(turn, "rage")
    again(turn, MISS, HIT)
    assert turn.check(turn.actor, "athletics").natural == HIT
    again(turn, MISS, HIT)
    assert turn.check(turn.actor, "str", save=True).natural == HIT
    again(turn, MISS, HIT)
    assert turn.check(turn.actor, "wis", save=True).natural == MISS
    refused(turn, "raging", lambda: turn.cast("fire_bolt", 0, foe(turn).id))


def test_no_rage_in_heavy_armor():
    turn = fighting("barbarian", "berserker", 2, ("greataxe", "chain_mail"))
    for carried in turn.actor.items:
        carried.worn = True
    with pytest.raises(RuleError, match="heavy armor"):
        abilities.use(turn, "rage")


def test_danger_sense():
    turn = fighting("barbarian", "berserker", 2)
    again(turn, MISS, HIT)
    assert turn.check(turn.actor, "dex", save=True).natural == HIT
    turn.actor.conditions = ["blinded"]
    again(turn, MISS, HIT)
    assert turn.check(turn.actor, "dex", save=True).natural == MISS
    young = fighting("barbarian", "berserker", 1)
    again(young, MISS, HIT)
    assert young.check(young.actor, "dex", save=True).natural == MISS


def test_a_frenzy_is_paid_for_after_the_fight():
    turn = fighting("barbarian", "berserker", 3, ("dagger", "greataxe"))
    with pytest.raises(RuleError, match="needs a rage"):
        abilities.use(turn, "frenzy", foe(turn).id)
    abilities.use(turn, "rage")
    with pytest.raises(RuleError, match="bonus action"):
        abilities.use(turn, "frenzy", foe(turn).id)
    again(turn, HIT, 5)
    assert abilities.use(turn, "frenzy", foe(turn).id) is False
    assert "Greataxe" in log(turn) and not turn.action_used
    assert turn.state.encounter.bonus_used
    turn.end_encounter("Over")
    assert turn.actor.exhaustion == 1 and "frenzied" not in turn.actor.effects
    again(turn, HIT, MISS)
    assert turn.check(turn.actor, "athletics").natural == MISS
    again(turn, HIT, MISS)
    assert turn.check(turn.actor, "con", save=True).natural == HIT
    turn.actor.tire(2)
    again(turn, HIT, MISS)
    assert turn.check(turn.actor, "con", save=True).natural == MISS
    turn.actor.short_rest()
    assert turn.actor.exhaustion == 3
    turn.actor.long_rest()
    assert turn.actor.exhaustion == 2


def test_nobody_works_up_a_frenzy_when_worn_out():
    turn = fighting("barbarian", "berserker", 3, ("greataxe",))
    turn.actor.effects = {"raging": "yes", "exhausted": "3"}
    with pytest.raises(RuleError, match="too exhausted"):
        abilities.use(turn, "frenzy", foe(turn).id)


# --- bard ---------------------------------------------------------------------------

def rested(turn, hit_dice=1):
    """A short rest in which everybody spends hit dice, each die showing 4."""
    party = list(turn.state.characters.values())
    for character in party:
        character.hp, character.hit_dice_remaining = 10, character.level
    for character in party:
        character.short_rest(hit_dice, ScriptedRng(fallback=4), rest._song(turn, party))


def test_a_song_of_rest_helps_those_who_spend_hit_dice():
    turn = fighting("bard", "lore", 2, enemies=(), allies=1)
    assert rest._song(turn, [turn.actor])
    ally = turn.state.characters["c2"]
    rested(turn)
    assert ally.hp == 10 + 4 + ally.modifier("con") + 4
    rested(turn, 0)
    assert ally.hp == 10
    turn.actor.hp = 0
    assert not rest._song(turn, [turn.actor, ally])
    assert not rest._song(fighting("bard", "lore", 1, enemies=()), [])


def bard(**kwargs):
    turn = fighting("bard", "lore", 3, allies=1, **kwargs)
    turn.actor.reactions = {**turn.actor.reactions, "cutting_words": "auto"}
    return turn


def margin(turn, over, target="c2"):
    """The natural roll with which the first enemy beats the target's armor by `over`."""
    attack = MONSTERS[foe(turn).monster].attacks[0]
    return turn.armor_class(turn.state.characters[target]) + over - attack.to_hit


def test_cutting_words_spoil_a_hit():
    turn = bard()
    left = remaining(turn.actor, "inspiration")
    struck(turn, margin(turn, 2), 3, target="c2", enemy=foe(turn).id)
    assert "mocks Ogre 1: 3 off" in log(turn) and "miss" in log(turn)
    assert remaining(turn.actor, "inspiration") == left - 1


@pytest.mark.parametrize("change", ["off", "too far", "spent", "reacted", "down", "critical"])
def test_cutting_words_are_not_wasted(change):
    turn = bard()
    roll = margin(turn, 6 if change == "too far" else 2)
    if change == "off":
        turn.actor.reactions = {**turn.actor.reactions, "cutting_words": "off"}
    elif change == "spent":
        turn.actor.resources_used = {"inspiration": 9}
    elif change == "reacted":
        turn.react(turn.actor)
    elif change == "down":
        turn.actor.hp = 0
    elif change == "critical":
        roll = CRIT
    struck(turn, roll, 3, target="c2", enemy=foe(turn).id)
    assert "mocks" not in log(turn) and "hit" in log(turn)


# --- cleric and paladin ---------------------------------------------------------------

def test_weak_undead_are_destroyed():
    turn = fighting("cleric", "life", 5, enemies=("zombie", "ghast"))
    again(turn, fallback=1)
    abilities.use(turn, "turn_undead")
    assert foe(turn).hp == 0 and foe(turn, 1).hp > 0 and foe(turn, 1).turned
    young = fighting("cleric", "life", 4, enemies=("zombie",))
    again(young, fallback=1)
    abilities.use(young, "turn_undead")
    assert foe(young).hp > 0 and foe(young).turned


def test_the_disciple_of_life_heals_more():
    for subclass, more in (("life", 3), ("tides", 0)):
        turn = fighting("cleric", subclass, 1)
        turn.actor.spells = ["cure_wounds"]
        turn.actor.hp = 10
        again(turn, 5, 2)
        turn.cast("cure_wounds", 1, "c1")
        base = 7 + turn.actor.modifier("wis")
        assert turn.actor.hp == 10 + base + more + (
            turn.actor.subclass_bonus("healing_bonus"))


def test_preserve_life_goes_to_the_worst_off_and_stops_at_half():
    turn = fighting("cleric", "life", 2, allies=2)
    a, b = turn.state.characters["c2"], turn.state.characters["c3"]
    a.hp, b.hp = 29, 5
    assert abilities.use(turn, "preserve_life") is True
    assert (a.hp, b.hp) == (29, 15) and remaining(turn.actor, "channel") == 0
    turn.actor.resources_used = {}
    a.hp, b.hp = 29, 28
    abilities.use(turn, "preserve_life")
    assert (a.hp, b.hp) == (30, 30)
    turn.actor.resources_used = {}
    with pytest.raises(RuleError, match="below half"):
        abilities.use(turn, "preserve_life")


def test_a_smite_burns_the_undead_more():
    for enemy, dice in (("ogre", 2), ("ghoul", 3)):
        turn = fighting("paladin", "devotion", 2, enemies=(enemy,))
        foe(turn).hp = foe(turn).max_hp = 90
        plain = strike(turn, HIT, 1)
        assert strike(turn, HIT, 1, smite=1) == plain + dice


def test_sacred_weapon_and_turning_the_unholy():
    turn = fighting("paladin", "devotion", 3, enemies=("imp", "zombie", "ogre"))
    assert {"sacred_weapon", "turn_unholy"} <= {a["key"] for a in ability_view(turn.actor)}
    before = blow(turn.actor, turn.actor.items[0]).to_hit
    assert abilities.use(turn, "sacred_weapon") is True
    assert blow(turn.actor, turn.actor.items[0]).to_hit == before + max(
        1, turn.actor.modifier("cha"))
    with pytest.raises(RuleError, match="left"):
        abilities.use(turn, "turn_unholy")
    turn.actor.resources_used = {}
    again(turn, fallback=1)
    abilities.use(turn, "turn_unholy")
    assert foe(turn).turned and foe(turn, 1).turned and not foe(turn, 2).turned
    turn.end_encounter("Over")
    assert "sacred" not in turn.actor.effects
    other = fighting("paladin", "devotion", 2)
    with pytest.raises(RuleError, match="no such ability"):
        abilities.use(other, "sacred_weapon")


# --- druid, wizard ----------------------------------------------------------------

def test_natural_recovery():
    turn = fighting("druid", "land", 3, enemies=())
    turn.actor.spell_slots["1"].used = 2
    abilities.use(turn, "natural_recovery")
    assert turn.actor.spell_slots["1"].used == 0
    with pytest.raises(RuleError, match="left"):
        abilities.use(turn, "natural_recovery")


def test_an_evoker_copies_evocations_for_half():
    from app.game.wearing import copy_price
    from app.rules.spells import SPELLS
    evoker, other = made("wizard", "evoker", 2), made("wizard", "warding", 2)
    assert copy_price(evoker, SPELLS["fireball"]) * 2 == copy_price(other, SPELLS["fireball"])
    assert copy_price(evoker, SPELLS["sleep"]) == copy_price(other, SPELLS["sleep"])
    assert copy_price(made("wizard", "evoker", 1), SPELLS["fireball"]) == 150


# --- monk --------------------------------------------------------------------------

def test_the_fist_is_a_bonus_action():
    turn = fighting("monk", "open_hand", 4, ("quarterstaff",))
    strike(turn, HIT, 1, HIT, 1)
    assert "Unarmed strike" in log(turn) and turn.state.encounter.bonus_used
    turn = fighting("monk", "open_hand", 4, ("quarterstaff",))
    again(turn, HIT, 1, HIT, 1)
    abilities.use(turn, "flurry", foe(turn).id)
    lines = len([entry for entry in turn.log if "Unarmed strike" in entry])
    turn.attack(foe(turn).id, None)
    assert len([entry for entry in turn.log if "Unarmed strike" in entry]) == lines == 2


@pytest.mark.parametrize("weapons", [("longsword",), ("quarterstaff", "shield")])
def test_no_fist_with_other_weapons_or_a_shield(weapons):
    turn = fighting("monk", "open_hand", 4, weapons)
    for carried in turn.actor.items[1:]:
        carried.worn = True
    strike(turn, HIT, 1)
    assert "Unarmed strike" not in log(turn)


def test_deflecting_missiles():
    turn = fighting("monk", "open_hand", 3, ("quarterstaff",))
    turn.log.clear()
    turn.rng = ScriptedRng(HIT, 8, 9, fallback=1)
    turn.strike(foe(turn), BOW, turn.actor, "none")
    assert "deflects the missile" in log(turn) and turn.actor.hp == 60
    turn.log.clear()
    turn.rng = ScriptedRng(HIT, 8, 9, fallback=1)
    turn.strike(foe(turn), BOW, turn.actor, "none")
    assert "deflects" not in log(turn) and turn.actor.hp < 60


def test_a_second_weapon_attack_is_no_spell():
    """The name of an attack in the log once made it count as magic."""
    turn = fighting("fighter", "champion", 5)
    turn.rng = ScriptedRng(HIT, 8, fallback=1)
    magical = []
    original = turn.harm
    turn.harm = lambda *a, **k: magical.append(k["magical"]) or original(*a, **k)
    turn.strike(foe(turn), BOW, turn.actor, "none", using=" (Longbow)")
    assert magical == [False]


def test_a_stunning_strike():
    turn = fighting("monk", "open_hand", 5, ("quarterstaff",), enemies=("ogre",))
    strike(turn, HIT, 1, 1, stunning=True, fallback=1)
    assert foe(turn).stunned_by == "c1" and remaining(turn.actor, "ki") == 4
    assert turn.attack_mode(foe(turn).id) == "advantage"
    assert turn.enemy_save(foe(turn), "dex", 1)[0] is False
    turn.log.clear()
    turn.enemy_turn(foe(turn).id, "c1")
    assert "stunned and does nothing" in log(turn)
    turn.outlast_stuns("c1")
    assert foe(turn).stunned_by
    turn.outlast_stuns("c1")
    assert not foe(turn).stunned_by and "no longer stunned" in log(turn)


def test_a_stunning_strike_that_fails_or_cannot_work():
    turn = fighting("monk", "open_hand", 5, ("quarterstaff", "shortbow"))
    strike(turn, HIT, 1, CRIT, stunning=True)
    assert not foe(turn).stunned_by and remaining(turn.actor, "ki") == 4
    again(turn)
    refused(turn, "melee", lambda: turn.attack(foe(turn).id, "Shortbow", stunning=True))
    turn.actor.resources_used = {"ki": 5}
    refused(turn, "Not enough ki", lambda: turn.attack(foe(turn).id, None, stunning=True))
    young = fighting("monk", "open_hand", 4, ("quarterstaff",))
    refused(young, "no Stunning", lambda: young.attack(foe(young).id, None, stunning=True))


def test_a_stun_does_not_outlive_its_monk():
    turn = fighting("monk", "open_hand", 5, ("quarterstaff",), allies=1)
    foe(turn).stunned_by, foe(turn).stunned_turns = "c1", 2
    del turn.state.characters["c1"]
    tidy(turn.state)
    assert not foe(turn).stunned_by


def test_a_flurry_of_the_open_hand_knocks_down():
    turn = fighting("monk", "open_hand", 3, ("quarterstaff",))
    again(turn, HIT, 1, 1, fallback=1)
    abilities.use(turn, "flurry", foe(turn).id)
    assert foe(turn).prone and "knocked down" in log(turn)
    young = fighting("monk", "open_hand", 2, ("quarterstaff",))
    again(young, HIT, 1, 1, fallback=1)
    abilities.use(young, "flurry", foe(young).id)
    assert not foe(young).prone


# --- ranger and rogue -----------------------------------------------------------------

def test_a_colossus_slayer_hurts_the_hurt_once():
    turn = fighting("ranger", "hunter", 5, chosen={"prey": ["colossus_slayer"]})
    plus = turn.actor.modifier("str")
    assert strike(turn, HIT, 1, HIT, 1, 8) == 2 * (1 + plus) + 8
    foe(turn).hp = foe(turn).max_hp - 1
    assert strike(turn, HIT, 1, 8, HIT, 1) == 2 * (1 + plus) + 8


def test_a_horde_breaker_turns_on_another():
    turn = fighting("ranger", "hunter", 3, enemies=("ogre", "ogre"),
                    chosen={"prey": ["horde_breaker"]})
    strike(turn, HIT, 1, HIT, 1)
    assert foe(turn, 1).hp < foe(turn, 1).max_hp
    alone = fighting("ranger", "hunter", 3, chosen={"prey": ["horde_breaker"]})
    strike(alone, HIT, 1, HIT, 1)
    assert len([entry for entry in alone.log if " attacks " in entry]) == 1


def test_hiding_sets_up_a_sneak_attack():
    turn = fighting("rogue", "thief", 2, ("shortsword",))
    plus = max(turn.actor.modifier("dex"), turn.actor.modifier("str"))
    alone = strike(turn, HIT, 1)
    assert alone == 1 + plus  # nobody to distract the ogre
    again(turn, 19)
    assert abilities.use(turn, "hide") is False
    assert turn.actor.effects["hidden"] and turn.state.encounter.bonus_used
    assert turn.enemy_attack_mode(foe(turn), "c1") == "disadvantage"
    turn.rng = ScriptedRng(MISS, HIT, 1, 1, fallback=1)
    before = foe(turn).hp
    turn.attack(foe(turn).id, None)
    assert before - foe(turn).hp == 2 + plus and "hidden" not in turn.actor.effects


def test_sharp_eyes_find_who_hides():
    turn = fighting("rogue", "thief", 2, ("shortsword",))
    again(turn, 1)
    abilities.use(turn, "hide")
    assert "hidden" not in turn.actor.effects and "failure" in log(turn)
    assert turn.state.encounter.bonus_used
    with pytest.raises(RuleError, match="no such ability"):
        abilities.use(fighting("rogue", "thief", 1), "hide")


def test_an_uncanny_dodge_halves_one_hit_a_round():
    turn = fighting("rogue", "thief", 5, ("shortsword",))
    struck(turn, HIT, 8, 8, enemy=foe(turn).id)
    bonus = 60 - turn.actor.hp
    assert "rolls with the blow" in log(turn)
    turn.actor.hp = 60
    struck(turn, HIT, 8, 8, enemy=foe(turn).id)
    full = 60 - turn.actor.hp
    assert "rolls with" not in log(turn) and bonus == full // 2


def test_one_reaction_serves_them_all():
    turn = fighting("rogue", "thief", 5, ("shortsword",))
    turn.react(turn.actor)
    struck(turn, HIT, 8, 8, enemy=foe(turn).id)
    assert "rolls with" not in log(turn)


def test_fast_hands_leave_the_action():
    turn = fighting("rogue", "thief", 3, ("shortsword", "potion_of_healing"))
    turn.actor.hp = 10
    turn.use_quickly("Potion of Healing", None)
    assert turn.actor.hp > 10 and turn.state.encounter.bonus_used
    with pytest.raises(RuleError, match="Fast Hands"):
        other = fighting("rogue", "thief", 2, ("potion_of_healing",))
        other.use_quickly("Potion of Healing", None)


# --- sorcerer -------------------------------------------------------------------------

def sorcerer(*spells, metamagic=("empowered", "heightened", "quickened", "twinned"), **kwargs):
    turn = fighting("sorcerer", "draconic", 5, (), chosen={"metamagic": list(metamagic)}, **kwargs)
    turn.actor.spells = list(spells)
    return turn


def points(turn):
    return remaining(turn.actor, "sorcery")


def test_an_empowered_spell_rolls_low_dice_again():
    turn = sorcerer("fireball")
    again(turn, 1, *[1] * 8, *[6] * 20)  # the save comes first
    turn.cast("fireball", 3, None, metamagic="empowered")
    dice = max(1, turn.actor.modifier("cha"))
    assert foe(turn).max_hp - foe(turn).hp == 8 - dice + 6 * dice and points(turn) == 4
    turn.actor.spells = ["hold_person"]
    again(turn)
    refused(turn, "no damage dice", lambda: turn.cast(
        "hold_person", 2, foe(turn).id, metamagic="empowered"))
    assert points(turn) == 4


def test_a_heightened_spell_makes_one_save_harder():
    turn = sorcerer("fireball", enemies=("ogre", "ogre"))
    again(turn, *[1] * 8, CRIT, 1, CRIT, fallback=10)
    turn.cast("fireball", 3, None, metamagic="heightened")
    saves = [entry for entry in turn.log if "save" in entry]
    assert points(turn) == 2 and turn.heightened == "" and len(saves) >= 2
    assert foe(turn).hp != foe(turn, 1).hp


def test_a_quickened_spell_leaves_the_action_for_a_cantrip():
    turn = sorcerer("fire_bolt", "fireball")
    turn.cast("fireball", 3, None, metamagic="quickened")
    assert points(turn) == 3 and turn.state.encounter.bonus_used
    turn.action_used = False
    refused(turn, "only a cantrip", lambda: turn.cast("fireball", 3, None))
    turn.cast("fire_bolt", 0, foe(turn).id)


def test_a_twinned_spell_reaches_two():
    turn = sorcerer("fire_bolt", "fireball", enemies=("ogre", "ogre"))
    again(turn, HIT, 5, 5, HIT, 5, 5)
    turn.cast("fire_bolt", 0, foe(turn).id, metamagic="twinned", second_id=foe(turn, 1).id)
    assert foe(turn).hp < foe(turn).max_hp and foe(turn, 1).hp < foe(turn, 1).max_hp
    assert points(turn) == 4
    again(turn)
    refused(turn, "cannot be twinned", lambda: turn.cast("fireball", 3, None, metamagic="twinned"))
    refused(turn, "second target", lambda: turn.cast(
        "fire_bolt", 0, foe(turn).id, metamagic="twinned", second_id=foe(turn).id))
    assert points(turn) == 4


def test_a_twinned_haste_on_two_friends():
    turn = sorcerer("haste", allies=1)
    turn.cast("haste", 3, "c1", metamagic="twinned", second_id="c2")
    assert active(turn) == ["haste"] and turn.state.spells[0].targets == ["c1", "c2"]
    assert points(turn) == 2


def test_metamagic_must_be_known_and_paid_for():
    turn = sorcerer("fire_bolt", metamagic=("empowered", "twinned"))
    refused(turn, "does not know", lambda: turn.cast(
        "fire_bolt", 0, foe(turn).id, metamagic="heightened"))
    turn.actor.resources_used = {"sorcery": 5}
    refused(turn, "sorcery point", lambda: turn.cast(
        "fire_bolt", 0, foe(turn).id, metamagic="empowered"))


def test_an_intent_carries_the_extras():
    turn = sorcerer("fire_bolt", enemies=("ogre", "ogre"))
    again(turn, HIT, 5, 5, HIT, 5, 5)
    turn.resolve_intent(Intent(
        type="cast", spell="fire_bolt", target_id=foe(turn).id, metamagic="twinned",
        second_target_id=foe(turn, 1).id))
    assert points(turn) == 4
    with pytest.raises(ValueError):  # it is no way to take the bonus action
        Intent(type="cast", spell="fire_bolt", metamagic="quickened")


# --- the story --------------------------------------------------------------------------

@pytest.mark.parametrize(("line", "told"), [
    ("Vex tries to hide: stealth d20 [12] +8 = 20 vs passive perception 9 (Goblin 1), success",
     "Vex slips out of sight."),
    ("Vex tries to hide: stealth d20 [1] +3 = 4 vs passive perception 9 (Goblin 1), failure",
     "Vex looks for a place to hide and is seen."),
    ("Stunning Strike: Ogre 1 con save 9 vs DC 14, failure: it is stunned", "Ogre 1 is stunned."),
    ("Stunning Strike: Ogre 1 con save 19 vs DC 14, success",
     "Ogre 1 shakes off the stunning blow."),
    ("Ogre 1 is knocked down (dex save 9 vs DC 13) (-1d4 bane 3)", "Ogre 1 is knocked down."),
    ("Ada mocks Ogre 1: 3 off its attack", "Ada mocks Ogre 1."),
    ("Ada deflects the missile: 9 less damage", "Ada deflects the missile."),
    ("Ada rolls with the blow: half damage", "Ada rolls with the blow."),
    ("Ada is exhausted (level 1)", "Ada is exhausted."),
    ("Twinned Spell (1 sorcery point)", ""), ("Colossus Slayer: 5 more damage", ""),
    ("Dark One's Blessing: Ada has 8 temporary HP", "Dark One's Blessing: Ada is bolstered."),
])
def test_the_story_carries_no_numbers_of_them(line, told):
    assert prose.tell([line]) == told


# --- warlock -----------------------------------------------------------------------------

def warlock(*invocations, boon=(), **kwargs):
    return fighting("warlock", "fiend", kwargs.pop("level", 5), kwargs.pop("weapons", ()),
                    chosen={"invocations": list(invocations), "boon": list(boon)}, **kwargs)


def test_agonizing_blast():
    plain, more = [], []
    for invocations, found in (((), plain), (("agonizing_blast",), more)):
        turn = warlock(*invocations)
        turn.actor.spells = ["eldritch_blast"]
        again(turn, HIT, 5, 5)
        turn.cast("eldritch_blast", 0, foe(turn).id)
        found.append(foe(turn).max_hp - foe(turn).hp)
    assert more[0] == plain[0] + 2 * turn.actor.modifier("cha")


def test_spells_at_will_take_no_slot_and_only_the_warlock():
    turn = warlock("armor_of_shadows", "fiendish_vigor", allies=1)
    turn.actor.spells = []
    slots = {k: p.used for k, p in turn.actor.spell_slots.items()}
    turn.cast("mage_armor", 0, None)
    assert turn.armor_class(turn.actor) == 13 + turn.actor.modifier("dex")
    again(turn)
    turn.cast("false_life", 0, "c1")
    assert turn.actor.temp_hp > 0
    assert {k: p.used for k, p in turn.actor.spell_slots.items()} == slots
    again(turn)
    refused(turn, "only on themselves", lambda: turn.cast("mage_armor", 0, "c2"))
    refused(turn, "does not know", lambda: turn.cast("detect_magic", 0, None))


def test_the_pact_blade_is_magical_and_strikes_twice():
    turn = warlock("thirsting_blade", boon=["blade"], weapons=("greatsword",))
    weapon = turn.actor.items[0]
    assert turn.actor.is_proficient(weapon, blow(turn.actor, weapon).power)
    strike(turn, HIT, 1, 1, HIT, 1, 1)
    assert len([entry for entry in turn.log if " attacks " in entry]) == 2
    once = warlock(boon=["blade"], weapons=("greatsword",))
    strike(once, HIT, 1, 1, HIT, 1, 1)
    assert len([entry for entry in once.log if " attacks " in entry]) == 1


def test_the_dark_ones_blessing():
    turn = warlock(enemies=("goblin", "goblin"))
    turn.actor.spells = ["eldritch_blast"]
    again(turn, HIT, 10, 10)
    turn.cast("eldritch_blast", 0, foe(turn).id)
    assert foe(turn).hp == 0
    assert turn.actor.temp_hp == max(1, turn.actor.modifier("cha") + 5)
    again(turn, MISS)
    turn.actor.temp_hp = 0
    turn.cast("eldritch_blast", 0, foe(turn, 1).id)
    assert turn.actor.temp_hp == 0


def test_pact_familiars():
    from app.game.companions import summon
    turn = warlock(boon=["chain"], enemies=())
    turn.actor.spells = ["find_familiar"]
    turn.actor.gold_cp = 5000
    assert "imp" in summon(turn, "find_familiar", "imp").lower()
    other = warlock(boon=["blade"], enemies=())
    other.actor.spells, other.actor.gold_cp = ["find_familiar"], 5000
    with pytest.raises(RuleError, match="cannot summon"):
        summon(other, "find_familiar", "imp")


# --- a spell a day -------------------------------------------------------------------------

@pytest.mark.parametrize(("invocation", "spell", "choice"), [
    ("thief_of_five_fates", "bane", ""), ("mire_the_mind", "slow", ""),
    ("sign_of_ill_omen", "bestow_curse", "turns"),
])
def test_an_invocation_casts_once_a_day_with_a_slot(invocation, spell, choice):
    turn = warlock(invocation)
    actor = turn.actor
    assert daily_spells(actor) == [spell] and spell not in actor.spells
    used = sum(p.used for p in actor.spell_slots.values())
    again(turn, fallback=1).cast(spell, 0, foe(turn).id, choice)
    assert spell in active(turn)
    assert sum(p.used for p in actor.spell_slots.values()) == used + 1
    assert daily_spells(actor) == []
    turn.action_used = False
    refused(turn, "before a long rest", lambda: turn.cast(spell, 0, foe(turn).id, choice))
    actor.short_rest()
    assert daily_spells(actor) == []
    actor.long_rest()
    assert daily_spells(actor) == [spell]


def test_without_a_slot_the_casting_is_not_lost():
    turn = warlock("thief_of_five_fates")
    for pool in turn.actor.spell_slots.values():
        pool.used = pool.max
    refused(turn, "slot", lambda: turn.cast("bane", 0, foe(turn).id))
    assert daily_spells(turn.actor) == ["bane"]


def test_a_countered_casting_is_spent():
    turn = warlock("mire_the_mind", enemies=("mage",))
    again(turn, fallback=1).cast("slow", 0, foe(turn).id)
    assert "countered" in log(turn) and "slow" not in active(turn)
    assert daily_spells(turn.actor) == []


def test_others_cannot_cast_it():
    turn = warlock("devils_sight")
    refused(turn, "does not know", lambda: turn.cast("bane", 0, foe(turn).id))


# --- Giant Killer --------------------------------------------------------------------------

def killer(enemy="ogre", weapons=("longsword",), **kwargs):
    return fighting("ranger", "hunter", 5, weapons, enemies=(enemy,),
                    chosen={"prey": ["giant_killer"]}, **kwargs)


def attacked(turn, *rolls, target="c1", fallback=1):
    again(turn, *rolls, fallback=fallback)
    turn._enemies_acted.clear()
    turn.enemy_attack(foe(turn).id, target)
    return log(turn)


@pytest.mark.parametrize("blow_rolls", [(MISS,), (HIT, 3, 3)])
def test_a_giant_killer_strikes_back_hit_or_miss(blow_rolls):
    turn = killer(allies=1)
    turn.actor_id, turn.attacks_locked = "c2", True  # somebody else's turn
    again(turn, *blow_rolls, HIT, 5, fallback=1).action_used = True
    turn.enemy_attack(foe(turn).id, "c1")
    told = log(turn)
    assert "Ada strikes back" in told and "Ada attacks Ogre 1 with Longsword" in told
    assert foe(turn).hp < foe(turn).max_hp
    assert (turn.actor_id, turn.action_used, turn.attacks_locked) == ("c2", True, True)


def test_only_once_a_round():
    turn = killer()
    assert "strikes back" in attacked(turn, MISS, MISS)
    assert "strikes back" not in attacked(turn, MISS, MISS)
    turn.state.encounter.reacted = []
    assert "strikes back" in attacked(turn, MISS, MISS)


@pytest.mark.parametrize("change", [
    lambda t: setattr(t.actor, "conditions", ["blinded"]),
    lambda t: setattr(t.actor, "conditions", ["paralyzed"]),
    lambda t: setattr(t.actor, "features", {"prey": ["colossus_slayer"]}),
    lambda t: setattr(t.actor, "effects", {"hidden": "yes"}),
    lambda t: setattr(t.state.encounter, "reacted", ["c1"]),
])
def test_when_nobody_strikes_back(change):
    turn = killer()
    change(turn)
    assert "strikes back" not in attacked(turn, MISS, MISS, MISS)


def test_small_or_burning_creatures_are_left_alone():
    assert "strikes back" not in attacked(killer("goblin"), MISS)
    assert MONSTERS["salamander"].size == "large"
    assert "strikes back" not in attacked(killer("salamander"), MISS, MISS)


def test_a_throw_from_afar_is_not_answered():
    turn = killer()
    foe(turn).engaged = foe(turn).opened = False
    told = attacked(turn, MISS)
    assert "from afar" in told and "strikes back" not in told


def test_a_grown_duergar_is_big():
    turn = killer("duergar")
    assert "strikes back" not in attacked(turn, MISS, MISS)
    foe(turn).large = True
    assert "strikes back" in attacked(turn, MISS, MISS)


def test_a_giant_that_falls_attacks_no_more():
    turn = killer("brown-bear")
    assert MONSTERS["brown-bear"].size == "large" and len(MONSTERS["brown-bear"].attacks) == 2
    foe(turn).hp = 1
    told = attacked(turn, MISS, HIT, 5)
    assert told.count("Brown Bear 1 attacks") == 1 and foe(turn).hp == 0


def test_it_takes_the_best_weapon_for_the_distance():
    told = attacked(killer(weapons=("longbow", "dagger", "longsword")), MISS, MISS, MISS)
    assert "with Longsword" in told and "disadvantage" not in told
    told = attacked(killer(weapons=("longbow",)), MISS, MISS, MISS)
    assert "with Longbow" in told and "disadvantage" in told
    assert "with Unarmed strike" in attacked(killer(weapons=()), MISS, MISS)
