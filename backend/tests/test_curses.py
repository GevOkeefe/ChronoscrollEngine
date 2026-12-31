"""Cursed items: hidden until they strike, hard to be rid of, and what each one does."""

import json

import pytest

from app.game import abilities, magic
from app.game.dm import DMContext, build_prompt
from app.game.engine import GameState, Intent, TurnContext
from app.game.repository import _described, character_view
from app.rules import gear, items
from app.rules.character import Character, RuleError
from app.rules.monsters import ALL_MONSTERS, Attack
from app.rules.sheet import sheet_figures
from tests.conftest import ScriptedRng
from tests.test_enemy_magic import acts
from tests.test_game import client, fake  # noqa: F401 (fixtures)
from tests.test_gear import carry
from tests.test_human_dm import _tool, table  # noqa: F401 (fixture)
from tests.test_ledger import entry, settle
from tests.test_magic import again, log
from tests.test_rules import hero, item
from tests.test_wearing import ready, struck

AXE = "Berserker Axe (Greataxe)"
ARMOR = "Armor of Vulnerability"
SHIELD = "Shield of Missile Attraction"
CURSED = (AXE, "Demon Armor", ARMOR, SHIELD)
ARROW = Attack("Longbow", 20, (("1d8", "piercing"),), ranged=True)


def shot(turn, target, *rolls, fallback=8):
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    return turn.strike(turn.state.encounter.enemies[0], ARROW, target, "none")


# --- the data, and keeping it secret ------------------------------------------------

def test_the_table_covers_every_playable_cursed_item():
    told = {n for n, r in items.MAGIC_ITEMS.items() if "***Curse.***" in "\n".join(r["desc"])}
    assert told == set(gear.CURSES)


@pytest.mark.parametrize("name", CURSED)
def test_a_curse_is_hidden_until_it_is_known(name):
    turn = ready(name, enemies=())
    mine = turn.actor.items[0]
    views = [character_view(turn.actor)["items"][0], _described(mine)]
    assert [view.pop("curse") for view in views] == ["", ""]
    before = json.dumps(views).lower()
    prompt = build_prompt(DMContext(provider=None, model="", turn=turn, title="t"), "I look")
    assert "curse" not in before and "(cursed)" not in prompt
    turn.reveal_curse(mine)
    after = character_view(turn.actor)["items"][0]
    assert after["curse"] == mine.gear.curse.about and "Curse." in after["description"]
    prompt = build_prompt(DMContext(provider=None, model="", turn=turn, title="t"), "I look")
    assert "(cursed)" in prompt


def test_the_pile_of_loot_keeps_the_secret():
    turn = ready(enemies=())
    from app.game import loot
    loot._add(turn, gear.concrete(items.magic_item(ARMOR), turn.die, lambda dice: 1))
    seen = _described(turn.state.loot.items[0])
    assert seen["curse"] == "" and "curse" not in json.dumps(seen["description"]).lower()


# --- staying on ----------------------------------------------------------------------

@pytest.mark.parametrize("name", CURSED)
def test_it_does_not_come_off(name):
    turn = ready(name, enemies=())
    mine = turn.actor.items[0]
    assert not turn.wear(name, False)
    assert mine.worn and mine.curse_known and turn.curse_shown
    assert "is cursed" in log(turn) and "does not come off" in log(turn)
    with pytest.raises(RuleError, match="without Remove Curse"):
        turn.wear(name, False)


def test_nothing_takes_its_place():
    turn = ready(ARMOR, enemies=())
    carry(turn.actor, "Chain Mail")
    assert not turn.wear("Chain Mail", True)
    assert [i.name for i in turn.actor.items if i.worn] == [ARMOR]


def test_trying_to_put_the_shield_away_in_a_fight_costs_no_action():
    turn = ready(SHIELD)
    assert not turn.wear(SHIELD, False) and not turn.action_used


def test_a_cursed_thing_in_the_pack_is_free():
    turn = ready(AXE, worn=False, enemies=())
    assert turn.actor.cursed_by() is None and not turn.clings(turn.actor.items[0])


def test_it_cannot_be_sold_but_the_dungeon_master_can_take_it():
    turn = ready(AXE, enemies=())
    text = "You hand your Berserker Axe (Greataxe) to the smith."
    settle(turn, text, [entry(text, what=AXE, direction="out", quantity=1)])
    assert turn.actor.items and turn.actor.items[0].curse_known
    turn.take_item("c1", AXE, 1)
    assert not turn.actor.items


