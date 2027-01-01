"""A person running the game in the AI's place."""

import pytest

from app.game import combat
from app.llm.base import Step, ToolCall
from tests.test_game import client, fake, host_game, join, receive_until  # noqa: F401
from tests.test_rules import context, hero


def _url(seat, path=""):
    return f"/api/session/{seat.session_id}/dm{path}"


def _player_id(seat):
    return seat.player_id


def _hand_over(host, to, auto=False):
    response = host.call("POST", _url(host), json={
        "player_id": _player_id(to), "auto_monsters": auto,
    })
    assert response.status_code == 200, response.text
    return response.json()


def _tool(dm, tool, **args):
    return dm.call("POST", _url(dm, "/act"), json={"tool": tool, "args": args})


def _active(state):
    encounter = state["encounter"]
    return encounter["order"][encounter["current"]]["id"]


@pytest.fixture
def table(client, fake):
    """A host and a guest, with the guest as Dungeon Master."""
    host = host_game(client)
    guest = join(client, host)
    _hand_over(host, guest)
    return host, guest


def test_only_the_host_appoints_the_dm(client, fake):
    host = host_game(client)
    guest = join(client, host)
    body = {"player_id": _player_id(guest)}
    assert guest.call("POST", _url(guest), json=body).status_code == 403
    assert _hand_over(host, guest)["session"]["dm_player_id"] == body["player_id"]
    back = host.call("POST", _url(host), json={"player_id": None})
    assert back.json()["session"]["dm_player_id"] is None


def test_the_ai_is_not_asked_and_the_action_waits_for_the_dm(table, fake):
    host, dm = table
    done = host.act("I search for tracks")
    assert done.status_code == 200, done.text
    assert done.json()["narrative"] == "" and fake.prompts == []
    turn = host.state()["turns"][-1]
    assert turn["provider_id"] == "human"

    reply = {"text": "You find boot prints.", "turn_id": turn["id"]}
    assert host.call("POST", _url(host, "/narrate"), json=reply).status_code == 403
    answered = dm.call("POST", _url(dm, "/narrate"), json=reply)
    assert answered.status_code == 200, answered.text
    assert answered.json()["turns"][-1]["narrative"] == "You find boot prints."
    assert dm.call("POST", _url(dm, "/narrate"), json=reply).status_code == 409


def test_the_dm_can_write_unprompted(table, fake):
    _, dm = table
    told = dm.call("POST", _url(dm, "/narrate"), json={"text": "Night falls."})
    entry = told.json()["turns"][-1]
    assert entry["character_id"] is None and entry["narrative"] == "Night falls."


def test_declared_dice_are_still_rolled_by_the_server(table, fake):
    host, _ = table
    done = host.act(intent={"type": "check", "skill": "athletics"}).json()
    assert any("athletics check" in line for line in done["turn"]["log"])


def test_the_toolbox_changes_the_game_without_the_ai_limits(table, fake):
    host, dm = table
    before = host.character()["gold_cp"]
    assert _tool(dm, "change_gold", character_id=host.character_id,
                 amount_gp=500, reason="A king's reward").status_code == 200
    assert host.character()["gold_cp"] == before + 50000
    spawned = _tool(dm, "spawn_enemy", monster="troll", count=2)
    assert spawned.status_code == 200, spawned.text
    assert len(spawned.json()["encounter"]["enemies"]) == 2
    story = spawned.json()["turns"][-1]
    assert "joins the fight" in story["narrative"] and "(id" not in story["narrative"]


def test_the_toolbox_is_the_dms_alone_and_reports_mistakes(table, fake):
    host, dm = table
    assert _tool(host, "spawn_enemy", monster="goblin").status_code == 403
    wrong = _tool(dm, "spawn_enemy", monster="gazebo")
    assert wrong.status_code == 422 and "Unknown monster" in wrong.json()["detail"]
    assert _tool(dm, "player_attack", target_id="x").status_code == 422


def _pass_until(host, dm, wanted):
    """Spawn a goblin and pass turns until it is the wanted combatant's."""
    state = _tool(dm, "spawn_enemy", monster="goblin").json()
    for _ in range(6):
        active = _active(state)
        if active == wanted:
            return state
        if active == "goblin-1":
            state = dm.call("POST", _url(dm, "/monster"),
                            json={"enemy_id": "goblin-1", "action": "hold"}).json()
            continue
        seat = host if active == host.character_id else dm
        assert seat.act(intent={"type": "pass"}).status_code == 200
        state = seat.state()
    raise AssertionError(f"{wanted} never got a turn")


