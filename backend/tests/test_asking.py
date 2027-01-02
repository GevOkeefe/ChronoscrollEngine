"""Questions to a player in the middle of a turn."""

import asyncio
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.game import asking
from app.game.asking import Asker, Question
from app.llm.base import Step, ToolCall
from tests.conftest import Answers
from tests.test_game import Seat, client, fake, receive_until  # noqa: F401 (fixtures)
from tests.test_wards import log, struck, used, wizard

GOBLIN = ToolCall("s", "spawn_enemy", {"monster": "goblin", "name": "Snik", "count": 1})


def asked(*answers, **kwargs):
    """A wizard whose player is asked about Shield, and answers so."""
    turn = wizard("shield", **kwargs)
    turn.asker = Answers(*answers)
    return turn


# --- what the engine does with the answer -----------------------------------------

@pytest.mark.parametrize("answer", ["yes", "no"])
def test_shield_is_cast_only_if_the_player_says_so(answer):
    turn = asked(answer)
    armor, hp = turn.armor_class(turn.actor), turn.actor.hp
    struck(turn, armor - 4)
    question = turn.asker.questions[0]
    assert question.title == "Shield" and question.cost == "level 1 slot"
    assert question.text == f"Goblin 1 hits {turn.actor.name}: {armor} against AC {armor}"
    assert used(turn) == (answer == "yes") and (turn.actor.hp == hp) == (answer == "yes")
    assert ("casts Shield" in log(turn)) == (answer == "yes")


def test_nobody_is_asked_when_it_would_not_help():
    turn = asked("yes")
    struck(turn, 2)
    struck(turn, 20)
    assert turn.asker.questions == []


def test_off_and_automatic_are_never_asked():
    for how, spent in (("off", 0), ("auto", 1)):
        turn = asked("yes")
        turn.actor.reactions = {"shield": how}
        struck(turn, turn.armor_class(turn.actor) - 4)
        assert turn.asker.questions == [] and used(turn) == spent


def test_with_nobody_to_ask_only_what_is_free_is_done():
    turn = wizard("shield")
    struck(turn, turn.armor_class(turn.actor) - 4)
    assert used(turn) == 0
    thief = wizard(class_name="rogue")
    thief.actor.reactions = {"uncanny_dodge": "ask"}
    struck(thief, 19)
    assert "rolls with the blow" in log(thief)


# --- waiting ----------------------------------------------------------------------

def question(**more):
    return Question("c1", "p1", "Ada", "reaction", "Shield", "A hit", **more)


def ask_in_a_thread(monkeypatch, answer=None, present=True, seconds=5.0, patience=60.0, **more):
    """Put a question from another thread, as the engine does; what was shown meanwhile."""
    monkeypatch.setattr(asking, "SECONDS", seconds)
    monkeypatch.setattr(asking, "PATIENCE", patience)
    shown = []

    async def play():
        asker = Asker(shown.append, lambda player: present)
        loop = asyncio.get_running_loop()
        waiting = loop.run_in_executor(None, asker.put, question(**more))
        while answer and not asker.question:
            await asyncio.sleep(0.005)
        if answer:
            assert not asker.settle("another", "yes")
            assert asker.settle(asker.question.id, answer)
        return await waiting

    return asyncio.run(play()), shown


def test_an_answer_ends_the_wait(monkeypatch):
    answer, shown = ask_in_a_thread(monkeypatch, "yes", cost="level 1 slot")
    assert answer == "yes" and shown[0]["cost"] == "level 1 slot" and shown[1] is None
    assert shown[0]["options"] == [{"key": "yes", "label": "Yes"}, {"key": "no", "label": "No"}]
    assert 0 < shown[0]["left"] <= 5


def test_no_answer_in_time_means_no(monkeypatch):
    answer, shown = ask_in_a_thread(monkeypatch, seconds=0.05, default="yes")
    assert answer == "no" and len(shown) == 2


def test_an_absent_player_is_not_waited_for(monkeypatch):
    answer, shown = ask_in_a_thread(monkeypatch, present=False, default="yes")
    assert answer == "yes" and shown == []


