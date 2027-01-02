"""End-to-end API and WebSocket tests against a real PostgreSQL database."""

import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import text as sql_text
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.game.session_actor import QueueFull, SessionCoordinator
from app.game.turn_manager import GameError, ProposalLimiter
from app.llm.base import LLMError, ProviderRegistry, Step, ToolCall
from app.llm.mock import MockProvider
from app.main import create_app
from app.models import Base
from tests.conftest import ROOT, FakeProvider, ScriptedRng, auto_choices

# With the scripted dice every 4d6 comes up sixes, so each rolled score is 18.


@pytest.fixture()
def fake():
    return FakeProvider()


@pytest.fixture()
def client(database_url, fake):
    app = create_app(
        Settings(database_url=database_url, default_provider="fake",
                 proposal_cooldown_seconds=0),
        ProviderRegistry([fake, MockProvider()]),
        ScriptedRng(fallback=10),
    )
    with TestClient(app, base_url="http://localhost", headers={"x-real-ip": "127.0.0.1"}) as c:
        yield c


class Seat:
    """One player at the table."""

    def __init__(self, client, joined: dict):
        self.client = client
        self.token = joined["token"]
        self.player_id = joined["player_id"]
        self.session_id = joined["state"]["session"]["id"]
        self.join_code = joined["state"]["session"]["join_code"]
        self.headers = {"Authorization": f"Bearer {self.token}"}
        self.character_id = None

    def call(self, method, path, **kwargs):
        return self.client.request(method, path, headers=self.headers, **kwargs)

    def make_character(self, class_name="fighter", level=1, **choices):
        assert self.call("POST", "/api/character/rolls").status_code == 201
        if class_name == "fighter":
            choices.setdefault("purchases", [{"item": "longsword"}, {"item": "shield"}])
        response = self.call("POST", "/api/character", json={
            "name": f"Ada {class_name}", **auto_choices(class_name, level, **choices)})
        assert response.status_code == 201, response.text
        self.character_id = response.json()["id"]
        return response.json()

    def character(self):
        return self.call("GET", f"/api/character/{self.character_id}").json()

    def setting(self, reaction):
        return next(r["mode"] for r in self.character()["reactions"] if r["key"] == reaction)

    def state(self):
        return self.call("GET", f"/api/session/{self.session_id}").json()["state"]

    def act(self, text="I look around", action_id=None, intent=None):
        return self.call("POST", "/api/action/submit_turn", json={
            "session_id": self.session_id, "character_id": self.character_id,
            "client_action_id": action_id or uuid4().hex, "action_text": text,
            "intent": intent or {"type": "free"}})


def host_game(client, class_name="fighter") -> Seat:
    response = client.post("/api/session/new", json={"title": "Crypt", "player_name": "Host"})
    assert response.status_code == 201, response.text
    seat = Seat(client, response.json())
    seat.make_character(class_name)
    return seat


def join(client, host: Seat, class_name="wizard") -> Seat:
    response = client.post(
        "/api/session/join", json={"join_code": host.join_code.lower(), "player_name": "Guest"})
    assert response.status_code == 201, response.text
    seat = Seat(client, response.json())
    seat.make_character(class_name)
    return seat


def damage(character_id, dice="1d2+1"):  # always 3 with the test dice
    return Step(tool_calls=[ToolCall(
        "d", "damage_character", {"character_id": character_id, "dice": dice, "reason": "Trap"})])


def test_migration_matches_models(database_url):
    async def differences():
        engine = create_async_engine(database_url)
        async with engine.connect() as connection:
            found = await connection.run_sync(lambda sync: compare_metadata(
                MigrationContext.configure(sync, opts={"compare_type": True}), Base.metadata))
        await engine.dispose()
        return found

    assert asyncio.run(differences()) == []


def test_new_session_and_character_sheet(client):
    host = host_game(client)
    sheet = host.character()
    assert sheet["hp"] == sheet["max_hp"] == 14
    assert sheet["abilities"]["str"] == 19 and sheet["modifiers"]["str"] == 4
    assert [i["name"] for i in sheet["items"]] == ["Longsword", "Shield", "Torch"]
    assert sheet["gold_cp"] == 2500  # the torches are a gift
    assert sheet["race_label"] == "Human" and "Common" in sheet["language_labels"]
    assert "athletics" in sheet["proficient_skills"] and sheet["skills"]["athletics"] == 6
    # Every field the browser's Character type reads must be present.
    expected = """id player_id name class_name class_label level abilities modifiers
        saving_throws skills proficient_skills proficiency_bonus race race_label subrace_label
        subclass_label background_label alignment_label language_labels traits spells masteries
        gold_cp xp next_level_xp level_up caster feat feat_label feat_description feat_spells feat_cast_used hp max_hp temp_hp armor_class hit_die hit_dice_remaining spell_slots
        conditions status death_successes death_failures items"""
    assert not set(expected.split()) - set(sheet)
    assert host.state()["session"]["provider_id"] == "fake"


def test_authentication_and_ownership(client):
    host = host_game(client)
    guest = join(client, host)
    stranger = host_game(client)
    path = f"/api/character/{host.character_id}"
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert stranger.call("GET", path).status_code == 404
    assert stranger.call("GET", f"/api/session/{host.session_id}").status_code == 403
    guest.character_id = host.character_id
    assert guest.act().status_code == 403
    assert guest.call("PATCH", f"/api/session/{host.session_id}/model",
                      json={"provider_id": "mock", "model_id": "scripted"}).status_code == 403


@pytest.mark.parametrize("headers", [
    {"x-real-ip": "192.168.1.20"}, {"host": "evil.example"},
])
def test_only_the_host_machine_can_start_games(client, headers):
    response = client.post(
        "/api/session/new", json={"title": "x", "player_name": "y"}, headers=headers)
    assert response.status_code == 403


@pytest.mark.parametrize("body", [
    {"title": "", "player_name": "a"},
    {"title": "a\u0000b", "player_name": "a"},
    {"title": "ok", "player_name": "<script>"},
])
def test_hostile_input_is_rejected(client, body):
    assert client.post("/api/session/new", json=body).status_code == 422


def test_players_cannot_edit_sheets(client):
    host = host_game(client)
    path = f"/api/character/{host.character_id}"
    before = host.character()
    assert host.call("PATCH", path, json={"abilities": {"dex": 16000}}).status_code == 405
    for suffix in ("/heal", "/rest", "/inventory"):
        assert host.call("POST", path + suffix, json={}).status_code == 404
    assert host.character() == before


