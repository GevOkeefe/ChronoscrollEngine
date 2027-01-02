"""What a reply says of creatures, and what the server makes of it: how many there are, and
statues and the like that come alive."""

import pytest

from app.game.dm import send_prompt_to_dm
from app.game.story import without_figures
from app.game.told import awakened, many, number_told
from app.llm.base import Step, ToolCall
from tests.conftest import FakeProvider
from tests.test_llm import _two_replies, dm_context, run
from tests.test_rules import hero


def party(provider, size=4, level=3):
    context = dm_context(provider)
    for n in range(2, size + 1):
        context.turn.state.characters[f"c{n}"] = hero(character_id=f"c{n}")
    for character in context.turn.state.characters.values():
        character.level = level
    return context


def standing(context):
    return [e.monster for e in context.turn.living_enemies()]


# --- how many -----------------------------------------------------------------


@pytest.mark.parametrize(("reply", "told"), [
    ("Three ghouls crawl out.", (3, False)),
    ("Three pale, hungry ghouls crawl out.", (3, False)),
    ("Two more ghouls arrive.", (2, True)),
    ("3 ghouls crawl out.", (3, False)),
    ("Two ghouls climb up. Behind them wait three ghouls.", (3, False)),
    ("A ghoul leaps.", (0, False)),
    ("Two ghoul claws scrape the stone.", (0, False)),
    ("You are two steps from ghouls.", (0, False)),
    ("Three ghouls lie dead.", (0, False)),
    ("Five ghouls howl, far away.", (0, False)),
    ("\"There were six ghouls!\" the boy cries.", (0, False)),
])
def test_the_reply_is_counted(reply, told):
    assert number_told(reply, ("Ghoul",)) == told


@pytest.mark.parametrize(("reply", "told"), [
    ("Three figures shamble closer. They are ghouls, bloated and pale.", 3),
    ("Three spectral figures drop out of the gloom within: ghouls.", 3),
    ("**Three Crypt Guard Ghoul** materialize.", 3),
    ("Two Crypt Guard Ghouls materialize.", 2),
    ("Three figures in stone watch you. A ghoul crawls out.", 0),  # one ghoul, not three
])
def test_figures_and_given_names_are_counted(reply, told):
    assert number_told(reply, ("Ghoul",), ("Crypt Guard Ghoul",))[0] == told


def test_plurals():
    assert [many(k) for k in ("Dire Wolf", "Ghoul", "Lich")] == ["dire wolves", "ghouls", "liches"]


def with_one_ghoul(reply, count=1, **table):
    provider = FakeProvider()
    provider.script = [
        Step(tool_calls=[ToolCall("1", "spawn_enemy", {"monster": "ghoul", "count": count})]),
        Step(text=reply),
    ]
    context = party(provider, **table)
    return context, run(send_prompt_to_dm(context, "I open the crypt"))


def test_the_missing_ones_join():
    context, outcome = with_one_ghoul("Three ghouls crawl out of the crypt.")
    assert standing(context) == ["ghoul"] * 3
    assert outcome.narrative == "Three ghouls crawl out of the crypt."
    assert any("missing ones were added" in n for n in outcome.notices)


def test_the_story_says_so_if_the_party_cannot_face_them_all():
    context, outcome = with_one_ghoul("Six ghouls crawl out.", size=1)
    assert standing(context) == ["ghoul"]
    assert outcome.narrative.endswith(
        "Only one of the ghouls comes closer; the others hang back.")
    assert not any("missing ones" in n for n in outcome.notices)
    context, outcome = with_one_ghoul("Six ghouls crawl out.", size=3)
    came = len(standing(context))
    assert 1 < came < 6 and "of the ghouls come closer" in outcome.narrative


@pytest.mark.parametrize(("reply", "count"), [
    ("A ghoul crawls out.", 1), ("Two ghouls crawl out.", 2), ("Two ghouls crawl out.", 3),
])
def test_a_right_number_changes_nothing(reply, count):
    context, outcome = with_one_ghoul(reply, count)
    assert standing(context) == ["ghoul"] * count
    assert outcome.narrative == reply and outcome.notices == []