def test_patience_runs_out(monkeypatch):
    answer, shown = ask_in_a_thread(monkeypatch, patience=0.0, default="yes")
    assert answer == "yes" and shown == []


def test_the_event_loop_itself_never_waits():
    async def play():
        return Asker(lambda view: None, lambda player: True).put(question())

    assert asyncio.run(play()) == "no"


# --- over the wire -----------------------------------------------------------------

def table(client, fake):  # noqa: F811
    """A host who fights and a guest who is a wizard with Shield, and the goblin's turn comes
    after the host's."""
    host = Seat(client, client.post("/api/session/new", json={
        "title": "Crypt", "player_name": "Host"}).json())
    host.make_character("wizard", spells=with_shield())
    fake.script = [Step(tool_calls=[GOBLIN]), Step(text="Snik leaps out.")]
    assert host.act("I look around").status_code == 200
    return host


def with_shield():
    from tests.conftest import auto_choices
    spells = auto_choices("wizard")["spells"]
    return spells if "shield" in spells else [*spells[:-1], "shield"]


def listen(socket, seat):
    socket.send_json({"type": "auth", "token": seat.token})
    receive_until(socket, "presence")


def play_and_answer(client, host, socket, answer):  # noqa: F811
    """The host passes, the goblin attacks, and `answer` deals with the question."""
    client.app.state.manager._rng.fallback = 12  # the goblin hits, unless Shield stops it
    with ThreadPoolExecutor(1) as pool:
        acting = pool.submit(host.act, "I wait", None, {"type": "pass"})
        manager = client.app.state.manager
        while not (question_ := manager.open_question(host.session_id)):
            assert not acting.done(), acting.result().text  # it was never asked
            time.sleep(0.01)
        shown, _ = receive_until(socket, "question")
        assert shown["question"]["id"] == question_["id"]
        before = host.state()
        answer(question_)
        response = acting.result(20)
    return question_, before, response


def reply(seat, asked, answer):
    return seat.call("POST", f"/api/session/{seat.session_id}/answer", json={
        "question_id": asked["id"], "answer": answer})


@pytest.mark.parametrize("answer, hurt", [("yes", False), ("no", True)])
def test_a_turn_waits_for_the_players_answer(client, fake, answer, hurt):  # noqa: F811
    host = table(client, fake)
    fake.script = [Step(text="Steel flashes.")]
    hp = host.character()["hp"]
    with client.websocket_connect(f"/api/ws/session/{host.session_id}") as socket:
        listen(socket, host)
        asked_, before, response = play_and_answer(
            client, host, socket,
            lambda q: reply(host, q, answer).raise_for_status())
        assert asked_["character_id"] == host.character_id and asked_["title"] == "Shield"
        closed, _ = receive_until(socket, "question")
        assert closed["question"] is None
    assert response.status_code == 200
    # Nothing was saved while the game waited.
    assert before["characters"][0]["hp"] == hp and before["turns"][-1]["action_text"] != "I wait"
    after = host.character()
    assert (after["hp"] < hp) == hurt and after["spell_slots"]["1"]["used"] == (not hurt)
    assert reply(host, asked_, "yes").status_code == 409  # too late


def test_only_the_player_decides_but_the_host_may_refuse(client, fake):  # noqa: F811
    host = Seat(client, client.post("/api/session/new", json={
        "title": "Crypt", "player_name": "Host"}).json())
    guest = Seat(client, client.post("/api/session/join", json={
        "join_code": host.join_code, "player_name": "Guest"}).json())
    other = Seat(client, client.post("/api/session/join", json={
        "join_code": host.join_code, "player_name": "Other"}).json())
    guest.make_character("wizard", spells=with_shield())
    fake.script = [Step(tool_calls=[GOBLIN]), Step(text="Snik leaps out.")]
    assert guest.act("I look around").status_code == 200
    fake.script = [Step(text="Steel flashes.")]
    statuses = []

    def decide(asked_):
        statuses.append(reply(host, asked_, "yes").status_code)
        statuses.append(reply(other, asked_, "no").status_code)
        statuses.append(reply(guest, asked_, "perhaps").status_code)
        statuses.append(reply(host, asked_, "no").status_code)

    with client.websocket_connect(f"/api/ws/session/{host.session_id}") as socket:
        listen(socket, guest)
        play_and_answer(client, guest, socket, decide)
    assert statuses == [403, 403, 422, 200]