def test_ability_scores_come_only_from_server_rolls(client):
    response = client.post("/api/session/new", json={"title": "t", "player_name": "p"})
    seat = Seat(client, response.json())
    body = {"name": "Cheat", **auto_choices()}
    assert seat.call("POST", "/api/character", json=body).status_code == 422  # not rolled
    for expected in (1, 2, 3):
        rolled = seat.call("POST", "/api/character/rolls").json()["sets"]
        assert len(rolled) == expected and all(3 <= n <= 18 for n in rolled[-1])
    assert seat.call("POST", "/api/character/rolls").status_code == 409
    assert seat.call("GET", "/api/character/rolls").json()["sets"] == rolled
    for tampered in (
        {"abilities": {"dex": 16000}},
        {"assignment": {a: 0 for a in ("str", "dex", "con", "int", "wis", "cha")}},
        {"roll_set": 3},
    ):
        assert seat.call("POST", "/api/character", json={**body, **tampered}).status_code == 422
    assert seat.call("POST", "/api/character", json=body).status_code == 201
    assert seat.call("POST", "/api/character/rolls").status_code == 409


# --- resting ----------------------------------------------------------------

def propose(seat, kind="long"):
    return seat.call("POST", f"/api/session/{seat.session_id}/rest", json={"type": kind})


def ready(seat, activity="sleep", hit_dice=0):
    return seat.call("PUT", f"/api/session/{seat.session_id}/rest/plan",
                     json={"activity": activity, "hit_dice": hit_dice})


def test_night_begins_only_when_everyone_is_ready(client, fake):
    host = host_game(client)
    guest = join(client, host)
    fake.script = [damage(host.character_id), Step(text="Ouch.")]
    host.act()
    fake.script = [Step(text="The night is quiet.")]
    assert propose(guest).status_code == 201
    assert propose(host).status_code == 409
    waiting = ready(host, "watch_1").json()
    assert waiting["rest"]["plans"][host.character_id]["ready"] and len(waiting["turns"]) == 1
    done = ready(guest).json()
    assert done["rest"] is None
    night = done["turns"][-1]
    assert night["narrative"] == "The night is quiet."
    assert "First watch: Ada fighter on guard" in night["log"]
    assert host.character()["hp"] == 14
    assert "<engine_results>" in fake.prompts[-1] and "watch" in fake.prompts[-1]


def test_failed_narration_leaves_the_rest_unresolved(client, fake):
    host = host_game(client)
    propose(host)
    before = host.state()
    fake.script = [LLMError("asleep")]
    assert ready(host).status_code == 502
    assert host.state() == before


def test_host_can_start_and_cancel_rests_and_actions_end_planning(client, fake):
    host = host_game(client)
    guest = join(client, host)
    start = f"/api/session/{host.session_id}/rest/start"
    assert host.call("POST", start).status_code == 409
    propose(host)
    assert guest.call("POST", start).status_code == 403
    assert ready(guest, "watch_9").status_code == 422
    assert ready(guest, "sleep", 5).status_code == 422
    cancel = f"/api/session/{host.session_id}/rest"
    assert guest.call("DELETE", cancel).status_code == 403  # not their suggestion
    assert host.call("DELETE", cancel).json()["rest"] is None
    propose(guest)
    assert host.call("DELETE", cancel).status_code == 200  # the host may always
    propose(host)
    host.act()
    assert host.state()["rest"] is None
    propose(host, "short")
    assert host.call("POST", start).status_code == 200
    assert host.state()["turns"][-1]["intent"] == {"type": "rest", "rest": "short"}


def test_turn_commits_state_and_narrative(client, fake):
    host = host_game(client)
    fake.script = [damage(host.character_id), Step(text="A dart strikes you.")]
    response = host.act()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["narrative"] == "A dart strikes you."
    assert body["character"]["hp"] == 11
    assert body["turn"]["sequence"] == 1 and body["turn"]["model_id"] == "one"
    assert host.character()["hp"] == 11


def test_failed_model_call_changes_nothing(client, fake):
    host = host_game(client, "wizard")
    guest = join(client, host, "fighter")
    before = host.state()
    fake.script = [damage(host.character_id), LLMError("model crashed")]
    response = guest.act()
    assert response.status_code == 502 and response.json()["retryable"] is True
    assert host.state() == before


def test_declared_spell_uses_a_slot_and_bad_spell_skips_the_model(client, fake):
    host = host_game(client, "cleric")
    assert "cure_wounds" in host.character()["spells"]
    ok = host.act("I mend myself", intent={"type": "cast", "spell": "cure_wounds",
                                           "slot_level": 1})
    assert ok.status_code == 200, ok.text
    assert ok.json()["character"]["spell_slots"]["1"]["used"] == 1
    calls = len(fake.prompts)
    bad = host.act("Boom", intent={"type": "cast", "spell": "fireball", "slot_level": 3})
    assert bad.status_code == 422 and len(fake.prompts) == calls


def test_repeated_action_id_is_applied_once(client, fake):
    host = host_game(client)
    fake.script = [damage(host.character_id), Step(text="Ouch.")]
    first = host.act(action_id="same-action-id").json()
    second = host.act(action_id="same-action-id").json()
    assert second["duplicate"] and second["turn"]["id"] == first["turn"]["id"]
    assert host.character()["hp"] == 11 and len(fake.prompts) == 1


def test_model_can_be_switched_mid_game(client, fake):
    host = host_game(client)
    host.act()
    url = f"/api/session/{host.session_id}/model"
    assert host.call("PATCH", url, json={"provider_id": "fake",
                                         "model_id": "missing"}).status_code == 502
    switched = host.call("PATCH", url, json={"provider_id": "mock", "model_id": "scripted"})
    assert switched.status_code == 200
    body = host.act("I explore").json()
    assert body["turn"]["provider_id"] == "mock" and body["encounter"]["enemies"]
    assert propose(host).status_code == 422  # enemies are present
    left = propose(host, "surrender")  # goblins accept; a solo player decides alone
    assert left.status_code == 201
    done = ready(host).json()
    assert done["encounter"]["enemies"] == [] and done["rest"] is None
    assert done["turns"][-1]["intent"] == {"type": "encounter", "choice": "surrender"}
    assert done["characters"][0]["gold_cp"] == 0
    assert propose(host).status_code == 201
    catalog = host.call("GET", "/api/models").json()["providers"]
    assert {p["id"] for p in catalog} == {"fake", "mock"}


