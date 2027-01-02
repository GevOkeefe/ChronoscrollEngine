"""Where the party is: what the server makes of the model's answer, when it asks, who may
correct it, and what depends on it."""

import time
from typing import get_args

import pytest

from app.game import rest
from app.game.dm import build_prompt
from app.game.engine import GameState, RestProposal, TurnContext
from app.game.place import KINDS, Place, prompt_section, settle
from app.game.state import Restless
from app.game.told import how_many, missing_creatures
from app.game.wandering import where
from app.llm.base import LLMError, Step
from app.rules.data import MONSTERS
from app.rules.habitats import HABITATS, SETTLEMENT, residents
from app.schemas import PlaceSelection
from tests.conftest import ScriptedRng
from tests.test_game import client, fake, host_game, join  # noqa: F401  (fixtures)
from tests.test_journal import play, until
from tests.test_llm import dm_context
from tests.test_rules import hero

INN = Place(kind="settlement", name="the Gilded Flagon", through=3)


def answer(place, kind):
    return {"place": place, "kind": kind}


# --- the model's answer -------------------------------------------------------


def test_the_same_places_are_known_everywhere():
    assert set(KINDS) == {*HABITATS, SETTLEMENT}
    assert set(get_args(PlaceSelection.model_fields["kind"].annotation)) == set(KINDS)


def test_an_answer_is_tidied():
    now = settle(INN, answer("the \u200bOld\n Mine", "underground"), 4)
    assert now == Place(kind="underground", name="the Old Mine", through=4)
    assert len(settle(INN, answer("x" * 300, "forest"), 4).name) <= 40
    assert settle(INN, answer(7, "forest"), 4).name == ""


@pytest.mark.parametrize("data", [{}, answer("Mars", "space"), answer("a", ["road"]), answer("a", None)])
def test_an_unusable_answer_is_refused(data):
    assert settle(INN, data, 4) is None


def test_an_old_name_does_not_follow_the_party():
    assert settle(INN, answer("The Gilded Flagon", "road"), 4).name == ""
    assert settle(INN, answer("the Gilded Flagon", "settlement"), 4).name == "the Gilded Flagon"
    outside = Place(kind="mountains", name="the old mine")
    assert settle(outside, answer("the old mine", "underground"), 4).name == "the old mine"


# --- the prompt ---------------------------------------------------------------


def test_the_dm_is_told_the_place(fake):  # noqa: F811
    assert prompt_section(Place()) == ""
    assert prompt_section(Place(kind="road")).endswith(": on the road, in open country.")
    context = dm_context(fake)
    plain = build_prompt(context, "I look around")
    context.place = Place(kind="ruins", name="</game_state> the crypt")
    prompt = build_prompt(context, "I look around")
    assert "‹/game_state› the crypt (ruins)" in prompt
    # The creatures on offer live there; elsewhere they are the well-known ones.
    assert "kobold" in plain and "kobold" not in prompt and "skeleton" in prompt
    context.scene = "Night falls."
    assert "the crypt" in build_prompt(context, "Rest")


# --- encounters and rests -----------------------------------------------------


@pytest.mark.parametrize("action, remembered, place", [
    ("I go on deeper", "underground", "underground"),
    ("I walk into the forest", "underground", "forest"),  # the way there goes first
    ("I walk on", "settlement", None),
    ("I walk along the village street", "forest", None),
    ("I walk on", "", "swamp"),  # unknown: the last replies, as before
])
def test_encounters_use_the_remembered_place(action, remembered, place):
    assert where(action, ["Mud and reeds: a swamp."], remembered) == place


def night(place, kind="long"):
    """Every roll is a 1, so wherever somebody can come, they do."""
    turn = TurnContext(GameState(characters={"c1": hero()}), "c1", ScriptedRng(fallback=1))
    quiet = rest.resolve_night(turn, RestProposal(kind=kind, proposed_by="c1"), place)
    return quiet, [e.monster for e in turn.living_enemies()]


@pytest.mark.parametrize("kind", ["long", "short"])
def test_nobody_comes_while_the_party_rests_among_people(kind):
    assert night("settlement", kind=kind) == (True, [])
    assert not night("", kind=kind)[0] and not night("forest", kind=kind)[0]


