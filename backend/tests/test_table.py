"""Companions, party chat, join codes and throwing things away."""

from uuid import uuid4

import pytest

from app.game import combat, companions
from app.game.engine import Intent, RestProposal
from app.game.rest import resolve_night
from app.llm.base import Step, ToolCall
from app.request_log import redact
from app.rules.character import RuleError, SlotPool
from app.rules.monsters import ALL_MONSTERS
from tests.conftest import ScriptedRng, auto_choices
from tests.test_game import Seat, client, fake, host_game, join  # noqa: F401 (fixtures)
from tests.test_rules import context, hero


def _wizard(level=5):
    wizard = hero("wizard", level=level)
    wizard.gold_cp = 5000
    wizard.spell_slots["3"] = SlotPool(max=2)
    return wizard


def _fight(character, enemy="ogre"):
    turn = context(character)
    turn.spawn_enemy(enemy)
    combat.sync(turn)
    return turn


def test_every_summoned_form_exists():
    for summon in companions.SUMMONS.values():
        assert summon.forms and set(summon.forms) <= set(ALL_MONSTERS)


def test_a_familiar_costs_materials_not_a_slot_and_recasting_replaces_it():
    turn = context(_wizard())
    companions.summon(turn, "find_familiar", "owl", "Pip")
    companions.summon(turn, "find_familiar", "frog")
    caster = turn.actor
    assert caster.gold_cp == 3000
    assert all(pool.used == 0 for pool in caster.spell_slots.values())
    familiar, = turn.state.companions
    assert familiar.monster == "frog" and not familiar.can_attack
    caster.gold_cp = 0
    with pytest.raises(RuleError, match="afford"):
        companions.summon(turn, "find_familiar", "cat")


def test_only_a_caster_who_knows_the_spell_can_summon():
    with pytest.raises(RuleError, match="does not know"):
        companions.summon(context(hero()), "find_familiar", "owl")
    with pytest.raises(RuleError, match="cannot summon"):
        companions.summon(context(_wizard()), "find_familiar", "ogre")
    with pytest.raises(RuleError, match="Companions panel"):
        context(_wizard()).resolve_intent(Intent(type="cast", spell="find_familiar"))


def test_a_familiar_left_alone_helps_and_cannot_be_told_to_attack():
    turn = context(_wizard())
    companions.summon(turn, "find_familiar", "owl")
    turn.spawn_enemy("ogre")
    combat.sync(turn)
    familiar, = turn.state.companions
    with pytest.raises(RuleError, match="cannot attack"):
        companions.command(turn.state, familiar.id, "attack", "ogre-1")
    companions.take_turn(turn, "c1")
    assert turn.enemy("ogre-1").vexed_by == ["c1"]
    assert turn.enemy("ogre-1").hp == 59


def _with_wolf():
    turn = _fight(hero())
    companions.add_ally(turn, "c1", "wolf", "Fang")
    return turn, turn.state.companions[0]


def test_a_companion_acts_on_its_own_when_its_owners_turn_ends():
    turn, _ = _with_wolf()
    turn.log.clear()
    turn.rng = ScriptedRng(fallback=15)
    combat.end_turn(turn)
    assert any(line.startswith("Fang attacks Ogre 1") for line in turn.log)
    assert turn.enemy("ogre-1").hp < 59


def test_a_command_is_followed_once():
    turn, wolf = _with_wolf()
    companions.command(turn.state, wolf.id, "hold", "")
    turn.log.clear()
    companions.take_turn(turn, "c1")
    assert turn.log == ["Fang holds back"]
    assert turn.state.companions[0].command is None


def test_enemies_can_bring_a_companion_down():
    turn, wolf = _with_wolf()
    turn.rng = ScriptedRng(fallback=18)
    turn.enemy_attack("ogre-1", wolf.id)
    assert turn.state.companions == []
    assert "is gone" in turn.log[-1]


def test_conjured_beasts_come_in_numbers_and_leave_with_the_fight():
    turn = _fight(hero("druid", level=5))
    companions.summon(turn, "conjure_animals", "wolf")
    assert len(turn.state.companions) == 8
    assert all(c.command.action == "hold" for c in turn.state.companions)
    turn.end_encounter("Done")
    assert turn.state.companions == []


def test_slow_spells_cannot_be_cast_in_a_fight():
    with pytest.raises(RuleError, match="too long"):
        companions.summon(_fight(_wizard()), "find_familiar", "owl")


def test_a_long_rest_ends_the_undead_and_heals_allies():
    turn = context(_wizard(), fallback=20)
    companions.summon(turn, "animate_dead", "zombie")
    companions.add_ally(turn, "c1", "mastiff")
    turn.state.companions[1].hp = 1
    resolve_night(turn, RestProposal(kind="long", proposed_by="c1"))
    ally, = turn.state.companions
    assert ally.kind == "ally" and ally.hp == ally.max_hp


def test_only_modest_creatures_join_and_only_two():
    turn = context(hero())
    with pytest.raises(RuleError, match="challenge"):
        companions.add_ally(turn, "c1", "troll")
    companions.add_ally(turn, "c1", "mastiff")
    companions.add_ally(turn, "c1", "Mastiff")
    names = [c.name for c in turn.state.companions]
    assert len(set(names)) == 2
    with pytest.raises(RuleError, match="already"):
        companions.add_ally(turn, "c1", "mastiff")