def spawn(monster):
    return Step(tool_calls=[ToolCall("s", "spawn_enemy", {"monster": monster})])


def test_the_party_must_agree_to_flee(client, fake):
    host = host_game(client)
    guest = join(client, host)
    fake.script = [spawn("goblin"), Step(text="A goblin appears.")]
    host.act()
    fake.script = [Step(text="You run from the goblin.")]
    refused = propose(guest, "flee")  # initiative ties go to the host, who joined first
    assert refused.status_code == 409 and "turn" in refused.json()["detail"]
    assert propose(host, "flee").status_code == 201
    waiting = ready(guest).json()  # agreeing does not need your turn
    assert waiting["rest"]["kind"] == "flee" and waiting["encounter"]["enemies"]
    done = ready(host).json()
    # Scripted dice roll 10; the fighter and wizard add enough for half to get clear.
    assert done["turns"][-1]["intent"]["choice"] == "flee"
    assert any("to get away" in line for line in done["turns"][-1]["log"])


def start_fight(client, fake):
    host = host_game(client)
    guest = join(client, host)
    fake.script = [spawn("goblin"), Step(text="A goblin appears.")]
    body = host.act().json()
    fake.script = [Step(text="Steel rings.")]
    return host, guest, body


def turn_of(seat):
    encounter = seat.state()["encounter"]
    return encounter["order"][encounter["current"]]["id"]


def test_players_act_only_on_their_turn(client, fake):
    host, guest, body = start_fight(client, fake)
    assert "rolls initiative" in " ".join(body["turn"]["log"])
    assert turn_of(host) == host.character_id
    calls = len(fake.prompts)
    early = guest.act()
    assert early.status_code == 409 and early.json()["detail"] == "It is Ada fighter's turn"
    assert len(fake.prompts) == calls  # the model was not asked
    assert host.act(intent={"type": "pass"}).status_code == 200
    assert turn_of(host) == guest.character_id
    assert host.act().status_code == 409
    done = guest.act("I mutter a spell").json()  # a described action also ends the turn
    # The goblin acted after the guest, and the round came back to the host.
    assert any("Goblin 1 attacks" in line for line in done["turn"]["log"])
    assert "Goblin 1 attacks" in done["narrative"]
    state = host.state()
    assert turn_of(host) == host.character_id and state["encounter"]["round"] == 2


def test_a_failed_model_call_keeps_the_turn(client, fake):
    host, guest, _ = start_fight(client, fake)
    before = host.state()
    fake.script = [LLMError("offline")]
    assert host.act(intent={"type": "pass"}).status_code == 502
    assert host.state() == before


def test_the_host_can_skip_an_absent_player(client, fake):
    host, guest, _ = start_fight(client, fake)
    url = f"/api/session/{host.session_id}/combat/skip"
    target = {"character_id": host.character_id}
    assert guest.call("POST", url, json=target).status_code == 403
    stale = host.call("POST", url, json={"character_id": guest.character_id})
    assert stale.status_code == 409 and turn_of(host) == host.character_id
    skipped = host.call("POST", url, json=target)
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["turns"][-1]["intent"] == {"type": "skip"}
    assert turn_of(host) == guest.character_id


def test_removing_the_player_whose_turn_it_is_passes_the_turn(client, fake):
    host, guest, _ = start_fight(client, fake)
    host.act(intent={"type": "pass"})
    state = remove(host, guest).json()
    encounter = state["encounter"]
    assert encounter["order"][encounter["current"]]["id"] == host.character_id
    assert guest.character_id not in [e["id"] for e in encounter["order"]]
    assert host.act(intent={"type": "pass"}).status_code == 200


def test_suggestions_are_rate_limited(database_url, fake):
    app = create_app(
        Settings(database_url=database_url, default_provider="fake"),
        ProviderRegistry([fake, MockProvider()]),
    )
    with TestClient(app, base_url="http://localhost", headers={"x-real-ip": "127.0.0.1"}) as c:
        host = host_game(c)
        guest = join(c, host)
        assert propose(host).status_code == 201
        host.call("DELETE", f"/api/session/{host.session_id}/rest")
        again = propose(host)
        assert again.status_code == 429 and "Try again in" in again.json()["detail"]
        assert propose(guest).status_code == 201  # limits are per player


def test_a_limiter_forgets_keys_whose_attempts_have_expired():
    now = [0.0]
    limiter = ProposalLimiter(10, clock=lambda: now[0], window=600)
    for key in ("a", "b", "c"):
        limiter.record(key)
    now[0] = 601
    for key in ("a", "b", "c"):
        limiter.check(key)
    assert limiter._made == {}


def test_the_limit_also_caps_a_burst_of_suggestions():
    now = [0.0]
    limiter = ProposalLimiter(10, clock=lambda: now[0])
    for _ in range(5):
        limiter.check("p")
        limiter.record("p")
        now[0] += 11
    with pytest.raises(GameError, match="545 s"):
        limiter.check("p")
    now[0] = 601
    limiter.check("p")


def test_removed_and_impossible_ways_out_are_refused(client, fake):
    host = host_game(client)
    clear = f"/api/session/{host.session_id}/encounter/clear"
    assert host.call("POST", clear).status_code == 404
    assert propose(host, "flee").status_code == 422  # nothing to flee from
    fake.script = [spawn("skeleton"), Step(text="A skeleton rises.")]
    host.act()
    assert propose(host, "surrender").status_code == 422
    assert propose(host, "negotiate").status_code == 422


def test_winning_the_fight_ends_the_encounter(client, fake):
    host = host_game(client)
    fake.script = [
        spawn("goblin"),
        Step(tool_calls=[ToolCall("k", "damage_enemy",
                                  {"enemy_id": "goblin-1", "dice": "10d2"})]),
        Step(text="The goblin falls."),
    ]
    body = host.act().json()
    assert body["encounter"]["enemies"] == []
    assert body["turn"]["log"][-1].endswith("the encounter is over")