@pytest.mark.parametrize("scroll", [False, True])
def test_remove_curse_frees_the_wearer(scroll):
    turn = ready("Demon Armor", AXE, class_name="wizard", enemies=("ogre",), worn=False)
    for mine in turn.actor.items:
        mine.worn = True  # a wizard is not trained for these
    turn.actor.refit(0)
    turn.actor.effects = {"berserk": "yes"}
    turn.state.encounter.enemies.clear()
    if scroll:
        carry(turn.actor, "Spell Scroll (Remove Curse)")
        turn.use_item("Spell Scroll (Remove Curse)", None)
    else:
        turn.actor.spells = [*turn.actor.spells, "remove_curse"]
        turn.cast("remove_curse", 3, "c1")
    assert not any(i.worn for i in turn.actor.items) and turn.actor.effects == {}
    assert all(i.curse_known for i in turn.actor.items if i.gear.curse)
    assert turn.actor.armor_class == turn.actor.unarmored_class()


def test_without_a_curse_the_spell_is_the_storys():
    turn = ready(class_name="wizard", enemies=())
    turn.actor.spells = [*turn.actor.spells, "remove_curse"]
    turn.cast("remove_curse", 3, "c1")
    assert "plays out in the story" in log(turn)


# --- what they do --------------------------------------------------------------------

def test_the_axe_is_jealous():
    turn = ready(AXE)
    turn.actor.items.append(item("dagger"))
    again(turn, 18, 2).attack("ogre-1", turn.actor.items[1].id)
    assert "miss" in log(turn) and turn.actor.items[0].curse_known
    again(turn, 18, 2).attack("ogre-1", AXE)
    assert "hit" in log(turn)


def test_a_wound_may_drive_its_owner_berserk():
    turn = ready(AXE)
    turn.actor.items.append(item("dagger"))
    struck(turn, 19, 1, 1, 19)
    assert "berserk" not in turn.actor.effects
    struck(turn, 19, 1, 1, 2)
    assert turn.actor.effects["berserk"] and "goes berserk" in log(turn)
    again(turn)
    for refused in (
        Intent(type="attack", target_id="ogre-1", item=turn.actor.items[1].id),
        Intent(type="attack", target_id="ogre-1", item="Unarmed"),
        Intent(type="cast", spell="light"), Intent(type="check", skill="stealth"),
    ):
        with pytest.raises(RuleError, match="can only attack with Berserker Axe"):
            turn.resolve_intent(refused)
    turn.resolve_intent(Intent(type="attack", target_id="ogre-1"))  # it picks the axe
    assert "with Berserker Axe" in log(turn)
    turn.end_encounter("over")
    assert "berserk" not in turn.actor.effects


def test_a_berserk_fighter_may_surge_and_hold_back():
    turn = ready(AXE)
    turn.actor.effects = {"berserk": "yes"}
    assert not abilities.use(turn, "action_surge")
    turn.actor.conditions = ["paralyzed"]
    turn.resolve_intent(Intent(type="pass"))
    assert turn.action_used


def test_berserk_and_known_survive_a_reload():
    turn = ready(AXE)
    struck(turn, 19, 1, 1, 2)
    saved = Character.model_validate(json.loads(turn.actor.model_dump_json()))
    state = GameState(characters={"c1": saved}, encounter=turn.state.encounter)
    fresh = TurnContext(state, "c1", ScriptedRng())
    assert fresh.berserk_with(fresh.actor).name == AXE and saved.items[0].curse_known


def test_demon_armor_strikes_and_hates_demons():
    turn = ready("Demon Armor", enemies=("quasit", "ogre"))
    fist = next(a for a in sheet_figures(turn.actor)["attacks"] if a["name"] == "Unarmed strike")
    assert fist["damage"].startswith("1d8")
    quasit, ogre = turn.state.encounter.enemies
    quasit.hp = quasit.max_hp = 50
    again(turn, 18, 2).attack(quasit.id, "Unarmed")
    assert "[18, 2] (disadvantage)" in log(turn) and turn.actor.items[0].curse_known
    again(turn, 18, 2, fallback=5).attack(ogre.id, "Unarmed")
    assert "disadvantage" not in log(turn)
    turn.rng = ScriptedRng(18, 2)
    assert turn.check(turn.actor, "con", save=True, foe=quasit).natural == 2
    turn.rng = ScriptedRng(18, 2)
    assert turn.check(turn.actor, "con", save=True, foe=ogre).natural == 18