def test_someone_who_connects_meanwhile_sees_the_question(client, fake):  # noqa: F811
    host = table(client, fake)
    fake.script = [Step(text="Steel flashes.")]
    url = f"/api/ws/session/{host.session_id}"

    def look_then_answer(asked_):
        with client.websocket_connect(url) as second:
            second.send_json({"type": "auth", "token": host.token})
            seen, _ = receive_until(second, "question")
            assert seen["question"]["id"] == asked_["id"]
        reply(host, asked_, "no")

    with client.websocket_connect(url) as socket:
        listen(socket, host)
        play_and_answer(client, host, socket, look_then_answer)


def test_a_removed_player_is_not_waited_for(client, fake):  # noqa: F811
    host = Seat(client, client.post("/api/session/new", json={
        "title": "Crypt", "player_name": "Host"}).json())
    guest = Seat(client, client.post("/api/session/join", json={
        "join_code": host.join_code, "player_name": "Guest"}).json())
    guest.make_character("wizard", spells=with_shield())
    fake.script = [Step(tool_calls=[GOBLIN]), Step(text="Snik leaps out.")]
    assert guest.act("I look around").status_code == 200
    fake.script = [Step(text="Steel flashes.")]
    started = time.monotonic()
    path = f"/api/session/{host.session_id}/players/{guest.player_id}"
    with client.websocket_connect(f"/api/ws/session/{host.session_id}") as watching:
        listen(watching, host)
        with client.websocket_connect(f"/api/ws/session/{host.session_id}") as socket:
            listen(socket, guest)
            _, _, response = play_and_answer(
                client, guest, watching, lambda q: host.call("DELETE", path))
    assert response.status_code == 403 and time.monotonic() - started < 15


def test_an_ability_may_also_lead_to_a_question(client, fake):  # noqa: F811
    """What ends a turn without the Dungeon Master: creatures act there as well."""
    host = Seat(client, client.post("/api/session/new", json={
        "title": "Crypt", "player_name": "Host"}).json())
    host.make_character("druid", level=2)
    fake.script = [Step(tool_calls=[GOBLIN]), Step(text="Snik leaps out.")]
    assert host.act("I look around").status_code == 200
    done = host.call("POST", "/api/character/abilities", json={"ability": "wild_shape"})
    assert done.status_code == 200 and "attacks" in " ".join(done.json()["turns"][-1]["log"])


def test_a_question_stops_the_turn_timer(client, fake):  # noqa: F811
    """A wizard is asked while the fighter's turn ends; the clock of the next turn waits."""
    host = Seat(client, client.post("/api/session/new", json={
        "title": "Crypt", "player_name": "Host"}).json())
    host.make_character()
    guest = Seat(client, client.post("/api/session/join", json={
        "join_code": host.join_code, "player_name": "Guest"}).json())
    guest.make_character("wizard", spells=with_shield())
    fake.script = [Step(tool_calls=[GOBLIN]), Step(text="Snik leaps out.")]
    assert host.act("I look around").status_code == 200
    fake.script = [Step(text="Steel flashes.")]
    order = host.state()["encounter"]["order"]
    first, last = (
        (host, guest) if order[0]["id"] == host.character_id else (guest, host))
    assert first.act("I wait", None, {"type": "pass"}).status_code == 200
    path = f"/api/session/{host.session_id}/turn-timer"
    manager = client.app.state.manager
    clocks = []

    def look(asked_):
        assert asked_["player_id"] == guest.player_id
        host.call("PATCH", path, json={"seconds": 30})  # a snapshot must not start it again
        clocks.append(manager.turn_clock(host.session_id))
        reply(guest, asked_, "no")

    with client.websocket_connect(f"/api/ws/session/{host.session_id}") as socket:
        listen(socket, guest)
        assert host.call("PATCH", path, json={"seconds": 60}).status_code == 200
        assert manager.turn_clock(host.session_id) is not None
        play_and_answer(client, last, socket, look)
        assert manager.turn_clock(host.session_id) is not None  # the next turn has its time
    assert clocks == [None]
