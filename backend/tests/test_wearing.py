"""Wearing things in play: fights, monsters' hits and spells, charges, and the limits on
what the Dungeon Master gives away."""

import pytest

from app.game import combat, loot, magic
from app.game.dm import DMContext, build_prompt
from app.game.engine import Intent, TurnContext
from app.rules import gear
from app.rules.character import RuleError
from tests.conftest import ScriptedRng
from tests.test_enemy_magic import FAIL, HOLD, acts, fight
from tests.test_game import client, fake, host_game  # noqa: F401 (fixtures)
from tests.test_gear import carry, owner
from tests.test_magic import active, again, log
from tests.test_rules import context, hero


def ready(*names, class_name="fighter", enemies=("ogre",), worn=True, level=5, **scores):
    """A character who wears (or only carries) these things, in a fight if there are enemies."""
    turn = fight(*enemies, class_name=class_name, level=level) if enemies else (
        context(hero(class_name, level=level)))
    actor = turn.actor
    actor.items = []
    actor.abilities = {**actor.abilities, **scores}
    for name in names:
        carry(actor, name)
        item = actor.items[-1]
        if worn and item.place:
            actor.put_on(item.id)
    actor.refit(actor.lent_hp)
    return again(turn)


def struck(turn, *rolls, fallback=1):
    turn._enemies_acted.clear()
    turn.log.clear()
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    before = turn.actor.hp
    turn.enemy_attack(turn.state.encounter.enemies[0].id, "c1")
    return before - turn.actor.hp


# --- in a fight -----------------------------------------------------------------

def test_a_shield_takes_the_action_and_nothing_else_goes():
    turn = ready("Shield", "Chain Mail", "Gold ring", worn=False)
    for name in ("Chain Mail", "Gold ring"):
        with pytest.raises(RuleError, match="only a shield"):
            turn.wear(name, True)
    assert not turn.action_used
    assert turn.wear("Shield", True) and turn.action_used
    with pytest.raises(RuleError, match="already used"):
        turn.wear("Shield", False)


def test_outside_a_fight_it_is_free():
    turn = ready("Shield", "Chain Mail", worn=False, enemies=())
    assert not turn.wear("Shield", True) and not turn.wear("Chain Mail", True)
    assert not turn.action_used and "puts on Chain Mail" in log(turn)


def test_real_armor_ends_mage_armor():
    turn = ready("Elven Chain", worn=False, class_name="wizard", enemies=())
    turn.cast("mage_armor", 1, None)
    turn.wear("Elven Chain", True)
    assert not active(turn) and "Mage Armor ends" in log(turn)


@pytest.mark.parametrize("words, worn", [
    ("I put on my chain mail and look around.", True),
    ("Before we go, I'll don the Chain Mail.", True),
    ("I don't wear chain mail.", False),
    ("I look at the chain mail.", False),
    ("The guard says: put on the chain mail!", False),
])
def test_saying_it_does_it(words, worn):
    turn = ready("Chain Mail", "Torch", worn=False, enemies=())
    turn.dress_as_told(words)
    assert turn.actor.find_item("Chain Mail").worn == worn


def test_words_that_fit_two_things_or_none_do_nothing():
    turn = ready("Gold ring", "Silver ring", worn=False, enemies=())
    turn.dress_as_told("I put on my gold ring and my silver ring")
    turn.dress_as_told("I put on my crown")
    assert not any(i.worn for i in turn.actor.items) and not turn.log


def test_a_refusal_in_words_is_told():
    turn = ready("Plate Armor", worn=False, enemies=(), class_name="wizard")
    turn.dress_as_told("I put on the plate armor")
    assert "not trained" in log(turn)


# --- hits on someone who wears magic ----------------------------------------------

def test_resistance_halves_only_its_own_kind():
    turn = ready("Ring of Fire Resistance")
    actor = turn.actor
    before = actor.hp
    turn.harm(actor, [(10, "fire"), (6, "piercing")])
    assert before - actor.hp == 11
    turn.harm(actor, [(10, "")])
    assert before - actor.hp == 21


def test_rage_halves_the_physical_part_of_a_mixed_hit():
    turn = ready()
    turn.actor.effects = {"raging": True}
    before = turn.actor.hp
    turn.harm(turn.actor, [(10, "piercing"), (8, "fire")])
    assert before - turn.actor.hp == 13


