"""The clock, the map with its roads, trips that take their hours, and the helm that needs none."""

import math

import pytest

from app.game import atlas, clock
from app.game.atlas import arrive, drawn, guess, set_road, shortest, without
from app.game.clock import DAY, START, follow, light_at, part_of, view
from app.game.place import MAX_VISITED, Place, hours_told
from app.game.rest import resolve_night
from app.game.state import RestProposal
from app.game.travel import (
    MOST_STAGES, Trip, helm_of, meetings, plan, resolve_teleport, resolve_travel, stages, told,
)
from app.rules import gear
from app.rules.character import RuleError
from app.rules.habitats import HABITATS
from tests.conftest import ScriptedRng
from tests.test_game import client, fake, host_game, join, ready  # noqa: F401  (fixtures)
from tests.test_gear import carry
from tests.test_journal import play, until
from tests.test_place import answer
from tests.test_travel import been_to, suggest
from tests.test_wandering import party

INN = Place(kind="settlement", name="the Gilded Flagon")
MINE = Place(kind="underground", name="the old mine")
WOOD = Place(kind="forest", name="Blackwood")
KEEP = Place(kind="ruins", name="Anvil Keep")


# --- what time it is ----------------------------------------------------------------

def test_the_clock_reads_as_people_do():
    assert view(START) == {"day": 1, "time": "08:00", "part": "morning"}
    assert view(DAY + 23 * 60 + 5) == {"day": 2, "time": "23:05", "part": "night"}
    assert [part_of(h * 60) for h in (0, 5, 7, 11, 14, 18, 21)] == [
        "night", "dawn", "morning", "midday", "afternoon", "dusk", "night"]
    assert "day 1 of the adventure, morning" in clock.prompt_line(START)


@pytest.mark.parametrize("now, part, then", [
    (8 * 60, "dusk", 19 * 60), (8 * 60, "morning", 8 * 60), (8 * 60, "unsaid", 8 * 60),
    (22 * 60, "dawn", DAY + 6 * 60),  # dawn breaks, and it is the next day
    (23 * 60, "night", 23 * 60), (15 * 60, "morning", DAY + 8 * 60),
    (12 * 60, "morning", 12 * 60),  # a slip of the model, not the next day
    (20 * 60, "afternoon", 20 * 60), (8 * 60, "", 8 * 60),
])
def test_it_follows_the_story_but_never_back(now, part, then):
    assert follow(now, part) == then >= now


def test_the_light_outdoors_follows_it():
    noon, midnight = 12 * 60, DAY
    assert light_at(noon, "forest") == "sun" and light_at(midnight, "forest") == "dark"
    assert light_at(midnight, "settlement") == "lit"
    assert light_at(noon, "underground", "dark") == "dark"
    assert light_at(noon, "", "lit") == "lit"


# --- how far it is ------------------------------------------------------------------

@pytest.mark.parametrize("took, unit, hours", [
    (3, "hours", 3), (0.5, "days", 5), (1, "days", 10), (2, "days", 34), (5, "days", 72),
    (20, "minutes", 1), (0, "unsaid", None), (4, "unsaid", None), (-2, "hours", None),
    (True, "hours", None), ("3", "hours", None), (1e9, "days", None), (3, "moons", None),
])
def test_the_hours_are_reckoned_by_the_server(took, unit, hours):
    assert hours_told({"took": took, "unit": unit}) == hours


def test_answers_without_them_still_work():
    assert hours_told({}) is None and hours_told({"took": [3], "unit": {"a": 1}}) is None


def walked(*legs):
    """The map after reaching each place, with the hours the story gave."""
    visited, roads = [], []
    for place, hours in legs:
        visited, roads = arrive(visited, roads, place, hours)
    return visited, roads


def test_a_first_visit_makes_a_road():
    visited, roads = walked((INN, None), (MINE, 5), (WOOD, None), (INN, 2))
    assert [v["name"] for v in visited] == [INN.name, WOOD.name, MINE.name]
    assert {(*r["between"], r["hours"]) for r in roads} == {
        (INN.name, MINE.name, 5), (MINE.name, WOOD.name, guess("underground", "forest"))}


