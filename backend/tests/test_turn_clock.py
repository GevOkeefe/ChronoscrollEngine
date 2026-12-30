"""The turn timer: when it runs, what it does when time is up, and when it holds back."""

import time
from contextlib import contextmanager

import pytest

from app.game import turn_clock
from app.llm.base import LLMError, Step
from tests.test_game import (  # noqa: F401  (fixtures)
    client, damage, fake, host_game, propose, spawn, start_fight, turn_of,
)

MINUTE = 0.3  # how long a minute lasts here


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(turn_clock, "SECOND", MINUTE / 60)


def limit(seat, seconds=60):
    return seat.call(
        "PATCH", f"/api/session/{seat.session_id}/turn-timer", json={"seconds": seconds})


@contextmanager
def online(client, seat):  # noqa: F811
    with client.websocket_connect(f"/api/ws/session/{seat.session_id}") as socket:
        socket.send_json({"type": "auth", "token": seat.token})
        assert socket.receive_json()["type"] == "snapshot"
        yield socket


def next_clock(socket):
    """The next thing the players are told about the clock. A test that waits in vain fails."""
    for _ in range(60):
        message = socket.receive_json()
        if message["type"] == "turn_clock":
            return message["clock"]
    raise AssertionError("no word about the clock")


def skips(seat):
    return [t["intent"].get("by") for t in seat.state()["turns"] if t["intent"]["type"] == "skip"]


def until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.02)
    raise AssertionError("it never happened")


def test_only_the_host_sets_it_and_only_to_a_listed_time(client, fake):  # noqa: F811
    host, guest, _ = start_fight(client, fake)
    assert host.state()["session"]["turn_seconds"] == 0
    assert limit(guest).status_code == 403
    for wrong in (1, -60, "soon", 61):
        assert limit(host, wrong).status_code == 422
    assert limit(host, 120).json()["session"]["turn_seconds"] == 120


def test_when_time_is_up_the_turn_is_skipped(client, fake):  # noqa: F811
    host, guest, _ = start_fight(client, fake)
    with online(client, guest) as socket:
        limit(host)
        started = next_clock(socket)
        assert started["seconds"] == 60 and 50 < started["left"] <= 60 and not started["paused"]
        assert next_clock(socket) is None  # the DM is telling it
        again = next_clock(socket)  # and now the guest's time runs
        assert 50 < again["left"] <= 60
        assert turn_of(host) == guest.character_id and skips(host) == ["timer"]
        assert host.state()["turns"][-1]["log"][0] == "Ada fighter's turn is skipped"


def test_acting_in_time_gives_the_next_player_the_full_time(client, fake):  # noqa: F811
    host, guest, _ = start_fight(client, fake)
    with online(client, host):
        limit(host)
        for _ in range(3):  # well over a minute in all
            time.sleep(MINUTE * 0.5)
            assert host.act(intent={"type": "pass"}).status_code == 200
            time.sleep(MINUTE * 0.5)
            assert guest.act(intent={"type": "pass"}).status_code == 200
        assert skips(host) == []


def test_it_rests_after_a_round_in_which_nobody_acted(client, fake):  # noqa: F811
    host, guest, _ = start_fight(client, fake)
    with online(client, host) as socket:
        limit(host)
        until(lambda: len(skips(host)) == 2)
        while not (clock := next_clock(socket)) or not clock["paused"]:
            pass
        time.sleep(MINUTE * 2)
        assert skips(host) == ["timer", "timer"]  # a break does not cost the party its life
        with online(client, guest) as late:  # someone who connects now is told so
            assert next_clock(late)["paused"]
        assert host.act(intent={"type": "pass"}).status_code == 200
        until(lambda: len(skips(host)) == 3)  # it is running again


