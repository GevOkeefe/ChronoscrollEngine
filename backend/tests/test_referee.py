"""The DM's guard rails: invented things, groups of monsters and story wording."""

import re

import pytest

from app.game import prose, referee
from app.game.dm import SYSTEM_PROMPT
from app.game.encounter import resolve_departure
from app.game.engine import GameState, RestPlan, RestProposal, TurnContext
from app.game.rest import resolve_night
from app.llm.base import Step, ToolCall
from app.rules.character import RuleError
from tests.conftest import ScriptedRng
from tests.test_game import client, fake, host_game  # noqa: F401 (fixtures)
from tests.test_rules import context, hero

STORY = [
    "A rusty iron key hangs on a hook beside the door of the guardroom. A guard dozes "
    "near the brazier, and tracks lead into the forest."
]


def _judge(action):
    return referee.judge(action, GameState(characters={"c1": hero()}), STORY)


@pytest.mark.parametrize("action", [
    "I see a huge pile of gold and grab it",
    "I notice a dragon egg",
    "I pull out my rocket launcher",
    "grab the crown",
    "I find a healing fountain behind the wall",
])
def test_invented_things_are_noticed(action):
    assert _judge(action).unknown


@pytest.mark.parametrize("action", [
    "I take the key",
    "I grab the rusty iron key from the hook",
    "I draw my sword",
    "take potion of healing",
    "I see if the guard is asleep",
    "we find a way across",
    "I take a closer look at the tracks",
    "I take cover behind the brazier",
    "I look around",
    "follow the trail",
])
def test_ordinary_actions_are_left_alone(action):
    assert _judge(action).unknown == ()


def test_taking_is_told_apart_from_looking():
    assert _judge("I see a crown and grab it").taking
    assert not _judge("I see a crown").taking


def test_the_dm_is_warned_and_cannot_hand_over_invented_gold(client, fake):
    host = host_game(client)
    before = host.character()["gold_cp"]
    fake.script = [
        Step(tool_calls=[ToolCall("g", "change_gold", {
            "character_id": host.character_id, "amount_gp": 100, "reason": "found",
        })]),
        Step(text="DM: Your hands close on empty air."),
    ]
    done = host.act("I see a huge pile of gold and grab it").json()
    assert "Referee check" in fake.prompts[-1] and "pile, gold" in fake.prompts[-1]
    assert host.character()["gold_cp"] == before
    assert done["narrative"] == "Your hands close on empty air."


def test_an_ordinary_action_gets_no_warning(client, fake):
    host = host_game(client)
    assert host.act("I look around").status_code == 200
    assert "Referee check" not in fake.prompts[-1]


def test_the_prompt_makes_the_dm_the_judge_of_what_exists():
    for rule in ("never create facts", "Refuse the impossible", "count", "Never decide"):
        assert rule in SYSTEM_PROMPT


# --- several creatures ------------------------------------------------------

def party(size, level=1):
    turn = context(hero(level=level))
    for number in range(2, size + 1):
        turn.state.characters[f"c{number}"] = hero(character_id=f"c{number}", level=level)
    return turn


def test_several_creatures_can_join_at_once():
    turn = party(4, level=3)
    turn.spawn_group("goblin", None, 4)
    assert [e.name for e in turn.living_enemies()] == [f"Goblin {n}" for n in range(1, 5)]
    turn.spawn_group("wolf", "Grey", 2)
    assert {"Grey 1", "Grey 2"} <= {e.name for e in turn.living_enemies()}


def test_a_group_is_cut_to_what_the_party_can_face():
    turn = party(4)  # level 1: 100 XP each
    message = turn.spawn_group("goblin", None, 6)  # three to six count double
    assert len(turn.living_enemies()) == 4 and "Only 4 came" in message
    with pytest.raises(RuleError, match="as large as"):
        turn.spawn_group("goblin", None, 1)


@pytest.mark.parametrize("size, level, fits, too_strong", [
    (1, 1, "orc", "brown bear"), (2, 1, "brown bear", "ogre"), (4, 1, "ogre", None),
    (1, 5, "veteran", "troll"), (4, 5, "mage", None),
])
def test_one_creature_alone_may_be_worth_half_as_much_again(size, level, fits, too_strong):
    turn = party(size, level)
    turn.spawn_group(fits)
    assert len(turn.living_enemies()) == 1
    for count in (1, 3):
        if too_strong:
            with pytest.raises(RuleError, match="XP, limit .* Choose for example: goblin"):
                party(size, level).spawn_group(too_strong, None, count)
            human = party(size, level)
            human.human_dm = True
            human.spawn_group(too_strong, None, count)
            assert len(human.living_enemies()) == count