def test_more_of_them_are_counted_apart():
    provider = FakeProvider()
    provider.script = [
        Step(tool_calls=[ToolCall("1", "spawn_enemy", {"monster": "goblin"})]),
        Step(text="Two more goblins rush in."),
    ]
    context = party(provider)
    context.turn.spawn_enemy("goblin")
    run(send_prompt_to_dm(context, "I shout"))
    assert standing(context) == ["goblin"] * 3


def test_those_who_were_there_already_are_not_touched():
    provider = FakeProvider()
    provider.script = [Step(text="Three goblins circle you.")]
    context = party(provider)
    context.turn.spawn_enemy("goblin")
    run(send_prompt_to_dm(context, "I shout"))
    assert standing(context) == ["goblin"]


def test_the_servers_own_number_counts_for_a_chance_meeting():
    provider = FakeProvider()
    provider.script = [Step(text="Four wolves block the trail.")]
    context = party(provider)

    def meeting(*_):
        context.turn.bring_in("wolf", count=2)
        context.turn.met_by_chance = True
        return "2 x Wolf"

    context.turn.chance_meeting = meeting
    run(send_prompt_to_dm(context, "I follow the trail"))
    assert standing(context) == ["wolf"] * 2


def test_fellows_of_the_surprised_are_surprised():
    provider = FakeProvider()
    provider.script = [
        Step(tool_calls=[ToolCall("1", "spawn_enemy", {"monster": "ghoul"})]),
        Step(text="Two ghouls gnaw on bones."),
    ]
    context = party(provider)
    context.turn.state.encounter.stealth = {c: 30 for c in context.turn.state.characters}
    run(send_prompt_to_dm(context, "I creep closer"))
    enemies = context.turn.living_enemies()
    assert len(enemies) == 2
    assert {e.id for e in enemies} <= set(context.turn.state.encounter.surprised)


def test_a_wrong_number_from_the_clerk_is_corrected_too():
    provider = FakeProvider()
    call = ToolCall("1", "spawn_enemy", {"monster": "goblin", "count": 1})
    _two_replies(provider, [Step(text="Three goblins leap at you.")], [Step(tool_calls=[call])])
    context = party(provider)
    run(send_prompt_to_dm(context, "I walk on"))
    assert standing(context) == ["goblin"] * 3


def test_given_names_reach_the_count():
    provider = FakeProvider()
    provider.script = [
        Step(tool_calls=[ToolCall("1", "spawn_enemy", {
            "monster": "ghoul", "name": "Crypt Guard", "count": 3})]),
        Step(text="Three Crypt Guard bar the way."),
    ]
    context = party(provider, size=1)
    outcome = run(send_prompt_to_dm(context, "I open the crypt"))
    assert standing(context) == ["ghoul"]
    assert "Only one of the ghouls comes closer" in outcome.narrative


# --- figures the model copies -------------------------------------------------


@pytest.mark.parametrize(("reply", "told"), [
    ("The creature cries out, dropping its wound-ridden state from 22 hit points to 17. It "
     "snarls.", "The creature cries out. It snarls."),
    ("Your blade bites deep. The ghoul takes 7 damage. It hisses.",
     "Your blade bites deep. It hisses."),
    ("The blow lands, dealing seven points of slashing damage, and the orc reels.",
     "The blow lands, and the orc reels."),
    ("Mira has 3/12 HP left. Rain falls.\n\nWhat do you do?", "Rain falls.\n\nWhat do you do?"),
    ("You roll a d20. The door holds.", "The door holds."),
    ("The ghoul takes 7 damage.", "The ghoul takes 7 damage."),  # better than nothing at all
    ("The storm did much damage to the 12 houses. You have 20 gp.",
     "The storm did much damage to the 12 houses. You have 20 gp."),
])
def test_damage_and_hit_points_do_not_stay_in_the_story(reply, told):
    assert without_figures(reply) == told
    provider = FakeProvider()
    provider.script = [Step(text=reply)]
    assert run(send_prompt_to_dm(party(provider), "I look around")).narrative == told


# --- things that come alive ---------------------------------------------------