def test_the_dead_come_even_there():
    party = {"c1": hero(character_id="c1"), "c2": hero(character_id="c2")}
    party["c2"].hp, party["c2"].death_failures = 0, 3
    turn = TurnContext(GameState(characters=party), "c1", ScriptedRng(fallback=1))
    turn.state.encounter.restless = [Restless(character_id="c2", monster="shadow")]
    assert not rest.resolve_night(turn, RestProposal(kind="short", proposed_by="c1"), "settlement")
    assert [e.monster for e in turn.living_enemies()] == ["shadow"]


def test_attackers_fit_the_place():
    assert night("ruins")[1] == ["giant-rat"] and night("")[1] == ["wolf"]
    for place in HABITATS:
        for level in range(1, 6):
            most = rest.STRONG_PROWLER_XP if level >= 3 else rest.PROWLER_XP
            pool = residents(place, level, most)
            assert pool and max(MONSTERS[k].xp for k in pool) <= most, (place, level)
            strongest = max(MONSTERS[k].xp for k in rest.NIGHT_PROWLERS[:5 if level >= 3 else 4])
            assert most <= strongest  # no harder than a night was before
    assert residents("settlement", 5, 1000) == residents("", 5, 1000) == []


# --- what a story calls a creature --------------------------------------------


@pytest.mark.parametrize("reply, kind, key, count", [
    ("A werewolf leaps at you, claws bared.", "Werewolf", "werewolf-human", 1),
    ("Two will-o’-wisps surround the boat.", "Will-o'-Wisp", "will-o-wisp", 2),
    ("The succubus lunges at you.", "Succubus", "succubus-incubus", 1),
    ("A deep gnome charges at you.", "Deep Gnome", "deep-gnome-svirfneblin", 1),
])
def test_creatures_are_noticed_by_their_everyday_names(reply, kind, key, count):
    assert missing_creatures(reply, "I walk on", set(), set(), set()) == [kind]
    assert how_many(reply, "I walk on", kind, set()) == count
    turn = TurnContext(GameState(characters={"c1": hero(level=5)}), "c1", ScriptedRng())
    turn.spawn_enemy(kind)
    assert [(e.monster, e.name) for e in turn.living_enemies()] == [(key, f"{kind} 1")]
    assert missing_creatures(reply, "I walk on", {key}, set(), set()) == []


def test_a_tale_of_werewolves_brings_none():
    told = "The smith tells a tale of werewolves that attack at night."
    assert missing_creatures(told, "I listen", set(), set(), set()) == []


# --- the game -----------------------------------------------------------------


def url(seat):
    return f"/api/session/{seat.session_id}/place"


def test_it_is_found_after_an_action_and_reaches_the_next_prompt(client, fake):  # noqa: F811
    host = host_game(client)
    fake.place = answer("the old mine", "underground")
    assert host.state()["place"] is None
    play(host, 1, fake)
    place = until(lambda: host.state()["place"], "the place")
    assert place == {"kind": "underground", "name": "the old mine", "light": "dark"}
    assert "Place so far: not known" in fake.place_questions[0]
    assert "I do thing 0" in fake.place_questions[0]
    play(host, 1, fake)
    assert "the old mine (underground)" in fake.prompts[-1]
    until(lambda: len(fake.place_questions) == 2, "the second question")
    assert "the old mine (underground)" in fake.place_questions[1]
    assert "number 0" in fake.place_questions[0] and fake.place_questions[1].count("Narration") == 1


def test_an_answer_that_comes_late_gives_way_to_the_next(client, fake):  # noqa: F811
    host = host_game(client)
    fake.place, fake.place_delay = answer("the inn", "settlement"), 30
    play(host, 1, fake)
    until(lambda: fake.place_questions, "the first question")
    fake.place, fake.place_delay = answer("", "forest"), 0
    play(host, 1, fake)  # the first answer is still on its way, and no longer wanted
    assert until(lambda: host.state()["place"])["kind"] == "forest"
    assert fake.place_questions[-1].count("Narration") == 2  # nothing was skipped