def test_the_dm_chooses_what_a_monster_does(table, fake):
    host, dm = table
    _pass_until(host, dm, "goblin-1")
    assert host.act().status_code == 409
    body = {"enemy_id": "goblin-1", "action": "attack", "target_id": host.character_id}
    assert host.call("POST", _url(host, "/monster"), json=body).status_code == 403
    played = dm.call("POST", _url(dm, "/monster"), json=body)
    assert played.status_code == 200, played.text
    state = played.json()
    log = " ".join(state["turns"][-1]["log"])
    assert "Goblin 1 attacks Ada fighter" in log
    assert _active(state) != "goblin-1"
    assert dm.call("POST", _url(dm, "/monster"), json=body).status_code == 409


@pytest.mark.parametrize("action", ["auto", "hold"])
def test_a_monster_can_attack_at_random_or_hold_back(table, fake, action):
    host, dm = table
    _pass_until(host, dm, "goblin-1")
    played = dm.call("POST", _url(dm, "/monster"),
                     json={"enemy_id": "goblin-1", "action": action})
    assert played.status_code == 200, played.text
    log = " ".join(played.json()["turns"][-1]["log"])
    assert ("attacks" if action == "auto" else "holds back") in log


def test_automatic_attacks_play_the_waiting_monster(table, fake):
    host, dm = table
    _pass_until(host, dm, "goblin-1")
    # The DM may change this setting, though not appoint someone else.
    changed = dm.call("POST", _url(dm), json={
        "player_id": _player_id(dm), "auto_monsters": True,
    })
    assert changed.status_code == 200, changed.text
    assert not changed.json()["encounter"]["manual"]
    assert _active(changed.json()) != "goblin-1"
    stolen = dm.call("POST", _url(dm), json={"player_id": _player_id(host)})
    assert stolen.status_code == 403


def test_a_described_action_in_a_fight_waits_for_the_dm_to_end_the_turn(table, fake):
    host, dm = table
    _pass_until(host, dm, host.character_id)
    assert host.act("I swing on the chandelier").status_code == 200
    waiting = host.state()
    assert waiting["encounter"]["awaiting"] == host.character_id
    assert host.act().status_code == 409
    done = dm.call("POST", _url(dm, "/narrate"), json={
        "text": "You crash down.", "turn_id": waiting["turns"][-1]["id"],
        "end_turn": True,
    }).json()
    assert done["encounter"]["awaiting"] is None
    assert _active(done) != host.character_id


def test_handing_back_to_the_ai_unsticks_a_monsters_turn(table, fake):
    host, dm = table
    _pass_until(host, dm, "goblin-1")
    state = host.call("POST", _url(host), json={"player_id": None}).json()
    assert not state["encounter"]["manual"]
    active = _active(state)
    assert active != "goblin-1"
    fake.script = [Step(text="The AI is back.")]
    seat = host if active == host.character_id else dm
    assert seat.act().json()["narrative"].startswith("The AI is back.")


def test_removing_the_dm_returns_the_game_to_the_ai(table, fake):
    host, dm = table
    removed = host.call(
        "DELETE", f"/api/session/{host.session_id}/players/{_player_id(dm)}"
    )
    assert removed.status_code == 200, removed.text
    assert removed.json()["session"]["dm_player_id"] is None
    fake.script = [
        Step(tool_calls=[ToolCall("s", "spawn_enemy", {"monster": "troll"})]),
        Step(text="Nothing comes."),
    ]
    assert host.act().status_code == 200
    assert host.state()["encounter"]["enemies"] == []  # the AI's limits apply again


def test_no_monster_turn_waits_when_there_is_nobody_to_attack():
    turn = context(hero())
    turn.state.encounter.manual = True
    turn.spawn_enemy("goblin")
    combat.sync(turn)
    turn.actor.hp = 0
    turn.actor.death_successes = 3  # stable: no turns, and nothing to attack
    combat.repair(turn.state)
    assert turn.state.encounter.active_id is None


def test_events_are_told_by_the_game_without_the_ai(table, fake):
    host, _ = table
    found = host.call("POST", f"/api/session/{host.session_id}/loot/search")
    assert found.status_code == 200, found.text
    turn = found.json()["turns"][-1]
    assert turn["narrative"].startswith("Ada fighter searches for loot")
    assert "vs DC" not in turn["narrative"] and fake.prompts == []


def test_the_dm_sits_out_the_party_and_returns_with_the_ai(client, fake):
    host = host_game(client)
    guest = join(client, host)
    guest_id = _player_id(guest)
    _hand_over(host, guest)
    assert guest_id not in [c["player_id"] for c in host.state()["characters"]]
    back = host.call("POST", _url(host), json={"player_id": None})
    assert guest_id in [c["player_id"] for c in back.json()["characters"]]