def test_poison_and_the_periapt():
    turn = ready("Periapt of Proof against Poison", enemies=("giant_spider",))
    before = turn.actor.hp
    turn.harm(turn.actor, [(10, "poison")])
    assert turn.actor.hp == before
    struck(turn, 15)
    assert "does nothing" in log(turn) and "poisoned" not in turn.actor.conditions


def test_adamantine_turns_critical_hits_into_hits():
    plain = struck(ready("Plate Armor"), 20, fallback=4)
    safe = struck(ready("Adamantine Armor (Plate Armor)"), 20, fallback=4)
    assert 0 < safe < plain


def test_a_cloak_of_displacement_works_until_it_is_torn_through():
    turn = ready("Cloak of Displacement")
    enemy = turn.state.encounter.enemies[0]
    assert turn.enemy_attack_mode(enemy, "c1") == "disadvantage"
    assert struck(turn, 19, 19) > 0
    assert turn.enemy_attack_mode(enemy, "c1") == "none"
    turn.state.encounter.current = next(
        n for n, e in enumerate(turn.state.encounter.order) if e.id == "c1")
    turn.rng = ScriptedRng(fallback=1)
    combat.end_turn(turn)
    assert "located" not in turn.actor.effects or turn.actor.hp < 60


def test_the_brooch_stops_magic_missile():
    turn = ready("Brooch of Shielding")
    turn.blast([turn.actor], "", 0, 12, "force", False, spell="magic_missile")
    assert "brooch stops" in log(turn) and turn.actor.hp == 60


def test_saves_against_spells_have_advantage_but_not_against_breath():
    turn = ready("Mantle of Spell Resistance")
    for spell, dealt in (("fireball", 5), ("", 10)):
        turn.rng = ScriptedRng(2, 19)
        before = turn.actor.hp
        turn.blast([turn.actor], "dex", 15, 10, "fire", True, spell=spell)
        assert before - turn.actor.hp == dealt, spell


def test_free_action_against_hold_person():
    held = acts(ready(enemies=("cult_fanatic",)), FAIL)
    if "paralyzed" in held.actor.conditions:  # the fanatic opens with Hold Person
        free = acts(ready("Ring of Free Action", enemies=("cult_fanatic",)), FAIL)
        assert "paralyzed" not in free.actor.conditions and "cannot hold" in log(free)
    else:
        pytest.fail(log(held))


# --- magic weapons -----------------------------------------------------------------

def swing(weapon, *rolls, enemy="ogre", class_name="fighter", charges=0, fallback=3, **scores):
    turn = ready(weapon, enemies=(enemy,), class_name=class_name, level=1, **scores)
    foe = turn.state.encounter.enemies[0]
    foe.hp = foe.max_hp = 200
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    turn.attack(foe.id, weapon, charges=charges)
    return turn, 200 - foe.hp


def test_a_plus_weapon_hits_and_hurts_more():
    plain, dealt = swing("Longsword", 12)
    magical, more = swing("Longsword, +2", 12)
    assert more == dealt + 2
    for turn, name in ((plain, "Longsword"), (magical, "Longsword, +2")):
        from app.rules.sheet import sheet_figures
        shown = next(a for a in sheet_figures(turn.actor)["attacks"] if a["name"] == name)
        assert f"d20 [12] + {shown['to_hit']}" in log(turn) or str(shown["to_hit"]) in log(turn)


def test_extra_dice_and_what_they_work_against():
    _, plain = swing("Greatsword", 15)
    _, burning = swing("Flame Tongue (Greatsword)", 15)
    assert burning == plain + 6
    _, ogre = swing("Giant Slayer (Greatsword)", 15)
    _, goblin = swing("Giant Slayer (Greatsword)", 15, enemy="goblin")
    assert ogre == plain + 1 + 6 and goblin == plain + 1


def test_an_unattuned_weapon_is_only_a_weapon():
    turn = ready("Flame Tongue (Longsword)", worn=False)
    assert turn.weapon_power(turn.actor.items[0]) == gear.NOTHING


def test_critical_dice_are_not_doubled():
    _, plain = swing("Longsword", 20)
    _, vicious = swing("Vicious Weapon (Longsword)", 20)
    assert vicious == plain + 6


def test_a_staff_spends_charges_on_its_hit():
    turn, dealt = swing("Staff of Striking", 15, charges=3)
    _, plain = swing("Staff of Striking", 15)
    staff = turn.actor.find_item("Staff of Striking")
    assert dealt == plain + 9 and staff.charges_left == 7
    miss, _ = swing("Staff of Striking", 1, charges=3)
    assert miss.actor.find_item("Staff of Striking").charges_left == 10
    with pytest.raises(RuleError, match="at most 3"):
        swing("Staff of Striking", 15, charges=4)
    with pytest.raises(RuleError, match="no charges to spend"):
        swing("Longsword", 15, charges=1)