# --- through the API --------------------------------------------------------

def _url(seat, path):
    return f"/api/session/{seat.session_id}/{path}"


def test_players_chat_without_the_dm(client, fake):
    host = host_game(client)
    guest = join(client, host)
    sent = guest.call("POST", _url(guest, "chat"), json={"message": "Psst, <b>secret</b>"})
    assert sent.status_code == 201, sent.text
    messages = host.state()["chat"]
    assert [(m["name"], m["text"]) for m in messages] == [
        (sent.json()["name"], "Psst, <b>secret</b>")
    ]
    assert fake.prompts == []
    assert host.act().status_code == 200
    assert "secret" not in fake.prompts[-1]
    blank = host.call("POST", _url(host, "chat"), json={"message": "   "})
    assert blank.status_code == 422


def test_chat_is_limited_and_kept_out_of_the_log(client, fake):
    host = host_game(client)
    codes = [
        host.call("POST", _url(host, "chat"), json={"message": str(n)}).status_code
        for n in range(17)
    ]
    assert codes.count(201) == 15 and codes[-1] == 429
    assert redact({"message": "hello"}) == {"message": "[redacted]"}


def test_only_the_host_replaces_the_join_code(client, fake):
    host = host_game(client)
    guest = join(client, host)
    old = host.state()["session"]["join_code"]
    assert guest.call("POST", _url(guest, "join-code")).status_code == 403
    new = host.call("POST", _url(host, "join-code")).json()["session"]["join_code"]
    assert new != old
    stale = client.post("/api/session/join", json={"join_code": old, "player_name": "Eve"})
    assert stale.status_code == 404
    fresh = client.post("/api/session/join", json={"join_code": new, "player_name": "Ann"})
    assert fresh.status_code == 201
    assert guest.state()["session"]["join_code"] == new  # those already in stay


def test_a_player_throws_away_only_their_own_things(client, fake):
    host = host_game(client)
    guest = join(client, host)
    fake.script = [
        Step(tool_calls=[ToolCall("g", "grant_item", {
            "character_id": host.character_id, "name": "Candle", "quantity": 3,
            "item_type": "gear",
        })]),
        Step(text="You find candles."),
    ]
    assert host.act().status_code == 200
    candle = next(i for i in host.character()["items"] if i["name"] == "Candle")
    drop = "/api/character/items/drop"
    body = {"item_id": candle["id"], "quantity": 2}
    assert guest.call("POST", drop, json=body).status_code == 422
    assert host.call("POST", drop, json=body).status_code == 200
    left = next(i for i in host.character()["items"] if i["name"] == "Candle")
    assert left["quantity"] == 1
    assert host.call("POST", drop, json=body).status_code == 422


def test_throwing_away_armor_changes_armor_class(client, fake):
    host = host_game(client)
    before = host.character()
    shield = next(i for i in before["items"] if i["name"] == "Shield")
    response = host.call("POST", "/api/character/items/drop",
                         json={"item_id": shield["id"], "quantity": 1})
    assert response.status_code == 200, response.text
    assert host.character()["armor_class"] == before["armor_class"] - 2


def test_companions_are_saved_commanded_and_dismissed_by_the_right_people(client, fake):
    host = host_game(client)
    guest = join(client, host)
    body = {"character_id": guest.character_id, "creature": "wolf", "name": "Fang"}
    assert guest.call("POST", _url(guest, "companions"), json=body).status_code == 403
    added = host.call("POST", _url(host, "companions"), json=body)
    assert added.status_code == 201, added.text
    wolf, = guest.state()["companions"]
    assert wolf["name"] == "Fang" and wolf["hp"] == 11 and wolf["can_attack"]
    order = _url(guest, f"companions/{wolf['id']}/command")
    assert guest.call("PUT", order, json={"action": "hold"}).status_code == 200
    assert host.call("PUT", order, json={"action": "auto"}).status_code == 403
    assert host.act(action_id=uuid4().hex).status_code == 200
    assert '"creature":"Wolf"' in fake.prompts[-1]
    gone = _url(host, f"companions/{wolf['id']}")
    assert host.call("DELETE", gone).status_code == 200
    assert guest.state()["companions"] == []


def test_summoning_is_a_story_event(client, fake):
    response = client.post(
        "/api/session/new", json={"title": "Tower", "player_name": "Host"}
    )
    host = Seat(client, response.json())
    spells = auto_choices("wizard")["spells"]
    host.make_character("wizard", spells=[*spells[:-1], "find_familiar"])
    fake.script = [Step(text="An owl settles on your shoulder.")]
    found = host.call("POST", _url(host, "companions/summon"),
                      json={"spell": "find_familiar", "form": "owl"})
    assert found.status_code == 200, found.text
    snapshot = found.json()
    assert snapshot["companions"][0]["creature"] == "Owl"
    assert snapshot["turns"][-1]["intent"] == {"type": "summon"}