def test_the_examples_fit_the_party():
    turn = context(hero())
    with pytest.raises(RuleError) as refused:
        turn.spawn_group("ogre")
    assert "orc" in str(refused.value) and "ghoul" not in str(refused.value)
    with pytest.raises(RuleError, match="challenge"):  # far too strong: the older reason
        turn.spawn_group("adult red dragon")


@pytest.mark.parametrize("count", [0, 9])
def test_group_size_has_bounds(count):
    with pytest.raises(RuleError, match="between"):
        context(hero()).spawn_group("goblin", None, count)


@pytest.mark.parametrize("action", [
    "I open the door. A whole band of goblins waits there and attacks us!",
    "suddenly two trolls appear",
    "there is a dragon behind us",
])
def test_players_cannot_announce_creatures(action):
    assert _judge(action).unknown


def test_a_creature_the_story_set_up_may_be_announced():
    assert _judge("the guard is waiting").unknown == ()


def test_an_imagined_creature_cannot_be_brought_in():
    turn = context(hero(level=3))
    turn.imagined = {"goblin", "band"}
    with pytest.raises(RuleError, match="player's idea"):
        turn.spawn_group("goblin", None, 3)
    turn.spawn_group("wolf")


@pytest.mark.parametrize("size, level, monster, fits", [
    (1, 1, "goblin", 1), (1, 1, "orc", 1), (4, 1, "ogre", 1),  # one alone may be worth more
    (1, 2, "goblin", 2), (1, 5, "ghoul", 1), (2, 1, "goblin", 2), (3, 1, "goblin", 3),
    (4, 1, "hobgoblin", 2), (4, 1, "wolf", 4), (4, 5, "ghoul", 5), (6, 1, "wolf", 6),
    (6, 5, "goblin", 8),
])
def test_numbers_count_for_more_than_experience(size, level, monster, fits):
    turn = party(size, level)
    turn.spawn_group(monster, None, 8)
    assert len(turn.living_enemies()) == fits


def test_reinforcements_count_with_those_already_there():
    turn = party(4)
    turn.spawn_group("goblin", None, 3)
    assert "Only 1 came" in turn.spawn_group("goblin", None, 3)
    with pytest.raises(RuleError, match="as large as"):
        turn.spawn_group("goblin", None, 1)


def test_the_kind_is_not_used_as_a_name():
    turn = context(hero(level=3))
    turn.spawn_group("goblin", "goblins", 2)
    assert [e.name for e in turn.living_enemies()] == ["Goblin 1", "Goblin 2"]


def test_the_dm_adds_a_group_with_one_call(client, fake):
    host = host_game(client)
    fake.script = [
        Step(tool_calls=[ToolCall("s", "spawn_enemy", {"monster": "goblin", "count": 2})]),
        Step(text="Two goblins scramble out of the dark."),
    ]
    assert host.act("I listen at the door").status_code == 200
    # One hero of level 1 faces one at a time; the model is told so.
    assert len(host.state()["encounter"]["enemies"]) == 1


# --- story wording ----------------------------------------------------------