# --- wands and staffs ----------------------------------------------------------------

def test_a_wand_casts_with_its_own_numbers():
    turn = ready("Wand of Fireballs", class_name="wizard", enemies=("ogre", "ogre"))
    slots = turn.actor.spell_slots["3"].used
    turn.rng = ScriptedRng(5, 5, fallback=3)
    turn.resolve_intent(Intent(type="use_item", item="Wand of Fireballs", charges=2))
    assert "vs DC 15" in log(turn) and "(Wand of Fireballs, 2 charges)" in log(turn)
    assert all(e.hp < e.max_hp for e in turn.state.encounter.enemies)
    assert turn.actor.find_item("Wand of Fireballs").charges_left == 5
    assert turn.actor.spell_slots["3"].used == slots and turn.action_used


def test_a_fighter_can_use_a_wand_of_magic_missiles_without_attuning():
    turn = ready("Wand of Magic Missiles")
    turn.use_item("Wand of Magic Missiles", "ogre-1", charges=3)
    assert turn.actor.items[0].charges_left == 4 and turn.enemy("ogre-1").hp < 59


def test_a_wand_must_be_attuned_and_charged():
    turn = ready("Wand of Web", class_name="wizard", worn=False)
    with pytest.raises(RuleError, match="Attune to"):
        turn.use_item("Wand of Web", None)
    turn.actor.put_on("Wand of Web")
    with pytest.raises(RuleError, match="too many"):
        turn.use_item("Wand of Web", None, charges=2)
    with pytest.raises(RuleError, match="does not hold"):
        turn.use_item("Wand of Web", None, "fireball")
    turn.actor.items[0].charges_used = 7
    with pytest.raises(RuleError, match="no charges left"):
        turn.use_item("Wand of Web", None)
    assert not turn.action_used


def test_the_wearer_concentrates_on_an_items_spell():
    turn = ready("Wand of Web", class_name="wizard")
    turn.rng = ScriptedRng(fallback=2)
    turn.use_item("Wand of Web", None)
    assert magic.concentration_of(turn.state, "c1").spell == "web"
    turn.stop_concentrating()
    assert not active(turn)


def test_a_staff_of_healing_heals_by_its_bearer():
    turn = ready("Staff of Healing", class_name="cleric", wis=16)
    turn.actor.hp = 10
    turn.rng = ScriptedRng(fallback=4)
    turn.use_item("Staff of Healing", "c1", "cure_wounds", 2)
    assert turn.actor.hp == 10 + 4 * 4 + 3  # 2d8 for each level


def test_paralysis_and_the_ram():
    turn = ready("Wand of Paralysis", class_name="wizard")
    turn.rng = ScriptedRng(2)
    turn.use_item("Wand of Paralysis", "ogre-1")
    assert turn.under("ogre-1", "loses_turn") and "con save" in log(turn)
    turn = ready("Ring of the Ram")
    turn.rng = ScriptedRng(12, fallback=5)
    turn.use_item("Ring of the Ram", "ogre-1", charges=3)
    assert turn.enemy("ogre-1").hp == 59 - 30


@pytest.mark.parametrize("rolled, left", [(1, []), (2, ["Wand of Web"])])
def test_the_last_charge_may_destroy_a_wand(rolled, left):
    turn = ready("Wand of Web", class_name="wizard")
    turn.actor.items[0].charges_used = 6
    turn.rng = ScriptedRng(rolled, fallback=2)
    turn.use_item("Wand of Web", None)
    assert [i.name for i in turn.actor.items] == left


def test_a_spent_staff_of_power_keeps_its_bonus():
    turn = ready("Staff of Power", class_name="wizard")
    turn.actor.items[0].charges_used = 19
    armor = turn.actor.armor_class
    turn.rng = ScriptedRng(1, fallback=3)
    turn.use_item("Staff of Power", "ogre-1", "magic_missile")
    assert [i.name for i in turn.actor.items] == ["Quarterstaff, +2"]
    assert turn.actor.armor_class == armor - 2