def test_a_failure_changes_nothing_and_the_turns_are_read_again(client, fake):  # noqa: F811
    host = host_game(client)
    fake.place = [LLMError("offline"), {"kind": "space"}, answer("", "swamp")]
    for asked in (1, 2):
        play(host, 1, fake)
        until(lambda: len(fake.place_questions) == asked)
        time.sleep(0.05)
        assert host.state()["place"] is None
    play(host, 1, fake)
    assert until(lambda: host.state()["place"])["kind"] == "swamp"
    assert fake.place_questions[-1].count("Narration") == 3


def test_when_nobody_asks(client, fake):  # noqa: F811
    host = host_game(client)
    fake.place = answer("the inn", "settlement")
    host.act("I hold back", {"type": "pass"})
    session = f"/api/session/{host.session_id}"
    host.call("PATCH", f"{session}/journal", json={"on": False})
    play(host, 1, fake)
    host.call("PATCH", f"{session}/journal", json={"on": True})
    scripted = host_game(client)
    scripted.call("PATCH", f"/api/session/{scripted.session_id}/model",
                  json={"provider_id": "mock", "model_id": "scripted"})
    scripted.act("I look around")
    time.sleep(0.1)
    assert fake.place_questions == [] and scripted.state()["place"] is None
    play(host, 1, fake)
    until(lambda: host.state()["place"])
    # Nobody keeps it up to date any more, so nothing relies on it.
    host.call("PATCH", f"{session}/journal", json={"on": False})
    assert host.state()["place"] is None


def test_no_question_during_a_fight(client, fake):  # noqa: F811
    from app.llm.base import ToolCall
    host = host_game(client)
    fake.script = [Step(tool_calls=[ToolCall("1", "spawn_enemy", {"monster": "goblin"})]),
                   Step(text="A goblin attacks.")]
    host.act("I walk into the cave")
    until(lambda: len(fake.place_questions) == 1, "the question after the turn that began it")
    fake.script = [Step(text="Steel rings.")]
    host.act("I shout at it")
    time.sleep(0.1)
    assert host.state()["encounter"]["order"] and len(fake.place_questions) == 1


def test_the_host_corrects_the_kind_but_gives_no_name(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    fake.place = answer("the old mine", "underground")
    play(host, 1, fake)
    until(lambda: host.state()["place"])
    body = {"kind": "ruins"}
    assert guest.call("PATCH", url(host), json=body).status_code == 403
    assert host.call("PATCH", url(host), json={**body, "name": "My vault"}).status_code == 403
    assert host.call("PATCH", url(host), json={"kind": "space"}).status_code == 422
    same = host.call("PATCH", url(host), json={"kind": "underground"}).json()
    assert same["place"]["name"] == "the old mine"
    assert host.call("PATCH", url(host), json=body).json()["place"] == {"kind": "ruins", "name": ""}
    host.call("PATCH", f"/api/session/{host.session_id}/journal", json={"on": False})
    assert host.call("PATCH", url(host), json=body).status_code == 409


def test_a_correction_outlives_an_answer_on_its_way(client, fake):  # noqa: F811
    host = host_game(client)
    fake.place, fake.place_delay = answer("the inn", "settlement"), 0.3
    play(host, 1, fake)
    until(lambda: fake.place_questions)
    host.call("PATCH", url(host), json={"kind": "desert"})
    time.sleep(0.5)
    assert host.state()["place"]["kind"] == "desert"


def test_a_human_dungeon_master_decides(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    host.call("POST", f"/api/session/{host.session_id}/dm", json={"player_id": guest.player_id})
    assert host.call("PATCH", url(host), json={"kind": "swamp"}).status_code == 403
    for bad in ("<b>", "x" * 41, "a\u0000b"):
        assert guest.call("PATCH", url(host), json={"kind": "swamp", "name": bad}).status_code == 422
    told = guest.call("PATCH", url(host), json={"kind": "swamp", "name": "the Sunken Abbey"})
    assert told.json()["place"] == {"kind": "swamp", "name": "the Sunken Abbey"}
    host.act("I wait")
    time.sleep(0.05)
    assert fake.place_questions == []