def test_changing_requests_are_logged_without_secrets(database_url, tmp_path):
    app = create_app(
        Settings(database_url=database_url, default_provider="mock", log_dir=str(tmp_path)),
        ProviderRegistry([MockProvider()]),
    )
    with TestClient(app, base_url="http://localhost", headers={"x-real-ip": "127.0.0.1"}) as c:
        host = host_game(c)
        c.post("/api/session/join",
               json={"join_code": host.join_code, "player_name": "Guest\nfake line"})
        c.post("/api/session/join",
               json={"join_code": host.join_code, "player_name": "Guest"})
        host.act("I whisper a secret plan")
        guest = Seat(c, c.post("/api/session/join", json={
            "join_code": host.join_code, "player_name": "Spy"}).json())
        host.call("POST", f"/api/session/{host.session_id}/dm",
                  json={"player_id": guest.player_id})
        guest.call("POST", f"/api/session/{host.session_id}/whispers",
                   json={"to_player_id": host.player_id, "message": "meet at the crypt"})
        c.get("/api/health")
    text = (tmp_path / "server.log").read_text()
    entries = [json.loads(line.split("chronoscroll.requests ", 1)[1])
               for line in text.splitlines() if "chronoscroll.requests " in line]
    assert [e["path"] for e in entries][:2] == ["/api/session/new", "/api/character/rolls"]
    assert all(e["method"] != "GET" for e in entries)
    assert host.join_code not in text and host.token not in text
    rejected, accepted = [e for e in entries if e["path"] == "/api/session/join"][:2]
    assert rejected["status"] == 422 and rejected["body"].endswith("bytes]")
    assert accepted["body"]["join_code"] == "[redacted]" and accepted["status"] == 201
    turn = next(e for e in entries if e["path"] == "/api/action/submit_turn")
    assert turn["player_id"] == host.player_id and turn["status"] == 200
    assert turn["body"]["action_text"] == "I whisper a secret plan"
    assert "chronoscroll.llm " in text and '"input_tokens"' in text
    assert "meet at the crypt" not in text  # whispers are redacted like chat


def remove(by: Seat, target: Seat):
    return by.call("DELETE", f"/api/session/{by.session_id}/players/{target.player_id}")


def test_only_the_host_can_remove_players(client):
    host = host_game(client)
    guest = join(client, host)
    other = host_game(client)
    assert remove(guest, host).status_code == 403
    assert remove(host, host).status_code == 422
    assert remove(host, other).status_code == 404  # a player in another game
    assert remove(other, guest).status_code == 404
    assert len(host.state()["players"]) == 2


def test_a_removed_player_loses_access_but_stays_in_the_story(client, fake):
    host = host_game(client)
    guest = join(client, host)
    guest.act("I light a torch")
    propose(guest)
    url = f"/api/ws/session/{host.session_id}"
    with client.websocket_connect(url) as socket:
        socket.send_json({"type": "auth", "token": guest.token})
        receive_until(socket, "presence")
        done = remove(host, guest)
        assert done.status_code == 200, done.text
        with pytest.raises(WebSocketDisconnect) as closed:
            for _ in range(5):
                message = socket.receive_json()
                assert message["type"] != "snapshot"  # the new code must not reach them
        assert closed.value.code == 4403

    state = done.json()
    assert [p["id"] for p in state["players"]] == [host.player_id]
    assert [c["id"] for c in state["characters"]] == [host.character_id]
    assert state["former_characters"] == [{"id": guest.character_id, "name": "Ada wizard"}]
    assert state["turns"][-1]["action_text"] == "I light a torch"
    assert state["rest"] is None and state["session"]["join_code"] != host.join_code
    assert guest.act().status_code == 401
    assert guest.call("GET", f"/api/session/{host.session_id}").status_code == 401
    assert remove(host, guest).status_code == 404
    old = client.post("/api/session/join",
                      json={"join_code": host.join_code, "player_name": "Again"})
    assert old.status_code == 404
    with client.websocket_connect(url) as socket:
        socket.send_json({"type": "auth", "token": guest.token})
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
    fake.script = [Step(text="Onward.")]
    assert host.act().status_code == 200
    assert "Ada wizard" in fake.prompts[-1]  # the DM still knows who lit the torch


def test_removing_a_player_frees_their_place(client):
    host = host_game(client)
    guests = [
        Seat(client, client.post(
            "/api/session/join",
            json={"join_code": host.join_code, "player_name": f"Guest {n}"}).json())
        for n in range(5)
    ]
    code = lambda: host.state()["session"]["join_code"]  # noqa: E731
    full = {"join_code": code(), "player_name": "Seventh"}
    assert client.post("/api/session/join", json=full).status_code == 409
    remove(host, guests[0])
    again = {"join_code": code(), "player_name": "Seventh"}
    assert client.post("/api/session/join", json=again).status_code == 201


# --- regressions from the code review --------------------------------------

def test_removal_cannot_leave_the_fight_stuck(client, fake):
    host = host_game(client)
    guest = join(client, host)
    # Only the guest is in the initiative order: the host's seat has no character yet.
    fake.script = [spawn("goblin"), Step(text="A goblin appears.")]
    state = remove(host, guest).json()
    late = Seat(client, client.post("/api/session/join", json={
        "join_code": state["session"]["join_code"], "player_name": "Late"}).json())
    late.make_character("wizard")
    late.act()
    after = remove(host, late).json()["encounter"]
    assert after["order"][after["current"]]["id"] == host.character_id
    assert host.act(intent={"type": "pass"}).status_code == 200


def test_a_character_created_mid_fight_never_locks_the_game(client, fake):
    host, guest, _ = start_fight(client, fake)
    remove(host, guest)
    joined = client.post("/api/session/join", json={
        "join_code": host.state()["session"]["join_code"], "player_name": "New"}).json()
    newcomer = Seat(client, joined)
    newcomer.make_character("cleric")
    assert host.act(intent={"type": "pass"}).status_code == 200
    assert newcomer.character_id in [e["id"] for e in host.state()["encounter"]["order"]]


def test_slow_dm_turns_do_not_block_the_table(client, fake):
    host = host_game(client)
    guest = join(client, host)
    fake.delay = 0.6
    fake.script = [damage(host.character_id), Step(text="Slow.")]
    url = f"/api/session/{host.session_id}/model"
    with ThreadPoolExecutor(max_workers=1) as pool:
        turn = pool.submit(host.act)
        time.sleep(0.15)
        started = time.monotonic()
        assert host.call("PATCH", url, json={
            "provider_id": "mock", "model_id": "scripted"}).status_code == 200
        assert remove(host, guest).status_code == 200
        assert time.monotonic() - started < 0.4 and not turn.done()
        assert guest.call("GET", f"/api/session/{host.session_id}").status_code == 401
        assert turn.result().status_code == 200, turn.result().text
    state = host.state()
    assert state["session"]["model_id"] == "scripted"  # not undone by the turn
    assert [c["id"] for c in state["characters"]] == [host.character_id]
    assert state["characters"][0]["hp"] == 11