def test_nothing_changes_without_a_name_and_no_road_without_a_way():
    visited, roads = walked((INN, None), (MINE, 5))
    assert arrive(visited, roads, Place(kind="forest"), 4) == (visited, roads)
    assert walked((INN, None), (MINE, 0))[1] == []


def test_the_quickest_way_wins():
    roads = set_road([], "A", "B", 9)
    for one, other, hours in (("A", "C", 2), ("C", "D", 2), ("D", "B", 2)):
        roads = set_road(roads, one, other, hours)
    assert shortest(roads, "the A", "b") == (["a", "c", "d", "b"], 6)
    assert shortest(set_road(roads, "B", "A", 1), "A", "B") == (["a", "b"], 1)
    assert shortest(roads, "A", "nowhere") is None
    assert len(set_road(roads, "b", "a", 3)) == len(roads)


def test_a_place_taken_off_leaves_its_neighbours_connected():
    _, roads = walked((INN, None), (MINE, 5), (WOOD, 3))
    assert without(roads, MINE.name) == [{"between": [INN.name, WOOD.name], "hours": 8}]
    assert without(roads, WOOD.name) == roads[:1]


def test_places_never_move_and_never_crowd():
    visited, roads, spots = [], [], {}
    for n in range(MAX_VISITED + 6):
        kind = [*HABITATS][n % len(HABITATS)]
        visited, roads = arrive(visited, roads, Place(kind=kind, name=f"Place {n}"), 1 + n % 9)
        for one in visited:
            assert spots.setdefault(one["name"], (one["x"], one["y"])) == (one["x"], one["y"])
        here = [(v["x"], v["y"]) for v in visited]
        assert all(math.dist(a, b) >= 1 for i, a in enumerate(here) for b in here[:i])
    known = {v["name"] for v in visited}
    assert len(visited) == MAX_VISITED and all(set(r["between"]) <= known for r in roads)


def test_places_of_old_games_get_a_spot_each():
    old = [{"kind": "road", "name": "A"}, {"kind": "ruins", "name": "B"},
           {"kind": "swamp", "name": "C"}]
    spots = drawn(old, [])
    assert len({(p["x"], p["y"]) for p in spots}) == 3 and drawn(old, []) == spots
    assert drawn([], []) == []


# --- trips --------------------------------------------------------------------------

def test_longer_trips_have_more_meetings():
    assert [meetings(h) for h in (1, 2, 6, 7, 10, 11, 14, 15, 72)] == [
        1, 3, 3, 4, 4, 5, 5, 6, MOST_STAGES]
    assert stages(("settlement", "settlement"), 1) == ()
    assert stages(("settlement", "settlement"), 20) == ("road",) * 6
    assert stages(("settlement", "forest"), 1) == ("forest",)
    assert stages(("settlement", "road"), 1) == ("road",)


def test_the_way_leads_over_known_places():
    visited, roads = walked((INN, None), (WOOD, 4), (MINE, 4))
    trip = plan(visited, roads, MINE, INN)
    assert trip.hours == 8 and trip.stages == ("underground", "road", "forest", "road")
    wild = stages(("forest", "swamp", "desert", "snow", "ruins", "water", "mountains"), 6)
    assert len(wild) == 3 and "road" not in wild
    assert plan(visited, roads, Place(kind="road"), MINE).hours == 1  # it only just left
    assert plan(visited, roads, Place(kind="road"), INN).hours == 8  # from the last place
    assert plan(visited, [], MINE, KEEP).hours == guess("underground", "ruins")


def test_a_trip_takes_its_hours_and_ends_by_night():
    turn = party(1, 1, *[20] * 9)
    place, scene = resolve_travel(turn, INN, WOOD, "often", Trip(14, ("road",) * 5), 12 * 60)
    assert turn.minutes == 14 * 60 and place.light == "dark" == turn.state.encounter.light
    assert "camping on the way" in scene and "about a day" in scene
    place, scene = resolve_travel(turn, INN, WOOD, "often", Trip(2, ("road",)), 12 * 60)
    assert place.light == "sun" and "camping" not in scene and "about 2 hours" in scene