def test_beads_run_out_and_a_second_wand_steps_in():
    turn = ready("Necklace of Fireballs")
    turn.actor.items[0].properties = {"charges": 1}
    turn.use_item("Necklace of Fireballs", None)
    assert not turn.actor.items and "used up" in log(turn)
    turn = ready("Wand of Magic Missiles")
    turn.actor.items[0].charges_used = 7
    carry(turn.actor, "Wand of Magic Missiles")
    turn.use_item("Wand of Magic Missiles", "ogre-1")
    assert [i.charges_left for i in turn.actor.items] == [0, 6]


def test_a_pearl_of_power_returns_a_slot():
    turn = ready("Pearl of Power", class_name="wizard")
    with pytest.raises(RuleError, match="no spent spell slot"):
        turn.use_item("Pearl of Power", None)
    turn.actor.spend_slot(1)
    turn.actor.spend_slot(3)
    turn.use_item("Pearl of Power", None)
    assert turn.actor.spell_slots["3"].used == 0 and turn.actor.spell_slots["1"].used == 1


def test_other_charges_are_counted_and_told():
    turn = ready("Medallion of Thoughts", enemies=())
    turn.use_item("Medallion of Thoughts", None)
    assert "2 of 3 charges left" in log(turn) and "story" in log(turn)
    with pytest.raises(RuleError, match="no automatic effect"):
        again(ready("Torch", enemies=())).use_item("Torch", None)


def test_a_long_rest_returns_charges():
    turn = ready("Wand of Web", "Circlet of Blasting", "Staff of Withering", class_name="wizard",
                 enemies=(), worn=False)
    for item in turn.actor.items:
        item.charges_used = item.charges_max
    turn.rng = ScriptedRng(3, 2)
    turn.recharge(turn.actor)
    assert [i.charges_left for i in turn.actor.items] == [4, 1, 2]


# --- finding and giving --------------------------------------------------------------

def give(name, level=1, human=False, fallback=1):
    turn = ready(enemies=(), level=level)
    turn.human_dm, turn.rng = human, ScriptedRng(fallback=fallback)
    turn.grant_item("c1", name, 1, "gear")
    return turn.actor.items[-1]


def test_the_ai_gives_magic_only_by_level():
    assert give("Longsword +1").properties["damage"] == "1d8"
    for name, level in (("Holy Avenger", 5), ("Staff of Healing", 1), ("Armor, +2", 4)):
        with pytest.raises(RuleError, match="too powerful"):
            give(name, level)
    assert give("Staff of Healing", 3).name == "Staff of Healing"
    assert give("Holy Avenger", human=True).name == "Holy Avenger (Greatsword)"


def test_what_is_given_and_found_is_a_real_thing():
    assert give("Weapon, +1").name.endswith(", +1")
    assert give("Ring of Resistance", 3).name == "Ring of Acid Resistance"
    assert give("Weapon, +1").item_type == "weapon"


def test_loot_holds_no_unnamed_families():
    turn = ready(enemies=())
    from app.rules import items
    for item in items.magic_finds("rare"):
        found = gear.concrete(item, turn.die, lambda dice: 3)
        loot._add(turn, found)
    names = [i.name for i in turn.state.loot.items]
    assert not any(n in ("Armor, +1", "Weapon, +2", "Ring of Resistance") for n in names)


def test_the_model_sees_what_is_worn():
    turn = ready("Chain Mail", "Gold ring", enemies=())
    turn.actor.take_off("Gold ring")
    prompt = build_prompt(DMContext(provider=None, model="", turn=turn, title="t"), "I look")
    assert "Chain Mail (worn)" in prompt and "Gold ring (worn)" not in prompt


# --- over the network -------------------------------------------------------------------

def test_the_endpoint_dresses_only_your_own_character(client):  # noqa: F811
    seat = host_game(client)
    me = seat.character()
    suit = next(i for i in me["items"] if i["worn"])  # the shield they bought
    turns = len(seat.state()["turns"])

    def wear(item_id, worn):
        return seat.call("POST", "/api/character/items/wear", json={"item_id": item_id, "worn": worn})

    assert wear(suit["id"], False).status_code == 200
    after = seat.character()
    assert after["armor_class"] < me["armor_class"]
    assert not next(i for i in after["items"] if i["name"] == suit["name"])["worn"]
    assert len(seat.state()["turns"]) == turns  # no entry in the story for this
    assert wear(suit["id"], True).status_code == 200
    assert seat.character()["armor_class"] == me["armor_class"]
    assert wear(suit["id"], True).status_code in (400, 409, 422)
    assert wear("nothing", True).status_code in (400, 404, 409, 422)