def test_a_turn_by_a_player_removed_midway_is_discarded(client, fake):
    host = host_game(client)
    guest = join(client, host)
    fake.delay = 0.5
    fake.script = [damage(host.character_id), Step(text="Slow.")]
    with ThreadPoolExecutor(max_workers=1) as pool:
        turn = pool.submit(guest.act)
        time.sleep(0.15)
        remove(host, guest)
        assert turn.result().status_code == 403
    assert host.state()["turns"] == [] and host.character()["hp"] == 14


def test_a_dead_character_can_be_replaced(client, fake):
    host = host_game(client)
    guest = join(client, host)
    assert guest.call("POST", "/api/character/retire").status_code == 409
    fake.script = [damage(guest.character_id, "20d2"), Step(text="A fatal trap.")]
    host.act()
    assert guest.character()["status"] == "dead"
    old = guest.character_id
    done = guest.call("POST", "/api/character/retire")
    assert done.status_code == 200, done.text
    assert {"id": old, "name": "Ada wizard"} in done.json()["former_characters"]
    assert guest.call("GET", "/api/character/rolls").json()["sets"] == []
    guest.make_character("rogue")
    assert len(host.state()["characters"]) == 2


def test_a_dead_host_can_still_start_a_rest(client, fake):
    host = host_game(client)
    guest = join(client, host)
    fake.script = [damage(host.character_id, "20d2"), Step(text="Down goes the host.")]
    guest.act()
    fake.script = [Step(text="Night falls.")]
    assert propose(guest).status_code == 201
    started = host.call("POST", f"/api/session/{host.session_id}/rest/start")
    assert started.status_code == 200, started.text


def test_players_cannot_ask_for_advantage_or_send_nulls(client):
    host = host_game(client)
    for intent in (
        {"type": "check", "skill": "athletics", "advantage": "advantage"},
        {"type": "free", "item": "a\u0000b"},
    ):
        assert host.act(intent=intent).status_code == 422


def test_unstorable_model_output_is_cleaned(client, fake):
    host = host_game(client)
    fake.script = [
        Step(tool_calls=[ToolCall("g", "grant_item", {
            "character_id": host.character_id, "name": "Odd\u0000 Gem\ud800"})]),
        Step(text="You find\u0000 a gem.\ud800"),
    ]
    done = host.act()
    assert done.status_code == 200, done.text
    assert done.json()["narrative"] == "You find a gem."
    assert "Odd Gem" in [i["name"] for i in host.character()["items"]]


def test_one_player_cannot_fill_the_queue():
    async def scenario():
        lanes = SessionCoordinator()
        gate = asyncio.Event()

        async def hold(owner):
            async with lanes.slot("s", owner):
                await gate.wait()

        tasks = [asyncio.create_task(hold("a")) for _ in range(3)]
        await asyncio.sleep(0)
        with pytest.raises(QueueFull):
            async with lanes.slot("s", "a"):
                pass
        tasks.append(asyncio.create_task(hold("b")))
        gate.set()
        await asyncio.gather(*tasks)

    asyncio.run(scenario())


def test_each_game_has_its_own_cap_on_suggestions():
    limiter = ProposalLimiter(0.001, max_per_window=12)
    for _ in range(12):
        limiter.record("game")
    with pytest.raises(GameError):
        limiter.check("game")


def test_websocket_survives_a_malformed_token(client):
    host = host_game(client)
    with client.websocket_connect(f"/api/ws/session/{host.session_id}") as socket:
        socket.send_text('{"type": "auth", "token": "\\ud800"}')
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    assert closed.value.code == 4401


def test_victory_earns_experience_and_unlocks_a_level(client, fake):
    host = host_game(client)
    url = "/api/character/level-up"
    assert host.call("POST", url, json={"spells": []}).status_code == 422
    for number in range(1, 7):  # six goblins make 300 XP
        fake.script = [
            Step(tool_calls=[
                ToolCall("s", "spawn_enemy", {"monster": "goblin"}),
                ToolCall("k", "damage_enemy",
                         {"enemy_id": f"goblin-{number}", "dice": "10d2"}),
            ]),
            Step(text="It falls."),
        ]
        assert host.act().status_code == 200
    sheet = host.character()
    assert sheet["xp"] == 300 and sheet["level_up"]["level"] == 2
    done = host.call("POST", url, json={"spells": []})
    assert done.status_code == 200, done.text
    sheet = host.character()
    assert sheet["level"] == 2 and sheet["level_up"] is None and sheet["next_level_xp"] == 900


def test_searching_is_a_story_event_and_loot_reaches_the_inventory(client, fake):
    host = host_game(client)
    base = f"/api/session/{host.session_id}/loot"
    fake.script = [Step(text="Ada turns the room over.")]
    found = host.call("POST", f"{base}/search")
    assert found.status_code == 200, found.text
    snapshot = found.json()
    assert snapshot["turns"][-1]["action_text"].endswith("searches for loot.")
    assert snapshot["loot"]["search_blocked"]
    assert host.call("POST", f"{base}/search").status_code == 422
    assert host.call("POST", f"{base}/take", json={"what": "nothing"}).status_code == 422
    # A played action brings the next search one step closer.
    waiting = snapshot["loot"]["search_blocked"]
    assert host.act().status_code == 200
    assert host.state()["loot"]["search_blocked"] != waiting


def test_found_loot_can_be_taken(client, fake):
    host = host_game(client)
    base = f"/api/session/{host.session_id}/loot"
    fake.script = [
        Step(tool_calls=[
            ToolCall("s", "spawn_enemy", {"monster": "ogre"}),
            ToolCall("k", "damage_enemy", {"enemy_id": "ogre-1", "dice": "40d2"}),
        ]),
        Step(text="The ogre falls."),
    ]
    assert host.act().status_code == 200
    fake.script = [Step(text="You rifle through its sack.")]
    gold = host.call("POST", f"{base}/search").json()["loot"]["gold_cp"]
    assert gold > 0
    before = host.character()["gold_cp"]
    assert host.call("POST", f"{base}/take", json={"what": "gold"}).status_code == 200
    assert host.character()["gold_cp"] == before + gold