def test_an_interrupted_trip_takes_part_of_them():
    turn = party(1, 1, 20, 1, 1, 1)
    place, _ = resolve_travel(turn, INN, WOOD, "often", Trip(8, ("road", "forest", "forest")))
    assert place.kind == "forest" and turn.living_enemies() and turn.minutes == 4 * 60


def test_long_ways_are_told_in_days():
    assert [told(h) for h in (1, 5, 12, 13, 20, 34, 58, 72)] == [
        "about an hour", "about 5 hours", "about 12 hours", "about a day", "about a day",
        "about 2 days", "about 3 days", "about 4 days"]


@pytest.mark.parametrize("kind, minutes", [("short", 60), ("long", 480)])
def test_rests_take_their_time(kind, minutes):
    turn = party(1, 1)
    turn.rng = ScriptedRng(fallback=15)
    assert resolve_night(turn, RestProposal(kind=kind, proposed_by="c1"), "forest")
    assert turn.minutes == minutes


def test_an_interrupted_rest_takes_less():
    turn = party(1, 1)
    turn.rng = ScriptedRng(20, 1, fallback=2)
    assert not resolve_night(turn, RestProposal(kind="long", proposed_by="c1"), "forest")
    assert turn.minutes == 240


# --- the helm -----------------------------------------------------------------------

HELM = "Helm of Teleportation"


def test_the_helm_takes_everybody_there_at_once():
    turn = party(2, 5, *[1] * 9)
    bearer = turn.state.characters["c2"]
    carry(bearer, HELM)
    assert helm_of(bearer) is None  # it has to be worn
    helm = bearer.items[-1]
    bearer.put_on(helm.id)
    assert "without meetings" in gear.works(HELM)
    place, scene = resolve_teleport(turn, MINE, INN, bearer, 12 * 60)
    assert place.name == INN.name and turn.minutes == 0 and "blink of an eye" in scene
    assert bearer.find_item(HELM).charges_left == 2 and not turn.living_enemies()
    assert turn.actor_id == "c1"
    with pytest.raises(RuleError, match="known place"):
        turn.actor_id = "c2"
        turn.use_item(HELM, None)
    bearer.find_item(HELM).charges_used = 3
    with pytest.raises(RuleError, match="no longer"):
        resolve_teleport(turn, MINE, INN, bearer)


# --- the game -----------------------------------------------------------------------

def told_way(place, kind, took=0, unit="unsaid", at="unsaid"):
    return {**answer(place, kind), "light": "sun", "took": took, "unit": unit, "time": at}


def go(seat, fake, *stops):  # noqa: F811
    for stop in stops:
        fake.place = stop
        play(seat, 1, fake)
        until(lambda: (seat.state()["place"] or {}).get("name") == stop["place"], stop["place"])


def test_time_passes_in_the_story_but_not_in_a_fight(client, fake):  # noqa: F811
    host = host_game(client)
    assert host.state()["clock"] == {"day": 1, "time": "08:00", "part": "morning"}
    play(host, 2, fake)
    assert host.state()["clock"]["time"] == "08:20"
    assert "It is day 1 of the adventure, morning (about 08:20)" in fake.prompts[-1]


def test_the_story_sets_the_clock_and_makes_the_map(client, fake):  # noqa: F811
    host = host_game(client)
    go(host, fake, told_way("the inn", "settlement"),
       told_way("the old mine", "underground", 4, "hours", "dusk"))
    until(lambda: host.state()["clock"]["part"] == "dusk")
    state = host.state()
    assert state["roads"] == [{"between": ["the inn", "the old mine"], "hours": 4}]
    assert all({"x", "y"} <= set(p) for p in state["places"])
    assert "Last place with a name: the inn" in fake.place_questions[-1]


def test_a_trip_shows_its_hours_and_moves_the_clock(client, fake):  # noqa: F811
    host = host_game(client)
    go(host, fake, told_way("the inn", "settlement"), told_way("the old mine", "underground", 6,
                                                               "hours"))
    before = host.state()["clock"]
    proposal = suggest(host, "the inn").json()
    assert proposal["rest"]["hours"] == 6 and not proposal["rest"]["teleport"]
    done = ready(host).json()
    assert done["place"]["name"] == "the inn"
    hour = int(before["time"][:2]) + 6
    assert done["clock"]["day"] == 1 + hour // 24 and int(done["clock"]["time"][:2]) == hour % 24
    assert done["roads"] == proposal["roads"]  # it goes the way it came