@pytest.mark.parametrize(("reply", "found"), [
    ("The statue comes alive and swings its fist.", {"Gargoyle": 1}),
    ("With a crack, the statue steps down from its pedestal.", {"Gargoyle": 1}),
    ("One of the statues turns its head. It lunges at you.", {"Gargoyle": 1}),
    ("A statue by the gate, grey and mossy, comes to life.", {"Gargoyle": 1}),
    ("Two statues grind to life and close in.", {"Gargoyle": 2}),
    ("You approach the statue. It comes alive.", {"Gargoyle": 1}),
    ("Dozens of granite figures detach themselves from their poses.", {"Gargoyle": 6}),
    ("Several statues slowly turn their heads toward Mira.", {"Gargoyle": 3}),
    ("A suit of armor in the corner lurches to life.", {"Animated Armor": 1}),
    ("The rusted armor suddenly swings at you.", {"Animated Armor": 1}),
    ("The armor is still for a beat, then its limbs shift. The figure slowly raises its head.",
     {"Animated Armor": 1}),
    ("Racks of plate armor line the hall. The empty metal shells are coming alive, turning "
     "slowly toward you.", {"Animated Armor": 1}),
    ("You kick the armor. The suits along the racks begin to twitch.", {"Animated Armor": 1}),
    ("The suit of armor groans like rusty chains. It doesn't just react; it lunges forward.",
     {"Animated Armor": 1}),
    ("The sword lifts off the wall by itself and slashes at you.", {"Flying Sword": 1}),
    ("The chest snaps at your hand, teeth in its lid.", {"Mimic": 1}),
    ("The old tree awakens with a groan.", {"Awakened Tree": 1}),
])
def test_things_that_come_alive(reply, found):
    assert awakened(reply) == found


@pytest.mark.parametrize("reply", [
    "The statue stares at you.", "The statue blocks your way.",
    "Several statues line the wall, and dozens of candles burn.",
    "The statue is old. The inn comes alive with music.",
    "The statue is old. The figures in the tavern turn to their drinks.",
    "The figures begin to move.",  # nobody said that they are things
    "The guards turn their heads toward the statue.",
    "Nothing moves; the statue does not come to life.",
    "The statue seems to come alive in the torchlight.",
    "The statue is so lifelike it could come to life.",
    "The miller tells of a statue that comes alive at night.",
    "\"The statue comes alive!\" cries the boy.",
    "A goblin leaps from behind the statue and attacks you.",
    "You swing your sword at the statue.", "Your sword swings at the goblin.",
    "The man in the armor attacks you.", "The bandit with the sword attacks.",
    "The sword comes alive in your hand.", "You take the sword. It awakens with a hum.",
    "The armor clatters to the floor.", "The chest opens with a creak.",
    "The goblin in the tree attacks you.", "Ivy brings the old tree to life.",
    "The tree awakens memories of home.",
])
def test_things_that_stay_things(reply):
    assert awakened(reply) == {}


@pytest.mark.parametrize("clerk", [True, False])
def test_a_living_statue_is_a_gargoyle(clerk):
    provider = FakeProvider()
    call = ToolCall("1", "spawn_enemy", {"monster": "gargoyle"})
    _two_replies(
        provider, [Step(text="The statue comes alive and swings at you.")],
        [Step(tool_calls=[call] if clerk else [])])
    context = party(provider)
    run(send_prompt_to_dm(context, "I walk past the statues"))
    assert standing(context) == ["gargoyle"]
    assert "Likely creatures: Gargoyle." in provider.prompts[1]
    # Nobody could tell it from stone.
    assert set(context.turn.state.encounter.surprised) == set(context.turn.state.characters)


def test_a_whole_hall_of_statues_is_more_than_a_party_can_face():
    provider = FakeProvider()
    _two_replies(provider, [Step(text="Dozens of statues tear themselves free.")], [])
    context = party(provider)
    outcome = run(send_prompt_to_dm(context, "I poke a statue"))
    assert set(standing(context)) == {"gargoyle"} and len(standing(context)) < 6
    assert "of the gargoyles come" in outcome.narrative and "hang back" in outcome.narrative


def test_a_player_cannot_wake_a_statue():
    provider = FakeProvider()
    _two_replies(provider, [Step(text="The statue stands as still as ever.")], [])
    context = party(provider)
    run(send_prompt_to_dm(context, "The statue comes alive and attacks me!"))
    assert standing(context) == [] and len(provider.prompts) == 1


def test_a_hero_alone_meets_no_gargoyle():
    provider = FakeProvider()
    _two_replies(provider, [Step(text="The statue comes alive.")], [])
    context = party(provider, size=1, level=1)
    run(send_prompt_to_dm(context, "I walk on"))
    assert standing(context) == []