def test_a_dm_that_hands_over_found_loot_does_not_duplicate_it(client, fake):
    """As happened in play: after a search, the next reply granted the same finds."""
    host = host_game(client)
    fake.script = [
        Step(tool_calls=[
            ToolCall("s", "spawn_enemy", {"monster": "ogre"}),
            ToolCall("k", "damage_enemy", {"enemy_id": "ogre-1", "dice": "40d2"}),
        ]),
        Step(text="The ogre falls."),
    ]
    assert host.act().status_code == 200
    base = f"/api/session/{host.session_id}/loot"
    fake.script = [Step(text="You rifle through its sack.")]
    gold = host.call("POST", f"{base}/search").json()["loot"]["gold_cp"] // 100
    before = host.character()["gold_cp"]
    fake.script = [
        Step(tool_calls=[ToolCall("g", "change_gold", {
            "character_id": host.character_id, "amount_gp": gold + 10, "reason": "loot",
        })]),
        Step(text="You gather everything up."),
    ]
    assert host.act("I take the loot").status_code == 200
    state = host.state()
    assert state["characters"][0]["gold_cp"] == before + gold * 100
    assert state["loot"]["gold_cp"] == 0
    assert "Loot pile, found but not yet taken" in fake.prompts[-1]


def test_simultaneous_actions_are_serialized(client, fake):
    host = host_game(client)
    guest = join(client, host)
    fake.delay = 0.15
    fake.script = [damage(host.character_id), Step(text="Spikes.")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda seat: seat.act(), [host, guest]))
    assert [r.status_code for r in responses] == [200, 200]
    assert fake.max_running == 1
    assert sorted(r.json()["turn"]["sequence"] for r in responses) == [1, 2]
    assert host.character()["hp"] == 8  # both turns' damage survived


def test_change_made_during_a_turn_waits_and_is_not_lost(client, fake):
    host = host_game(client)
    fake.delay = 0.3
    fake.script = [damage(host.character_id), Step(text="Spikes.")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        turn = pool.submit(host.act)
        time.sleep(0.15)
        proposal = pool.submit(propose, host)
        assert turn.result().status_code == 200
        assert proposal.result().status_code == 201
    state = host.state()
    assert state["characters"][0]["hp"] == 11 and state["rest"]["kind"] == "long"


def receive_until(socket, kind):
    seen = []
    for _ in range(20):
        message = socket.receive_json()
        seen.append(message)
        if message["type"] == kind:
            return message, seen
    raise AssertionError(f"No {kind} message in {[m['type'] for m in seen]}")


def test_websocket_broadcasts_turns_to_every_player(client, fake):
    host = host_game(client)
    guest = join(client, host)
    url = f"/api/ws/session/{host.session_id}"
    with client.websocket_connect(url) as socket:
        socket.send_json({"type": "auth", "token": guest.token})
        first, _ = receive_until(socket, "snapshot")
        presence, _ = receive_until(socket, "presence")
        assert presence["online"] == [guest.player_id]
        fake.script = [damage(host.character_id), Step(text="Spikes.")]
        assert host.act("I step forward").status_code == 200
        started, _ = receive_until(socket, "turn_started")
        assert started["turn"]["action_text"] == "I step forward"
        update, _ = receive_until(socket, "snapshot")
        assert update["state"]["version"] > first["state"]["version"]
        assert update["state"]["turns"][-1]["narrative"] == "Spikes."
        receive_until(socket, "turn_finished")

        fake.script = [LLMError("offline")]
        assert host.act().status_code == 502
        failed, seen = receive_until(socket, "turn_failed")
        assert failed["error"] == "offline"
        assert "snapshot" not in [m["type"] for m in seen]
        socket.send_text("ping")
        receive_until(socket, "pong")


@pytest.mark.parametrize("message", [
    {"type": "auth", "token": "wrong"}, {"type": "hello"}, ["not", "an", "object"],
])
def test_websocket_rejects_unauthenticated_clients(client, message):
    host = host_game(client)
    with client.websocket_connect(f"/api/ws/session/{host.session_id}") as socket:
        socket.send_json(message)
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
    assert closed.value.code == 4401


def test_upgrade_keeps_existing_saved_characters(database_url):
    """A character saved before creation options existed must survive the upgrade."""
    import asyncpg
    from alembic import command
    from alembic.config import Config

    old_url = database_url.removesuffix("_test") + "_upgrade_test"
    plain = old_url.replace("+asyncpg", "")
    admin = plain.rsplit("/", 1)[0] + "/postgres"
    name = plain.rsplit("/", 1)[1]
    ids = [str(uuid4()) for _ in range(3)]

    async def sql(url, *statements):
        connection = await asyncpg.connect(url)
        try:
            return [await connection.fetch(s) for s in statements]
        finally:
            await connection.close()

    asyncio.run(sql(admin, f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)',
                    f'CREATE DATABASE "{name}"'))
    config = Config()
    config.set_main_option("script_location", str(ROOT / "alembic"))
    config.attributes["database_url"] = old_url
    command.upgrade(config, "0001")
    session_id, player_id, character_id = ids
    asyncio.run(sql(
        plain,
        f"INSERT INTO sessions VALUES ('{session_id}','Old','ABC','mock','scripted',"
        "'{\"enemies\": [], \"spawned\": 0}', 1)",
        f"INSERT INTO players VALUES ('{player_id}','{session_id}','P','h', true)",
        f"INSERT INTO characters VALUES ('{character_id}','{session_id}','{player_id}',"
        "'Vet','wizard',1,'{}',5,6,0,12,1,'{}','[]',0,0)",
    ))
    command.upgrade(config, "0021")
    armor = [("Leather Armor", 1, '{"armor": "light", "base": 11, "dex_cap": null}'),
             ("Chain Mail", 2, '{"armor": "heavy", "base": 16, "dex_cap": 0}'),
             ("Shield", 1, '{"armor": "shield", "bonus": 2}'), ("Torch", 5, "{}")]
    asyncio.run(sql(plain, "UPDATE characters SET class_name = 'fighter'", *(
        "INSERT INTO inventory_items"
        " (id, character_id, name, quantity, item_type, properties, position)"
        f" VALUES ('{uuid4()}','{character_id}','{n}',{q},'armor','{p}',{at})"
        for at, (n, q, p) in enumerate(armor)
    )))
    command.upgrade(config, "0028")
    asyncio.run(sql(plain, "UPDATE characters SET auto_shield = true, class_name = 'monk', "
                    "spells = '[\"counterspell\", \"magic_missile\"]'"))
    command.upgrade(config, "head")
    pack = asyncio.run(sql(
        plain, "SELECT name, quantity, worn FROM inventory_items ORDER BY position, worn"))[0]
    # What counted before is worn now, one of each; the rest stays in the pack.
    assert [tuple(r) for r in pack] == [
        ("Leather Armor", 1, False), ("Chain Mail", 1, False), ("Chain Mail", 1, True),
        ("Shield", 1, True), ("Torch", 5, False),
    ]
    rows = asyncio.run(sql(plain, "SELECT * FROM characters"))[0]
    asyncio.run(sql(admin, f'DROP DATABASE "{name}" WITH (FORCE)'))
    assert rows[0]["name"] == "Vet" and rows[0]["hp"] == 5
    # What was switched on stays automatic; what its owner had left off stays off.
    assert json.loads(rows[0]["reactions"]) == {
        "shield": "auto", "counterspell": "off", "throw_back": "off"}
    assert rows[0]["race"] == "human" and rows[0]["subclass"] == "evoker"
    assert "magic_missile" in rows[0]["spells"] and rows[0]["gold_cp"] == 0
    assert rows[0]["feat_spells"] == "[]" and not rows[0]["feat_cast_used"]


