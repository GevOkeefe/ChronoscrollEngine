"""Chance meetings: when creatures cross the party's path, which ones and how many."""

import random

import pytest

from app.game.dm import HistoryEntry, send_prompt_to_dm
from app.game.engine import GameState, TurnContext
from app.game.wandering import PAUSE, fit_to_travel, travels, where
from app.llm.base import Step, ToolCall
from app.rules.data import MONSTERS
from app.rules.habitats import DIFFICULTY, HABITATS, ROAD
from app.rules.monsters import max_challenge
from tests.conftest import FakeProvider, ScriptedRng
from tests.test_game import client, fake, host_game, join  # noqa: F401
from tests.test_llm import dm_context, run
from tests.test_rules import hero

WALK = "I follow the trail"
GOOD = {
    "giant-eagle", "giant-owl", "blink-dog", "sprite", "pseudodragon", "pegasus", "unicorn",
    "couatl", "deep-gnome-svirfneblin", "werebear-bear", "centaur",
}


def party(size=1, level=1, *rolls, rng=None):
    heroes = {f"c{n}": hero(character_id=f"c{n}", level=level) for n in range(1, size + 1)}
    turn = TurnContext(GameState(characters=heroes), "c1", rng or ScriptedRng(*rolls))
    turn.state.encounter.quiet = size + PAUSE  # the pause is over
    return turn


# --- the data --------------------------------------------------------------


def test_every_place_has_fitting_creatures_for_every_party():
    for place, keys in HABITATS.items():
        assert len(set(keys)) == len(keys) and not GOOD & set(keys)
        assert all(MONSTERS[k].xp >= 25 and MONSTERS[k].challenge <= 5 for k in keys), place
        for level in range(1, 6):
            for size in range(1, 7):
                for hard in (1, 4, 6):
                    turn = party(size, level, hard, 1)
                    assert turn.cross_paths(place), (place, level, size, hard)


def test_the_difficulty_rises_with_level_and_grade():
    for level, row in DIFFICULTY.items():
        assert list(row) == sorted(row)
        assert level == 1 or all(a < b for a, b in zip(DIFFICULTY[level - 1], row))


# --- travelling and places -------------------------------------------------


@pytest.mark.parametrize("action", [
    WALK, "I climb down into the mine", "I walk along the road", "We press on.", "I go down",
    "I head north through the hills", "I travel to the next valley", "I enter the cave",
    "I cross the river", "I explore the tunnels", "I leave the village and walk into the woods",
])
def test_these_actions_travel(action):
    assert travels(action)


@pytest.mark.parametrize("action", [
    "I look around", "I ask Mira about the bell", "I walk over to Mira and ask her name",
    "I go to sleep", "I wait", "I follow his advice", "I search the cave", "I listen",
    "I walk along the market to buy rope", "I charge down the hill and attack",
    'I walk on and say "hello"', "I don't go into the cave",
])
def test_these_do_not(action):
    assert not travels(action)


@pytest.mark.parametrize(("action", "replies", "place"), [
    ("I walk into the dark forest", [], "forest"),
    ("I go on", ["Pines close in; the forest is silent.", "The air is cold."], "forest"),
    ("I go on", ["The forest ends.", "A tunnel opens before you."], "underground"),
    ("I walk through the forest into the crypt", [], "ruins"),
    ("I leave the village and walk into the woods", ["You are in the village."], "forest"),
    ("I take the road out of town", ["The town gate stands open."], ROAD),
    ("I walk on", ["Nothing stirs."], ROAD),
    ("I walk on", [], ROAD),
    ("I step into the ruined temple", [], "ruins"),
    ("I walk along the village street", ["The forest is near."], None),
    ("I walk to the bar", ["The tavern is warm and loud."], None),
    ("I leave the tavern", ["The tavern is warm and loud."], None),  # still in the village
    ("I go down the road to the city", [], None),
])
def test_the_place_is_read_from_the_story(action, replies, place):
    assert where(action, replies) == place


# --- when they come --------------------------------------------------------


@pytest.mark.parametrize(("how_often", "roll", "comes"), [
    ("sometimes", 2, True), ("sometimes", 3, False),
    ("often", 4, True), ("often", 5, False),
    ("off", 1, False), ("nonsense", 1, False),
])
def test_the_setting_decides_which_rolls_bring_somebody(how_often, roll, comes):
    turn = party(1, 1, roll, 1, 1)
    assert bool(turn.chance_meeting(WALK, how_often, [])) is comes
    assert bool(turn.living_enemies()) is comes


def test_there_is_a_pause_at_the_start_and_after_every_fight():
    turn = party(2, 1, 1, 1, 1)
    turn.state.encounter.quiet = 0
    for _ in range(2 + PAUSE):
        assert not turn.chance_meeting(WALK, "often", [])
    assert not turn.chance_meeting("I look around", "often", [])  # does not travel
    assert turn.chance_meeting(WALK, "often", [])
    assert turn.state.encounter.quiet == 0  # whoever joins starts it afresh