def test_the_dm_harms_and_heals_a_monster_by_a_fixed_amount(table):
    host, dm = table
    state = _tool(dm, "spawn_enemy", monster="ogre").json()
    ogre = state["encounter"]["enemies"][0]
    harmed = _tool(dm, "damage_enemy", enemy_id=ogre["id"], dice="10")
    assert harmed.status_code == 200, harmed.text
    assert harmed.json()["encounter"]["enemies"][0]["hp"] == ogre["max_hp"] - 10
    healed = _tool(dm, "heal_enemy", enemy_id=ogre["id"], amount=50).json()
    assert healed["encounter"]["enemies"][0]["hp"] == ogre["max_hp"]  # never beyond the max
    assert "recovers 10 HP" in healed["turns"][-1]["log"][-1]
    assert _tool(dm, "heal_enemy", enemy_id=ogre["id"], amount=0).status_code == 422
    assert _tool(host, "heal_enemy", enemy_id=ogre["id"], amount=5).status_code == 403


def test_only_a_person_can_heal_monsters():
    from app.game.dm import TOOL_SPECS
    from app.rules.character import RuleError

    assert "heal_enemy" not in {t.name for t in TOOL_SPECS}  # never offered to the AI
    turn = context(hero())
    turn.spawn_enemy("goblin")
    with pytest.raises(RuleError):
        turn.heal_enemy("goblin-1", 3)


def test_the_rules_give_each_monster_its_challenge_and_hit_points(client):
    stats = client.get("/api/rules").json()["monster_stats"]
    assert stats["goblin"] == {"cr": 0.25, "hp": 7, "ac": 15}


def _whisper(seat, to, message="Psst"):
    return seat.call("POST", f"/api/session/{seat.session_id}/whispers",
                     json={"to_player_id": to.player_id, "message": message})


def _whispers(seat):
    return seat.call("GET", f"/api/session/{seat.session_id}/whispers").json()


def test_the_dm_and_one_player_whisper_and_nobody_else_sees_it(client, fake):
    host = host_game(client)
    dm = join(client, host)
    third = join(client, host, "cleric")
    _hand_over(host, dm)
    sent = _whisper(dm, host, "The idol is a fake")
    assert sent.status_code == 201, sent.text
    assert sent.json()["to_player_id"] == host.player_id and sent.json()["to_name"] == "Host"
    assert [w["text"] for w in _whispers(host)] == ["The idol is a fake"]
    assert _whisper(host, dm, "Thanks").status_code == 201  # a player answers the DM
    assert [w["text"] for w in _whispers(dm)] == ["The idol is a fake", "Thanks"]
    assert _whispers(third) == []
    for seat in (host, dm, third):  # never part of the shared snapshot
        assert seat.state()["chat"] == []


def test_whispers_go_only_between_the_dm_and_a_player(client, fake):
    host = host_game(client)
    guest = join(client, host)
    third = join(client, host, "cleric")
    assert _whisper(host, guest).status_code == 409  # the AI is DM: no whispers
    _hand_over(host, guest)
    assert _whisper(host, third).status_code == 403  # player to player
    assert _whisper(guest, guest).status_code == 403  # to oneself
    assert _whisper(guest, host, "").status_code == 422
    assert _whisper(guest, host, "x" * 501).status_code == 422
    assert _whisper(guest, host, "bad\x07bell").status_code == 422
    other = host_game(client)
    assert guest.call("POST", f"/api/session/{guest.session_id}/whispers", json={
        "to_player_id": other.player_id, "message": "hi"}).status_code == 404


def test_the_socket_delivers_a_whisper_to_its_two_seats_only(client, fake):
    host = host_game(client)
    dm = join(client, host)
    third = join(client, host, "cleric")
    _hand_over(host, dm)
    url = f"/api/ws/session/{host.session_id}"
    with client.websocket_connect(url) as listener, client.websocket_connect(url) as outsider:
        listener.send_json({"type": "auth", "token": host.token})
        outsider.send_json({"type": "auth", "token": third.token})
        receive_until(listener, "presence")
        receive_until(outsider, "presence")
        assert _whisper(dm, host, "Behind you").status_code == 201
        whisper, _ = receive_until(listener, "whisper")
        assert whisper["message"]["text"] == "Behind you"
        client.post(f"/api/session/{host.session_id}/chat", headers=third.headers,
                    json={"message": "public"})
        _, seen = receive_until(outsider, "chat")
        assert "whisper" not in [m["type"] for m in seen]


def test_only_the_dm_says_who_lies_in_wait(table):
    host, dm = table
    state = _tool(dm, "spawn_enemy", monster="goblin").json()  # a sneaky creature, in plain sight
    assert not any("ambush" in line for line in state["turns"][-1]["log"])
    _tool(dm, "damage_enemy", enemy_id="goblin-1", dice="40")
    state = _tool(dm, "spawn_enemy", monster="zombie", ambush=True).json()  # and a clumsy one
    lines = [line for turn in state["turns"] for line in turn["log"] if "An ambush by Zombie" in line]
    assert len(lines) == 1
    assert bool(state["encounter"]["surprised"]) is ("nobody" not in lines[0])
    assert _tool(dm, "party_check", name="stealth", dc=5, ambush=True).status_code == 422