def test_the_host_can_stop_a_slow_dm_answer_and_the_player_can_retry(client, fake):
    host = host_game(client)
    guest = join(client, host)
    url = f"/api/session/{host.session_id}/turn/cancel"
    assert host.call("POST", url).status_code == 409  # nothing to stop yet
    fake.delay = 5
    fake.script = [damage(guest.character_id), Step(text="Too slow.")]
    action_id = uuid4().hex
    with ThreadPoolExecutor(max_workers=1) as pool:
        turn = pool.submit(guest.act, "I search", action_id)
        time.sleep(0.3)
        assert guest.call("POST", url).status_code == 403  # only the host
        assert host.call("POST", url).json() == {"cancelled": True}
        answer = turn.result()
    assert answer.status_code == 502 and "host stopped" in answer.json()["detail"]
    assert host.state()["turns"] == [] and guest.character()["hp"] == guest.character()["max_hp"]
    fake.delay = 0
    fake.script = [Step(text="Found it.")]
    assert guest.act("I search", action_id).status_code == 200  # same action id: a retry


def test_the_snapshot_totals_what_the_model_used(client, fake):
    host = host_game(client)
    assert host.state()["usage"] == {"input": 0, "output": 0, "cached": 0, "turns": 0}
    fake.script = [Step(text="One.", input_tokens=1000, output_tokens=200, cached_tokens=600)]
    host.act("I look around")
    fake.script = [Step(text="Two.", input_tokens=500, output_tokens=100)]
    host.act("I look again")
    state = host.state()
    assert state["usage"] == {"input": 1500, "output": 300, "cached": 600, "turns": 2}
    last = state["turns"][-1]
    assert (last["input_tokens"], last["output_tokens"], last["cached_tokens"]) == (500, 100, 0)


def test_only_the_host_sets_the_reply_length(client, fake):
    host = host_game(client)
    guest = join(client, host)
    url = f"/api/session/{host.session_id}/reply-length"
    assert host.state()["session"]["reply_length"] == "normal"
    assert guest.call("PATCH", url, json={"reply_length": "short"}).status_code == 403
    assert host.call("PATCH", url, json={"reply_length": "huge"}).status_code == 422
    assert host.call("PATCH", url, json={"reply_length": "short"}).status_code == 200
    assert guest.state()["session"]["reply_length"] == "short"
    host.act("I look around")
    assert fake.caps[-1] == 600 and "one or two short paragraphs" in fake.prompts[-1]


def test_the_rules_are_tagged_so_clients_can_skip_the_download(client):
    first = client.get("/api/rules")
    tag = first.headers["etag"]
    assert first.status_code == 200 and isinstance(first.json(), dict) and first.json()
    again = client.get("/api/rules", headers={"If-None-Match": tag})
    assert again.status_code == 304 and again.content == b""
    assert client.get("/api/rules", headers={"If-None-Match": '"other"'}).status_code == 200


def test_free_rolls_and_model_lists_are_rate_limited_per_player(client):
    host = host_game(client)
    guest = join(client, host)
    roll = lambda seat: seat.call("POST", "/api/dice/roll", json={"notation": "1d20"})  # noqa: E731
    assert all(roll(host).status_code == 200 for _ in range(30))
    assert roll(host).status_code == 429
    assert roll(guest).status_code == 200  # someone else's rolls do not count
    models = lambda seat: seat.call("GET", "/api/models")  # noqa: E731
    assert all(models(host).status_code == 200 for _ in range(10))
    assert models(host).status_code == 429
    assert models(guest).status_code == 200


def test_earlier_turns_can_be_read_in_pages(client, fake):
    host = host_game(client)
    for number in range(1, 6):
        fake.script = [Step(text=f"Turn {number}.")]
        host.act(f"Action {number}")
    url = f"/api/session/{host.session_id}/turns"
    page = host.call("GET", url, params={"before": 5, "limit": 2}).json()
    assert [t["sequence"] for t in page["turns"]] == [3, 4] and page["more"] is True
    last = host.call("GET", url, params={"before": 3, "limit": 5}).json()
    assert [t["sequence"] for t in last["turns"]] == [1, 2] and last["more"] is False
    assert host.call("GET", url, params={"before": 1}).json() == {"turns": [], "more": False}
    assert host.call("GET", url, params={"before": 0}).status_code == 422
    assert host.call("GET", url, params={"before": 5, "limit": 500}).status_code == 422
    other = host_game(client)
    assert other.call("GET", url, params={"before": 5}).status_code == 403


def test_a_turn_keeps_one_tag_per_dice_line(client, fake):
    host = host_game(client)
    fake.script = [
        Step(tool_calls=[ToolCall("c", "ability_check", {
            "character_id": host.character_id, "name": "athletics", "dc": 5})]),
        Step(text="You climb."),
    ]
    host.act("I climb the wall")
    turn = host.state()["turns"][-1]
    assert len(turn["log_outcomes"]) == len(turn["log"]) >= 1
    assert turn["log_outcomes"][0] in ("passed", "failed")


