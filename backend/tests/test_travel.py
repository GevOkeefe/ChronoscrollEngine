"""The places a party knows, and the trips between them."""

import asyncio
import json
import random
import time

import asyncpg
import pytest
from alembic import command
from alembic.config import Config

from app.game.engine import GameState, RestProposal, TurnContext
from app.game.place import MAX_VISITED, Place, find, forget, remember
from app.game.travel import check_can_travel, resolve_travel, stages
from app.llm.base import LLMError, Step
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from app.rules.habitats import HABITATS
from tests.conftest import ROOT, ScriptedRng
from tests.test_game import client, fake, host_game, join, ready  # noqa: F401  (fixtures)
from tests.test_journal import play, until
from tests.test_place import answer
from tests.test_rules import hero
from tests.test_wandering import party

MINE = Place(kind="underground", name="the old mine")
INN = Place(kind="settlement", name="the Gilded Flagon")
WOOD = Place(kind="forest", name="Blackwood")
COMES, NOT = 1, 20  # a roll of the d20 on each stage


# --- the list -----------------------------------------------------------------


def names(visited):
    return [one["name"] for one in visited]


def test_places_are_remembered_by_name():
    known = remember(remember([], MINE), INN)
    assert known == [{"kind": "settlement", "name": "the Gilded Flagon"},
                     {"kind": "underground", "name": "the old mine"}]
    again = remember(known, Place(kind="ruins", name="Old Mine", through=9))
    assert again == [{"kind": "ruins", "name": "Old Mine"}, known[0]]
    assert remember(remember([], MINE), MINE) == remember([], MINE)
    assert find(again, "THE OLD MINE").kind == "ruins" and find(again, "the inn") is None


@pytest.mark.parametrize("place", [
    Place(), Place(kind="forest"), Place(kind="forest", name="a forest trail"),
    Place(kind="road", name="An old road"),
])
def test_a_place_without_a_name_is_not(place):
    known = remember([], INN)
    assert remember(known, place) == known


def test_names_that_only_look_like_articles_stay():
    assert names(remember([], Place(kind="ruins", name="Anvil Keep"))) == ["Anvil Keep"]


def test_the_oldest_gives_way():
    known = []
    for n in range(MAX_VISITED + 3):
        known = remember(known, Place(kind="road", name=f"Inn {n}"))
    assert len(known) == MAX_VISITED and names(known)[-1] == "Inn 3"


def test_forgetting():
    known = remember(remember([], MINE), INN)
    assert names(forget(known, "Old Mine")) == ["the Gilded Flagon"]
    assert forget(known, "the moon") is None


def test_an_old_game_starts_with_where_it_is(database_url):
    """The real migration, on a database of its own."""
    server, name = database_url.rsplit("/", 1)
    name = name.replace("_test", "_old_test")
    config = Config()
    config.set_main_option("script_location", str(ROOT / "alembic"))
    config.attributes["database_url"] = f"{server}/{name}"
    plain = server.replace("+asyncpg", "")

    async def sql(database, *statements):
        connection = await asyncpg.connect(f"{plain}/{database}")
        try:
            return [await connection.fetch(one) for one in statements][-1]
        finally:
            await connection.close()

    drop = f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'
    asyncio.run(sql("postgres", drop, f'CREATE DATABASE "{name}"'))
    try:
        command.upgrade(config, "0025")
        places = ({"kind": "ruins", "name": "Anvil Keep", "through": 3},
                  {"kind": "forest", "name": "a trail", "through": 3},
                  {"kind": "road", "name": "", "through": 1}, {})
        asyncio.run(sql(name, *(
            "INSERT INTO sessions (id, title, join_code, provider_id, model_id, encounter, loot, "
            f"companions, active_spells, version, place) VALUES (gen_random_uuid(), '{n}', "
            f"'code{n}', 'x', 'y', '{{}}', '{{}}', '[]', '[]', 1, '{json.dumps(place)}')"
            for n, place in enumerate(places))))
        command.upgrade(config, "0026")
        rows = asyncio.run(sql(name, "SELECT visited FROM sessions ORDER BY title"))
        assert [json.loads(r["visited"]) for r in rows] == [
            [{"kind": "ruins", "name": "Anvil Keep"}], [], [], []]
        command.downgrade(config, "0025")
    finally:
        asyncio.run(sql("postgres", drop))


# --- the trip -----------------------------------------------------------------


@pytest.mark.parametrize("here, there, through", [
    (MINE, WOOD, ("underground", "road", "forest")),
    (INN, MINE, ("road", "road", "underground")),
    (Place(), INN, ("road", "road", "road")),
    (INN, Place(kind="settlement", name="the temple"), ()),
])
def test_the_country_on_the_way(here, there, through):
    assert stages((here.kind, there.kind), 1 if through == () else 3) == through


def arrives(turn, here, there, how_often):
    return resolve_travel(turn, here, there, how_often)[0].name == there.name