def test_the_host_corrects_how_far_it_is(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    been_to(host, fake, ("the old mine", "underground"), ("the inn", "settlement"))
    url = f"/api/session/{host.session_id}/roads"
    body = {"between": ["The Inn", "old mine"], "hours": 9}
    assert guest.call("PUT", url, json=body).status_code == 403
    for wrong, status in (({"hours": 0}, 422), ({"hours": 73}, 422),
                          ({"between": ["the inn", "the moon"]}, 404),
                          ({"between": ["the inn"]}, 422)):
        assert host.call("PUT", url, json={**body, **wrong}).status_code == status
    assert host.call("PUT", url, json=body).json()["roads"] == [
        {"between": ["the inn", "the old mine"], "hours": 9}]
    assert suggest(host).json()["rest"]["hours"] == 9
    assert host.call("PUT", url, json=body).status_code == 409
    gone = host.call("DELETE", f"/api/session/{host.session_id}/rest")
    assert gone.status_code == 200
    kept = host.call("DELETE", f"/api/session/{host.session_id}/places",
                     params={"name": "the old mine"}).json()
    assert kept["roads"] == []


def test_a_human_dungeon_master_sets_the_time_and_draws_the_map(client, fake):  # noqa: F811
    host = host_game(client)
    host.call("POST", f"/api/session/{host.session_id}/dm", json={"player_id": host.player_id})
    url = f"/api/session/{host.session_id}/place"
    host.call("PATCH", url, json={"kind": "swamp", "name": "the Sunken Abbey"})
    state = host.call("PATCH", url, json={
        "kind": "ruins", "name": "Anvil Keep", "time": "night"}).json()
    assert state["clock"] == {"day": 1, "time": "22:00", "part": "night"}
    assert state["roads"] == [{"between": ["the Sunken Abbey", "Anvil Keep"], "hours": 5}]
    assert host.call("PATCH", url, json={"kind": "ruins", "time": "late"}).status_code == 422


def test_teleporting_needs_the_helm(client, fake):  # noqa: F811
    host = host_game(client)
    been_to(host, fake, ("the old mine", "underground"), ("the inn", "settlement"))
    refused = host.call("POST", f"/api/session/{host.session_id}/rest", json={
        "type": "travel", "place": "the old mine", "teleport": True})
    assert refused.status_code == 409 and "nothing that could" in refused.text
    assert host.state()["rest"] is None


def test_a_worn_helm_takes_the_party_there(client, fake):  # noqa: F811
    host = host_game(client)
    been_to(host, fake, ("the old mine", "underground"), ("the inn", "settlement"))
    assert [p["hours"] for p in host.state()["places"]] == [0, 2]
    session = f"/api/session/{host.session_id}"
    guest = join(client, host)
    host.call("POST", f"{session}/dm", json={"player_id": guest.player_id})
    given = guest.call("POST", f"{session}/dm/act", json={"tool": "grant_item", "args": {
        "character_id": host.character_id, "name": HELM, "quantity": 1, "item_type": "gear"}})
    assert given.status_code == 200, given.text
    host.call("POST", f"{session}/dm", json={"player_id": None})
    item = next(i for i in host.character()["items"] if i["name"] == HELM)
    worn = host.call("POST", "/api/character/items/wear", json={
        "item_id": item["id"], "worn": True})
    assert worn.status_code == 200, worn.text
    now = host.state()["clock"]
    proposal = host.call("POST", f"{session}/rest", json={
        "type": "travel", "place": "the old mine", "teleport": True})
    assert proposal.status_code == 201, proposal.text
    assert proposal.json()["rest"]["teleport"] and proposal.json()["rest"]["hours"] == 0
    done = host.call("POST", f"{session}/rest/start").json()
    assert done["place"]["name"] == "the old mine" and done["clock"] == now
    helm = next(i for i in host.character()["items"] if i["name"] == HELM)
    assert helm["charges"]["left"] == 2