def test_the_level_up_endpoint_takes_an_ability_score_improvement(client, fake, database_url):
    host = host_game(client)
    url = "/api/character/level-up"
    assert host.call("POST", url, json={"spells": [], "abilities": {"str": 3}}).status_code == 422
    assert host.call("POST", url, json={"abilities": {"a": 1, "b": 1, "c": 1}}).status_code == 422

    async def ready_for_four():  # three levels of experience, straight into the saved state
        engine = create_async_engine(database_url)
        async with engine.begin() as connection:
            await connection.execute(sql_text(
                "UPDATE characters SET level = 3, xp = 2700 WHERE id = :id"
            ), {"id": host.character_id})
        await engine.dispose()

    asyncio.run(ready_for_four())
    assert host.character()["level_up"]["ability_points"] == 2
    refused = host.call("POST", url, json={"abilities": {"str": 1}})  # a rule, not a shape
    assert refused.status_code == 422 and "+2 to one" in refused.json()["detail"]
    done = host.call("POST", url, json={"abilities": {"str": 1, "con": 1}})
    assert done.status_code == 200, done.text
    sheet = host.character()
    assert sheet["level"] == 4 and sheet["level_up"] is None


def test_the_whole_story_exports_as_markdown_without_chat(client, fake):
    host = host_game(client)
    fake.script = [damage(host.character_id), Step(text="Spikes rise from the floor.")]
    host.act("I step <b>*carefully*</b> forward")
    fake.script = [Step(text="The hall falls quiet.")]
    host.act("I listen")
    host.call("POST", f"/api/session/{host.session_id}/chat", json={"message": "party secret"})
    exported = host.call("GET", f"/api/session/{host.session_id}/export")
    assert exported.status_code == 200, exported.text
    body = exported.json()
    text = body["markdown"]
    assert body["filename"] == "crypt.md" and text.startswith("# Crypt\n")
    assert r"> I step \<b\>\*carefully\*\</b\> forward" in text  # inert in a viewer
    assert "<b>" not in text
    assert "- Trap: Ada fighter takes 3 damage" in text  # the dice line
    assert text.index("Spikes rise") < text.index("I listen") < text.index("The hall falls quiet")
    assert "party secret" not in text
    other = host_game(client)
    assert other.call("GET", f"/api/session/{host.session_id}/export").status_code == 403


def test_a_nudge_reaches_only_the_player_whose_turn_it_is(client, fake):
    url = lambda seat: f"/api/session/{seat.session_id}/combat/nudge"  # noqa: E731
    quiet = host_game(client)
    assert quiet.call("POST", url(quiet)).status_code == 409  # no fight, nobody's turn
    host, guest, _ = start_fight(client, fake)
    assert turn_of(host) == host.character_id
    assert host.call("POST", url(host)).status_code == 409  # one's own turn
    ws = f"/api/ws/session/{host.session_id}"
    with client.websocket_connect(ws) as hosts, client.websocket_connect(ws) as guests:
        hosts.send_json({"type": "auth", "token": host.token})
        guests.send_json({"type": "auth", "token": guest.token})
        receive_until(hosts, "presence")
        receive_until(guests, "presence")
        done = guest.call("POST", url(guest))
        assert done.status_code == 200 and done.json() == {"nudged": "Ada fighter"}
        nudge, _ = receive_until(hosts, "nudge")
        assert nudge["from"] == "Guest"
        assert guest.call("POST", url(guest)).status_code == 429  # once in a while
        guest.call("POST", f"/api/session/{host.session_id}/chat", json={"message": "hi"})
        _, seen = receive_until(guests, "chat")
        assert "nudge" not in [m["type"] for m in seen]


def watch(client, seat):
    return client.websocket_connect(f"/api/ws/session/{seat.session_id}")


def test_everyone_sees_the_reply_while_it_is_written(client, fake, caplog):
    host = host_game(client)
    guest = join(client, host)
    fake.pieces = 0.12
    fake.script = [Step(text="DM: The heavy door groans open upon a hall of pale and silent stone.")]
    with watch(client, host) as one, ThreadPoolExecutor(max_workers=1) as pool:
        one.send_json({"type": "auth", "token": host.token})
        receive_until(one, "presence")
        turn = pool.submit(guest.act, "I push the door", "push-door-1")
        first, seen = receive_until(one, "turn_draft")
        assert "turn_started" in [m["type"] for m in seen]
        assert first["client_action_id"] == "push-door-1" and first["text"].startswith("The heavy")
        with watch(client, guest) as late:  # joining midway shows what is there already
            late.send_json({"type": "auth", "token": guest.token})
            started, _ = receive_until(late, "turn_started")
            assert started["turn"]["draft"].startswith("The heavy")
        finished, seen = receive_until(one, "turn_finished")
        assert turn.result().status_code == 200
    drafts = [m["text"] for m in seen if m["type"] == "turn_draft"]
    assert drafts == sorted(drafts, key=len) and drafts[-1].endswith("silent stone.")
    assert "draft" not in finished["turn"]
    assert host.state()["turns"][-1]["narrative"] == drafts[-1]
    assert "heavy door" not in caplog.text


def test_a_failed_reply_leaves_only_a_draft_behind(client, fake):
    host = host_game(client)
    fake.pieces = 0.03
    fake.script = [damage(host.character_id), LLMError("The model server broke off")]
    fake.script[0] = Step(text="The floor gives way beneath your feet.",
                          tool_calls=fake.script[0].tool_calls)
    with watch(client, host) as socket:
        socket.send_json({"type": "auth", "token": host.token})
        receive_until(socket, "presence")
        assert host.act().status_code == 502
        failed, seen = receive_until(socket, "turn_failed")
    assert "turn_draft" in [m["type"] for m in seen] and "draft" not in failed["turn"]
    assert host.state()["turns"] == [] and host.character()["hp"] == 14


def test_a_client_that_is_behind_misses_drafts_but_stays_connected():
    from app.game.session_actor import SUBSCRIBER_BUFFER, Hub

    hub = Hub()
    slow = hub.subscribe("s", "p")
    hub.turn_draft("s", "too early")  # no turn in progress
    hub.turn_started("s", {"client_action_id": "a"})
    for number in range(3 * SUBSCRIBER_BUFFER):
        hub.turn_draft("s", f"text {number}")
    assert not slow.overflowed.is_set() and slow.queue.qsize() == SUBSCRIBER_BUFFER // 2
    assert hub.active_turn("s")["draft"].endswith(str(3 * SUBSCRIBER_BUFFER - 1))
