"""Accounts: keeping a seat, and getting it back on another device."""

from uuid import uuid4

from app.accounts import hash_password, verify_password
from app.request_log import redact
from tests.test_game import Seat, client, fake, host_game, join  # noqa: F401 (fixtures)

PASSWORD = "correct horse battery"


def _register(client, name=None):
    name = name or f"user{uuid4().hex[:10]}"
    response = client.post(
        "/api/account/register", json={"username": name, "password": PASSWORD}
    )
    assert response.status_code == 201, response.text
    return name, {"X-Account-Token": response.json()["account_token"]}


def _me(client, headers):
    response = client.get("/api/account/me", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _claim(seat, account):
    return seat.client.post("/api/account/claim", headers={**seat.headers, **account})


def test_passwords_are_stored_only_as_salted_hashes():
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)
    assert first != second and PASSWORD not in first
    assert verify_password(PASSWORD, first) and not verify_password("wrong", first)
    assert not verify_password(PASSWORD, "garbage")


def test_secrets_stay_out_of_the_log():
    body = {"password": "a", "current_password": "b", "new_password": "c"}
    assert set(redact(body).values()) == {"[redacted]"}


def test_register_log_in_and_log_out(client, fake):
    name, headers = _register(client)
    assert _me(client, headers) == {"username": name.lower(), "games": []}
    taken = client.post("/api/account/register",
                        json={"username": name.upper(), "password": PASSWORD})
    assert taken.status_code == 409
    again = client.post("/api/account/login",
                        json={"username": name.upper(), "password": PASSWORD})
    assert again.status_code == 200
    client.post("/api/account/logout", headers=headers)
    assert client.get("/api/account/me", headers=headers).status_code == 401


def test_weak_names_and_passwords_are_refused(client, fake):
    for body in ({"username": "ab", "password": PASSWORD},
                 {"username": "has space", "password": PASSWORD},
                 {"username": "someone", "password": "short"}):
        assert client.post("/api/account/register", json=body).status_code == 422


def test_wrong_passwords_are_limited(client, fake):
    name, _ = _register(client)
    codes = [
        client.post("/api/account/login",
                    json={"username": name, "password": "nope"}).status_code
        for _ in range(10)
    ]
    assert codes[:8] == [401] * 8 and codes[-1] == 429
    unknown = client.post("/api/account/login",
                          json={"username": "nobody_here", "password": "nope"})
    assert unknown.json()["detail"] == "Wrong username or password"


def test_a_character_is_recovered_on_another_device(client, fake):
    _, headers = _register(client)
    made = client.post("/api/session/new", headers=headers,
                       json={"title": "Keep", "player_name": "Host"})
    assert made.status_code == 201, made.text
    old = Seat(client, made.json())
    old.make_character()
    game, = _me(client, headers)["games"]
    assert game["title"] == "Keep" and game["is_host"]
    assert game["character"]["class_name"] == "fighter"

    back = client.post(f"/api/account/games/{old.session_id}/resume", headers=headers)
    assert back.status_code == 200, back.text
    new = Seat(client, back.json())
    new.character_id = old.character_id
    assert new.character()["name"] == "Ada fighter"
    # The device that held the seat is signed out of it.
    assert old.call("GET", f"/api/session/{old.session_id}").status_code == 401


def test_an_existing_seat_can_be_saved_to_an_account(client, fake):
    host = host_game(client)
    assert host.state()["players"][0]["linked"] is False
    _, headers = _register(client)
    claimed = _claim(host, headers)
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["players"][0]["linked"] is True
    assert _me(client, headers)["games"][0]["session_id"] == host.session_id
    _, other = _register(client)
    assert _claim(host, other).status_code == 409


def test_one_account_has_one_seat_in_a_game(client, fake):
    host = host_game(client)
    guest = join(client, host)
    _, headers = _register(client)
    assert _claim(guest, headers).status_code == 200
    assert _claim(host, headers).status_code == 409
    code = host.state()["session"]["join_code"]
    again = client.post("/api/session/join", headers=headers,
                        json={"join_code": code, "player_name": "Again"})
    assert again.status_code == 201
    assert len(host.state()["players"]) == 2  # the same seat, not a third


def test_others_cannot_resume_a_seat_and_removed_players_lose_theirs(client, fake):
    host = host_game(client)
    _, headers = _register(client)
    code = host.state()["session"]["join_code"]
    joined = client.post("/api/session/join", headers=headers,
                         json={"join_code": code, "player_name": "Guest"}).json()
    _, stranger = _register(client)
    url = f"/api/account/games/{host.session_id}/resume"
    assert client.post(url, headers=stranger).status_code == 404
    assert client.post(url).status_code == 401
    host.call("DELETE", f"/api/session/{host.session_id}/players/{joined['player_id']}")
    assert client.post(url, headers=headers).status_code == 404


def test_changing_the_password_logs_out_other_devices(client, fake):
    name, first = _register(client)
    login = client.post(
        "/api/account/login", json={"username": name, "password": PASSWORD}
    )
    second = {"X-Account-Token": login.json()["account_token"]}
    body = {"current_password": "wrong", "new_password": "another long one"}
    change = "/api/account/password"
    assert client.post(change, headers=first, json=body).status_code == 403
    body["current_password"] = PASSWORD
    assert client.post(change, headers=first, json=body).status_code == 200
    assert client.get("/api/account/me", headers=first).status_code == 200
    assert client.get("/api/account/me", headers=second).status_code == 401


def test_a_made_up_login_is_refused(client, fake):
    response = client.post(
        "/api/session/new", headers={"X-Account-Token": "made-up"},
        json={"title": "x", "player_name": "y"},
    )
    assert response.status_code == 401