def test_a_quiet_trip_arrives():
    turn = party(1, 1, NOT, NOT, NOT)
    place, scene = resolve_travel(turn, MINE, INN, "often")
    assert place.name == INN.name and "arrives" in scene and not turn.living_enemies()
    assert turn.log == ["The party sets out for the Gilded Flagon",
                        "The party reaches the Gilded Flagon"]


@pytest.mark.parametrize("quiet, kind", [(0, "underground"), (1, "road"), (2, "forest")])
def test_creatures_of_each_stage_can_stop_it(quiet, kind):
    turn = party(1, 1, *[NOT] * quiet, COMES, 1, 1)
    place, scene = resolve_travel(turn, MINE, WOOD, "sometimes")
    assert (place.kind, place.name) == (kind, "") and "has not arrived" in scene
    enemies = turn.living_enemies()
    assert enemies and {e.monster for e in enemies} <= set(HABITATS[kind])
    assert MONSTERS[enemies[0].monster].name in scene
    assert turn.state.encounter.order  # initiative is rolled before the story is told
    assert any("interrupted" in line for line in turn.log)


def test_nobody_comes_between_two_places_among_people_or_if_the_host_says_so():
    temple = Place(kind="settlement", name="the temple")
    turn = party(1, 1, *[COMES] * 9)
    assert arrives(turn, INN, temple, "often")
    assert arrives(turn, MINE, WOOD, "off")


def test_a_trip_counts_as_three_travelling_actions():
    turn = party(1, 1, *[COMES] * 9)
    turn.state.encounter.quiet = 0  # a fight is just over
    assert arrives(turn, MINE, WOOD, "often")
    assert turn.state.encounter.quiet == 3
    assert arrives(turn, WOOD, MINE, "often")  # the sixth ends the pause
    assert not arrives(turn, MINE, WOOD, "often")


def test_a_wounded_party_is_left_alone():
    turn = party(1, 1, *[COMES] * 9)
    turn.actor.hp = 1
    assert arrives(turn, MINE, WOOD, "often") and turn.actor.hp == 1


def test_short_spells_and_sneaking_end():
    bless, armor = (hero("cleric", character_id="c1", level=3),
                    hero("wizard", character_id="c2", level=3))
    armor.spells = [*armor.spells, "mage_armor"]
    bless.spells = [*bless.spells, "bless"]
    turn = TurnContext(GameState(characters={"c1": bless, "c2": armor}), "c1", ScriptedRng())
    turn.cast("bless", 1, None)
    turn.actor_id, turn.action_used = "c2", False
    turn.cast("mage_armor", 1, "c2")
    turn.state.encounter.stealth = {"c1": 20}
    resolve_travel(turn, MINE, WOOD, "off")
    assert [s.spell for s in turn.state.spells] == ["mage_armor"]
    assert turn.state.encounter.stealth == {}


def test_when_nobody_can_set_out():
    turn = party(2)
    with pytest.raises(RuleError, match="there already"):
        check_can_travel(turn, MINE, Place(kind="ruins", name="Old Mine"))
    for c in turn.state.characters.values():
        c.hp, c.death_successes = 0, 3
    with pytest.raises(RuleError, match="Nobody is able"):
        check_can_travel(turn, MINE, INN)
    turn.state.characters["c1"].death_successes = 0
    with pytest.raises(RuleError, match="must be stabilised"):
        check_can_travel(turn, MINE, INN)
    turn = party()
    turn.spawn_enemy("goblin")
    with pytest.raises(RuleError, match="enemies"):
        check_can_travel(turn, MINE, INN)


@pytest.mark.parametrize("seed", range(20))
def test_any_trip_ends_somewhere(seed):
    rng = random.Random(seed)
    turn = party(rng.randint(1, 6), rng.randint(1, 5), rng=rng)
    here, there = (Place(kind=rng.choice([*HABITATS, "settlement"]), name=n) for n in "XY")
    place, scene = resolve_travel(turn, here, there, "often")
    assert (place.name == there.name) == (not turn.living_enemies()) and scene


def test_old_proposals_still_load():
    assert RestProposal.model_validate({"kind": "long", "proposed_by": "c1"}).place == ""


# --- the game -----------------------------------------------------------------


def been_to(seat, fake, *places):  # noqa: F811
    """Play one action in each place."""
    for name, kind in places:
        fake.place = answer(name, kind)
        play(seat, 1, fake)
        until(lambda: (seat.state()["place"] or {}).get("name") == name, name)
    fake.script = [Step(text="The road is long and dusty.")]


def suggest(seat, name="the old mine"):
    return seat.call("POST", f"/api/session/{seat.session_id}/rest",
                     json={"type": "travel", "place": name})