@pytest.mark.parametrize(("line", "told"), [
    ("Goblin 1 attacks Ada: d20 [3] +4 = 7 vs AC 16, miss",
     "Goblin 1 attacks Ada and misses."),
    ("Troll 1 attacks Ada (Claw): d20 [15] +7 = 22 vs AC 16, hit. Ada takes 9 damage "
     "(3/12 HP)", "Troll 1 attacks Ada and lands a hit. Ada is badly hurt."),
    ("Ada attacks Ogre 1 with Mace: d20 [20] +5 = 25 vs AC 11, critical hit. Ogre 1 takes "
     "11 damage and has 48/59 HP",
     "Ada attacks Ogre 1 with Mace and lands a critical hit. Ogre 1 is hurt."),
    ("Ada dex save 12 vs DC 15: failure. Ada takes 40 damage (2/42 HP)",
     "Ada is caught by it. Ada is badly hurt."),
    ("Ada perception vs DC 12: d20 [3] +5 = 8, failure", "Ada's perception fails."),
    ("Ada athletics check vs DC 12: d20 [15] +5 = 20, success",
     "Ada's athletics check succeeds."),
    ("Goblin 2 (id goblin-2) joins the encounter", "Goblin 2 joins the fight."),
    ("It is Ada's turn", "It is Ada's turn."),
    # Harm and healing, in words.
    ("Ada takes 9 damage (21/30 HP)", "Ada is hurt."),
    ("Ada takes 15 damage (15/30 HP)", "Ada is badly hurt."),
    ("A fall: Ada takes 9 damage and falls unconscious", "A fall: Ada falls unconscious."),
    ("Ada takes 90 damage and is killed outright", "Ada is killed outright."),
    ("Ada takes 9 damage while down (dying)", "Ada is struck while down."),
    ("Ada takes 9 damage while down (dead)", "Ada is struck while down and dies."),
    ("Ada's temporary HP absorbs 4 damage", "Ada comes through unharmed."),
    ("Fang takes 8 damage and is gone", "Fang is gone."),
    ("Ogre 1 takes 0 damage (immune to poison) and has 59/59 HP", "Ogre 1 takes no harm."),
    ("Zombie 1 takes 9 damage (vulnerable to fire) (undead fortitude: con save 15 vs DC 14 "
     "(-1d4 bane 3)) and has 1/22 HP", "Zombie 1 is badly hurt."),
    ("Ogre 1 takes 4 damage and has 55/59 HP. Ogre 1 comes to its senses",
     "Ogre 1 is hurt. Ogre 1 comes to its senses."),
    ("Ada attacks Ogre 1 with Maul: d20 [2] +5 = 7 vs AC 11, miss, but it grazes. Ogre 1 takes "
     "3 damage and has 56/59 HP", "Ada attacks Ogre 1 with Maul and only grazes. Ogre 1 is hurt."),
    ("Ogre 1 wis save -1 vs DC 14: failure", "Ogre 1 is caught by it."),
    ("Ada uses Potion of Healing: Ada regains 8 HP", "Ada uses Potion of Healing: Ada recovers."),
    ("Ada regains 0 HP", "Ada feels no better."),
    ("Troll 1 regenerates 10 HP", "Troll 1 recovers."),
    ("Ada gains 5 HP (43/43 HP)", "Ada feels hardier."),
    ("Ada casts Aid (level 3 slot)", "Ada casts Aid."),
    ("Ada recovers spell slots: level 1, level 1", "Ada feels magic return."),
    ("Death save 12: 1 successes, 0 failures (dying)", "Life still hangs by a thread."),
    ("Death save 20: Ada regains 1 HP", "Ada recovers."),
    ("Ada gains 50 gp (reward)", "Ada gains 50 gp (reward)."),  # money may be told
])
def test_the_story_carries_no_dice(line, told):
    assert prose.tell([line]) == told


def test_the_killing_blow_is_told():
    line = (
        "Ada attacks Goblin 1 with Mace: d20 [14] +2 = 16 vs AC 15, hit. Goblin 1 takes "
        "7 damage and is defeated. Each party member gains 50 XP"
    )
    assert prose.tell([line]) == (
        "Ada attacks Goblin 1 with Mace and lands a hit. Goblin 1 is defeated."
    )


def test_initiative_and_experience_stay_in_the_log():
    assert prose.tell(["Ada rolls initiative: d20 [4] +2 = 6",
                       "Each party member gains 50 XP"]) == ""


@pytest.mark.parametrize("seed", range(40))
def test_no_dice_survive_real_fights_nights_and_escapes(seed):
    import random

    rng = random.Random(seed)
    first, second = hero(level=3), hero("wizard", level=3, character_id="c2")
    turn = TurnContext(GameState(characters={"c1": first, "c2": second}), "c1", rng)
    resolve_night(turn, RestProposal(
        kind="long", proposed_by="c1", plans={"c1": RestPlan(activity="watch_1")}
    ))
    if not turn.living_enemies():
        turn.spawn_group("wolf", None, 2)
    proposal = RestProposal(kind="flee", proposed_by="c1")
    if any(c.hp for c in turn.state.characters.values()):
        resolve_departure(turn, proposal)
    for enemy in turn.living_enemies():
        target = next((c for c in turn.state.characters.values() if c.hp > 0), None)
        if target:
            turn.enemy_turn(enemy.id, target.id)
    told = prose.tell(turn.log)
    assert not re.search(r"d20|vs AC|vs DC|\bHP\b|\bdamage\b|\(id ", told), told