def test_the_dying_roll_their_death_save(client, fake):  # noqa: F811
    host, guest, _ = start_fight(client, fake)
    fake.script = [damage(guest.character_id, "2d6"), Step(text="The floor gives way.")]
    host.act("I kick the floor")
    assert guest.character()["status"] == "dying" and turn_of(host) == guest.character_id
    fake.script = [Step(text="Silence.")]
    with online(client, host):
        limit(host)
        until(lambda: skips(host))
    assert any(
        line.startswith("Death save") for t in host.state()["turns"][-2:] for line in t["log"])
    assert guest.character()["death_successes"] == 1


def test_an_action_that_came_first_is_never_lost(client, fake):  # noqa: F811
    host, guest, _ = start_fight(client, fake)
    with online(client, host):
        limit(host)
        fake.delay = MINUTE * 2  # the DM is still answering when the minute is over
        done = host.act("I parry")
        assert done.status_code == 200
        fake.delay = 0
        assert skips(host) == [] and turn_of(host) == guest.character_id


def test_a_failed_reply_gives_the_player_the_full_time_again(client, fake):  # noqa: F811
    host, _, _ = start_fight(client, fake)
    with online(client, host) as socket:
        limit(host)
        next_clock(socket)
        fake.script = [LLMError("offline")]
        assert host.act("I parry").status_code == 502
        fake.script = [Step(text="Steel rings.")]
        assert next_clock(socket) is None
        assert next_clock(socket)["left"] > 50


def test_a_dm_that_cannot_answer_is_not_asked_for_ever(client, fake):  # noqa: F811
    host, _, _ = start_fight(client, fake)
    fake.script = [LLMError("offline")]
    asked = len(fake.prompts)
    with online(client, host) as socket:
        limit(host)
        while not (clock := next_clock(socket)) or not clock["paused"]:
            pass
        time.sleep(MINUTE * 2)
        assert len(fake.prompts) == asked + 1 and skips(host) == []
        assert turn_of(host) == host.character_id


def test_nobody_is_hurried_without_a_reason(client, fake):  # noqa: F811
    host, guest, _ = start_fight(client, fake)
    limit(host)
    time.sleep(MINUTE * 1.5)
    assert skips(host) == []  # nobody is connected
    with online(client, host):
        time.sleep(MINUTE * 0.5)
    time.sleep(MINUTE * 1.5)
    assert skips(host) == []  # they left before the time was up
    with online(client, host):
        limit(host, 0)
        time.sleep(MINUTE * 1.5)
        assert skips(host) == []  # switched off in the middle of a turn


def test_a_single_player_is_never_hurried(client, fake):  # noqa: F811
    host = host_game(client)
    fake.script = [spawn("goblin"), Step(text="A goblin appears.")]
    host.act()
    with online(client, host):
        limit(host)
        time.sleep(MINUTE * 1.5)
        assert skips(host) == []


def test_an_action_that_waits_for_a_human_dm_is_not_timed(client, fake):  # noqa: F811
    host, guest, _ = start_fight(client, fake)
    watcher = client.post("/api/session/join", json={
        "join_code": host.join_code, "player_name": "Dee"}).json()
    url = f"/api/session/{host.session_id}/dm"
    switched = host.call("POST", url, json={"player_id": watcher["player_id"]})
    assert switched.status_code == 200, switched.text
    with online(client, host):
        limit(host)
        assert host.act("I look for a way round").status_code == 200
        assert host.state()["encounter"]["awaiting"] == host.character_id
        time.sleep(MINUTE * 1.5)
        assert skips(host) == []


def test_suggesting_a_way_out_renews_the_time_once(client, fake):  # noqa: F811
    host, _, _ = start_fight(client, fake)
    with online(client, host) as socket:
        limit(host)
        next_clock(socket)
        time.sleep(MINUTE * 0.6)
        assert propose(host, "flee").status_code == 201
        assert next_clock(socket)["left"] > 50
        until(lambda: skips(host))  # nobody agreed: the fight goes on
        assert host.state()["rest"] is None