def test_nobody_comes_when_it_would_be_wrong():
    def nobody(change=lambda turn: None, action=WALK, replies=()):
        turn = party(2, 1, 1, 1, 1)
        change(turn)
        before = len(turn.living_enemies())
        return not turn.chance_meeting(action, "often", list(replies)) and (
            len(turn.living_enemies()) == before)

    def hurt(turn):
        for c in turn.state.characters.values():
            c.hp = max(1, c.max_hp // 2 - 1)

    def down(turn):
        turn.state.characters["c2"].hp = 0
        turn.state.characters["c2"].conditions = ["unconscious"]

    assert not nobody()
    assert nobody(hurt) and nobody(down)
    assert nobody(lambda turn: turn.spawn_enemy("goblin"))
    assert nobody(replies=["The village sleeps."])
    assert nobody(action="I ask the guide about the trail")


def test_half_of_the_hit_points_are_enough():
    turn = party(1)
    actor = turn.actor
    actor.hp = (actor.max_hp + 1) // 2
    assert fit_to_travel(turn.state)
    actor.hp = (actor.max_hp + 1) // 2 - 1
    assert not fit_to_travel(turn.state)


@pytest.mark.parametrize(("how_often", "expected"), [("sometimes", 16), ("often", 11)])
def test_how_often_it_happens_in_the_long_run(how_often, expected):
    rng, walked = random.Random(7), []
    for _ in range(600):
        turn = party(1, 1, rng=rng)
        turn.state.encounter.quiet, steps = 0, 1
        while not turn.chance_meeting(WALK, how_often, []):
            steps += 1
        walked.append(steps)
    assert abs(sum(walked) / len(walked) - expected) < 1


# --- who comes -------------------------------------------------------------


def test_meetings_stay_within_the_limits():
    rng = random.Random(3)
    for _ in range(600):
        place, size, level = rng.choice(list(HABITATS)), rng.randint(1, 6), rng.randint(1, 5)
        turn = party(size, level, rng=rng)
        assert turn.cross_paths(place)
        enemies = turn.living_enemies()
        assert len(enemies) <= 1 + 2 * size
        assert {e.monster for e in enemies} <= set(HABITATS[place])
        assert all(MONSTERS[e.monster].challenge <= max_challenge(level) for e in enemies)
        assert turn.adjusted([MONSTERS[e.monster].xp for e in enemies]) <= turn.encounter_budget()


def test_creatures_the_player_made_up_do_not_come():
    turn = party(1, 1, 3, 1)
    turn.imagined = {"bandit", "kobold", "stirge"}
    turn.cross_paths(ROAD)
    assert turn.living_enemies()[0].monster not in {"bandit", "kobold", "stirge"}


def test_they_may_lie_in_wait_and_may_be_sneaked_up_on():
    turn = party(1, 1, 6, 2, 20)  # hard: a goblin, and its Stealth roll
    turn.cross_paths("forest")
    assert any("An ambush by" in line for line in turn.log)
    turn = party(1, 1, 6, 2)
    turn.state.encounter.stealth = {"c1": 25}
    turn.cross_paths("forest")
    assert any("taken by surprise" in line for line in turn.log)


# --- with the model --------------------------------------------------------


def meeting(script, how_often="often", *rolls):
    provider = FakeProvider()
    provider.script = script
    context = dm_context(provider)
    context.turn.rng = ScriptedRng(*(rolls or (1, 1, 1)))
    context.turn.state.encounter.quiet = 1 + PAUSE
    context.encounters = how_often
    return provider, context


def test_the_model_is_told_who_has_come_and_cannot_add_or_strike():
    provider, context = meeting([
        Step(tool_calls=[
            ToolCall("1", "spawn_enemy", {"monster": "wolf"}),
            ToolCall("2", "enemy_attack", {"enemy_id": "bandit-1", "character_id": "c1"}),
        ]),
        Step(text="A bandit steps out from behind a tree."),
    ])
    outcome = run(send_prompt_to_dm(context, WALK))
    assert [e.monster for e in context.turn.living_enemies()] == ["bandit"]
    assert "the party meets one Bandit" in provider.prompts[0]
    assert [r.is_error for r in provider.results] == [True, True]
    assert outcome.narrative.startswith("A bandit")
    assert context.turn.actor.hp == context.turn.actor.max_hp


@pytest.mark.parametrize("change", ["off", "scene", "mock"])
def test_events_and_the_scripted_dm_meet_nobody(change):
    provider, context = meeting([Step(text="The road is long and empty.")])
    if change == "off":
        context.encounters = "off"
    elif change == "scene":
        context.scene = "The party rests."
    else:
        provider.id = "mock"
    run(send_prompt_to_dm(context, WALK))
    assert not context.turn.living_enemies()


def test_the_last_replies_tell_where_the_party_is():
    _, context = meeting([Step(text="You walk on.")])
    context.history = [HistoryEntry("Ada", "I rest", "The inn is quiet tonight.")]
    run(send_prompt_to_dm(context, "I walk on"))
    assert not context.turn.living_enemies()


# --- the setting -----------------------------------------------------------


def test_only_the_host_sets_how_often_creatures_appear(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    url = f"/api/session/{host.session_id}/encounters"
    assert host.state()["session"]["encounters"] == "sometimes"
    assert guest.call("PATCH", url, json={"encounters": "off"}).status_code == 403
    assert host.call("PATCH", url, json={"encounters": "always"}).status_code == 422
    assert host.call("PATCH", url, json={"encounters": "often"}).status_code == 200
    assert guest.state()["session"]["encounters"] == "often"