def test_the_data_knows_its_demons():
    assert {k for k, m in ALL_MONSTERS.items() if m.subtype == "demon"} >= {"quasit", "dretch"}


def test_armor_of_vulnerability_halves_one_kind_and_doubles_two():
    found = gear.concrete(items.magic_item(ARMOR), lambda n: 2, lambda dice: 1)
    assert found.properties["resists"] == "piercing"
    turn = ready(enemies=("ogre",))
    mine = turn.actor.add_item(found.name, 1, found.item_type, dict(found.properties))
    turn.actor.put_on(mine.id)
    assert "half piercing damage" in gear.works(ARMOR, "armor", "piercing").lower()
    assert turn.harm(turn.actor, [(10, "piercing")])[1] == 5 and not mine.curse_known
    assert turn.harm(turn.actor, [(10, "slashing"), (4, "fire")])[1] == 24 and mine.curse_known
    turn.actor.effects = {"raging": "yes"}  # halved, then doubled
    assert turn.harm(turn.actor, [(11, "slashing")])[1] == 10


def test_unknown_kinds_of_resistance_are_not_believed():
    turn = ready(ARMOR, enemies=())
    turn.actor.items[0].properties["resists"] = "fire"
    assert turn.actor.worn.resists == {"slashing"}


def test_the_shield_draws_arrows_and_halves_them():
    turn = ready(SHIELD)
    turn.state.characters["c2"] = hero(character_id="c2")
    friend, before = turn.state.characters["c2"], turn.actor.hp
    shot(turn, friend, 15)
    assert friend.hp == friend.max_hp and before - turn.actor.hp == 4
    assert "turns in the air" in log(turn) and turn.actor.items[0].curse_known
    turn.actor.hp = 0  # the fallen draw nothing
    shot(turn, friend, 15, fallback=2)
    assert friend.hp < friend.max_hp


def test_ordinary_blows_go_where_they_were_aimed():
    turn = ready(SHIELD)
    turn.state.characters["c2"] = hero(character_id="c2")
    turn.state.characters["c2"].hp = 10
    acts(turn, 19, target="c2")
    assert "turns in the air" not in log(turn)


# --- over the network ----------------------------------------------------------------

def test_dropping_it_shows_the_curse_and_tells_the_story(table):  # noqa: F811
    host, dm = table
    assert _tool(dm, "grant_item", character_id=host.character_id, name=AXE, quantity=1,
                 item_type="weapon").status_code == 200

    def axe():
        return next(i for i in host.character()["items"] if i["name"] == AXE)

    def tries(path, **body):
        return host.call("POST", f"/api/character/items/{path}", json=body)

    assert axe()["curse"] == ""
    assert tries("wear", item_id=axe()["id"], worn=True).status_code == 200
    turns = len(host.state()["turns"])
    assert tries("drop", item_id=axe()["id"], quantity=1).status_code == 200
    assert axe()["worn"] and "berserk" in axe()["curse"]
    last = host.state()["turns"]
    assert len(last) == turns + 1 and "is cursed" in last[-1]["narrative"]
    for path, body in (("drop", {"quantity": 1}), ("wear", {"worn": False})):
        refused = tries(path, item_id=axe()["id"], **body)
        assert refused.status_code == 422 and "Remove Curse" in refused.text


def test_taking_it_off_shows_the_curse_too(table):  # noqa: F811
    host, dm = table
    _tool(dm, "grant_item", character_id=host.character_id, name=AXE, quantity=1,
          item_type="weapon")
    mine = next(i for i in host.character()["items"] if i["name"] == AXE)
    for worn in (True, False):
        assert host.call("POST", "/api/character/items/wear", json={
            "item_id": mine["id"], "worn": worn}).status_code == 200
    assert "does not come off" in host.state()["turns"][-1]["narrative"]


def test_the_effects_of_a_curse_are_not_spells():
    assert not magic.view(ready(AXE).state)