def test_the_party_travels_once_all_agree(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    been_to(host, fake, ("the old mine", "underground"), ("the inn", "settlement"))
    assert names(host.state()["places"]) == ["the inn", "the old mine"]
    proposal = suggest(guest)
    assert proposal.status_code == 201, proposal.text
    assert proposal.json()["rest"]["place"] == "the old mine"
    assert ready(guest).json()["place"]["name"] == "the inn"  # still waiting for the host
    questions = len(fake.place_questions)
    done = ready(host).json()
    assert done["place"] == {"kind": "underground", "name": "the old mine", "light": "dark"}
    assert names(done["places"]) == ["the old mine", "the inn"] and done["rest"] is None
    turn = done["turns"][-1]
    assert turn["action_text"] == "The party travels to the old mine."
    assert turn["intent"]["type"] == "travel" and "dusty" in turn["narrative"]
    assert "the old mine (underground)" in fake.prompts[-1]  # told from where they are now
    assert "arrives without trouble" in fake.prompts[-1]
    time.sleep(0.05)
    assert len(fake.place_questions) == questions  # the server knows, so nobody is asked
    story = host.call("GET", f"/api/session/{host.session_id}/export").text
    assert "The party travels to the old mine" in story


def test_the_host_need_not_wait_and_either_can_call_it_off(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    been_to(host, fake, ("the old mine", "underground"), ("the inn", "settlement"))
    suggest(guest)
    base = f"/api/session/{host.session_id}/rest"
    assert guest.call("POST", f"{base}/start").status_code == 403
    assert guest.call("DELETE", base).json()["rest"] is None
    suggest(host)
    assert host.call("POST", f"{base}/start").json()["place"]["name"] == "the old mine"


def test_what_is_refused(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    assert suggest(host).status_code == 404
    been_to(host, fake, ("the old mine", "underground"), ("the inn", "settlement"))
    assert suggest(host, "the dragon's hoard").status_code == 404
    assert suggest(host, "").status_code == 404
    assert suggest(host, "x" * 41).status_code == 422
    assert "already" in suggest(host, "The Inn").text
    session = f"/api/session/{host.session_id}"
    host.call("PATCH", f"{session}/journal", json={"on": False})
    assert host.state()["places"] == [] and suggest(host).status_code == 409
    host.call("PATCH", f"{session}/journal", json={"on": True})
    assert len(host.state()["places"]) == 2
    stranger = host_game(client)
    assert stranger.call("POST", f"{session}/rest", json={
        "type": "travel", "place": "the old mine"}).status_code in (403, 404)
    assert guest.state()["rest"] is None


def test_a_failed_reply_leaves_the_party_where_it_was(client, fake):  # noqa: F811
    host = host_game(client)
    been_to(host, fake, ("the old mine", "underground"), ("the inn", "settlement"))
    suggest(host)
    fake.script = [LLMError("offline")]
    assert ready(host).status_code == 502
    state = host.state()
    assert state["place"]["name"] == "the inn" and state["rest"]["place"] == "the old mine"


def test_an_answer_on_its_way_does_not_undo_the_trip(client, fake):  # noqa: F811
    host = host_game(client)
    been_to(host, fake, ("the old mine", "underground"), ("the inn", "settlement"))
    fake.place, fake.place_delay = answer("the cellar", "underground"), 0.3
    play(host, 1, fake)
    until(lambda: len(fake.place_questions) == 3)
    suggest(host)
    assert ready(host).json()["place"]["name"] == "the old mine"
    time.sleep(0.5)
    state = host.state()
    assert state["place"]["name"] == "the old mine"
    assert names(state["places"]) == ["the old mine", "the inn"]


def test_taking_a_place_off_the_list(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    been_to(host, fake, ("the old mine", "underground"), ("the inn", "settlement"))
    url = f"/api/session/{host.session_id}/places"
    assert guest.call("DELETE", url, params={"name": "the inn"}).status_code == 403
    assert host.call("DELETE", url, params={"name": "the moon"}).status_code == 404
    assert host.call("DELETE", url).status_code == 422
    suggest(host)
    assert host.call("DELETE", url, params={"name": "Old Mine"}).status_code == 409
    host.call("DELETE", f"/api/session/{host.session_id}/rest")
    kept = host.call("DELETE", url, params={"name": "Old Mine"}).json()
    assert names(kept["places"]) == ["the inn"]


def test_a_human_dungeon_master_keeps_the_list(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    been_to(host, fake, ("the old mine", "underground"), ("the inn", "settlement"))
    suggest(host)
    host.call("POST", f"/api/session/{host.session_id}/dm", json={"player_id": guest.player_id})
    # The trip that was suggested is no longer the party's to make.
    assert host.state()["rest"] is None and host.state()["place"]["name"] == "the inn"
    assert suggest(host).status_code == 403
    place = f"/api/session/{host.session_id}/place"
    moved = guest.call("PATCH", place, json={"kind": "swamp", "name": "the Sunken Abbey"}).json()
    assert names(moved["places"]) == ["the Sunken Abbey", "the inn", "the old mine"]
    url = f"/api/session/{host.session_id}/places"
    assert host.call("DELETE", url, params={"name": "the inn"}).status_code == 403
    kept = guest.call("DELETE", url, params={"name": "the inn"}).json()
    assert names(kept["places"]) == ["the Sunken Abbey", "the old mine"]
