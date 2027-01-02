"""A turn that goes on after the action: bonus actions, the off hand, and ending it."""

import pytest

from app.game import abilities
from app.game.state import Intent
from app.llm.base import Step
from app.rules.blows import second_weapon
from app.rules.character import RuleError
from tests.conftest import ScriptedRng
from tests.test_game import (  # noqa: F401 (fixtures)
    client, fake, host_game, join, spawn, turn_of,
)
from tests.test_magic import again
from tests.test_rules import item
from tests.test_wards import log, wizard


def duelist(*weapons, class_name="rogue", **kwargs):
    """Somebody with these weapons in hand, facing an enemy with plenty of hit points."""
    turn = wizard(class_name=class_name, **kwargs)
    turn.actor.items = [item(w) for w in weapons]
    turn.actor.refit(turn.actor.lent_hp)
    turn.state.encounter.enemies[0].hp = turn.state.encounter.enemies[0].max_hp = 200
    return turn


def strike(turn, weapon, *rolls):
    turn.rng = ScriptedRng(*rolls, fallback=1)
    turn.resolve_intent(Intent(type="attack", item=weapon, target_id="goblin-1"))
    return turn


# --- the off hand ---------------------------------------------------------------------

def test_a_second_light_weapon_strikes_without_the_modifier():
    turn = strike(duelist("dagger", "shortsword"), "Dagger", 15, 2)
    enemy = turn.state.encounter.enemies[0]
    assert turn.stays_open() and "Off-hand attack" in turn.bonus_options()
    before, modifier = enemy.hp, turn.actor.modifier("dex")
    assert modifier > 0
    turn.rng = ScriptedRng(15, 4, fallback=1)
    abilities.use(turn, "off_hand", "goblin-1")
    assert "strikes with the other hand" in log(turn)
    dealt = before - enemy.hp
    assert 4 <= dealt < 4 + modifier
    assert turn.state.encounter.bonus_used and "Off-hand attack" not in turn.bonus_options()
    with pytest.raises(RuleError, match="bonus action"):
        abilities.use(turn, "off_hand", "goblin-1")


def test_sneak_attack_comes_once_a_turn():
    turn = duelist("dagger", "shortsword", allies=1)
    turn.state.encounter.current = next(
        i for i, c in enumerate(turn.state.encounter.order) if c.id == "c1")
    strike(turn, "Dagger", 15, 2)
    assert turn.state.encounter.once == ["sneak"]
    enemy = turn.state.encounter.enemies[0]
    before = enemy.hp
    turn.rng = ScriptedRng(15, 4, fallback=6)
    abilities.use(turn, "off_hand", "goblin-1")
    assert before - enemy.hp == 4  # and no dice besides
    # A miss with the first leaves it for the second.
    turn.state.encounter.begin_turn()
    turn.action_used = False
    strike(turn, "Dagger", 2)
    before = enemy.hp
    turn.rng = ScriptedRng(15, 4, fallback=6)
    abilities.use(turn, "off_hand", "goblin-1")
    assert before - enemy.hp > 4


def test_the_fighting_style_adds_the_modifier():
    dealt = []
    for style in ({}, {"style": ["two_weapon"]}):
        turn = duelist("shortsword", "shortsword", class_name="fighter")
        turn.actor.features = {
            **turn.actor.features, **(style or {"style": ["defense"]})}
        strike(turn, "Shortsword", 2)
        enemy = turn.state.encounter.enemies[0]
        before = enemy.hp
        turn.rng = ScriptedRng(15, 4, fallback=1)
        abilities.use(turn, "off_hand", "goblin-1")
        dealt.append(before - enemy.hp)
    assert dealt[1] - dealt[0] == max(turn.actor.modifier(a) for a in ("str", "dex"))


@pytest.mark.parametrize("weapons", [
    ("dagger",), ("dagger", "longsword"), ("longsword", "greatsword"), ("shortbow", "dagger"),
])
def test_one_light_weapon_is_not_enough(weapons):
    turn = duelist(*weapons, class_name="fighter")
    assert second_weapon(turn.actor) is None
    with pytest.raises(RuleError):
        abilities.use(turn, "off_hand", "goblin-1")


def test_a_shield_leaves_no_hand_free():
    turn = duelist("dagger", "shortsword", "shield", class_name="fighter")
    assert second_weapon(turn.actor)
    turn.actor.put_on("Shield")
    assert second_weapon(turn.actor) is None


def test_it_follows_an_attack_with_a_light_weapon_only():
    turn = duelist("dagger", "shortsword", "longsword", class_name="fighter")
    with pytest.raises(RuleError, match="First attack"):
        abilities.use(turn, "off_hand", "goblin-1")
    strike(turn, "Longsword", 2)
    assert turn.off_hand_weapon() is None
    strike(again(turn), "Dagger", 2)
    assert turn.off_hand_weapon().name == "Shortsword"


# --- what keeps a turn open --------------------------------------------------------------

def test_nothing_to_do_ends_the_turn():
    turn = strike(duelist("longsword", class_name="wizard"), "Longsword", 2)
    assert turn.bonus_options() == [] and not turn.stays_open()


def test_a_spell_with_the_action_leaves_no_bonus_spell():
    turn = wizard("healing_word", "cure_wounds", class_name="cleric")
    turn.actor.hp -= 5
    assert "Healing Word" in turn.bonus_options()
    turn.cast("cure_wounds", 1, "c1")
    assert "Healing Word" not in turn.bonus_options()
    with pytest.raises(RuleError, match="no bonus-action spell"):
        turn.action_used = False
        turn.cast("healing_word", 1, "c1")


def test_healing_is_no_reason_to_wait_when_nobody_is_hurt():
    turn = wizard("healing_word", class_name="cleric")
    assert "Healing Word" not in turn.bonus_options()
    fighter = duelist("longsword", class_name="fighter")
    assert "Second Wind" not in fighter.bonus_options()
    fighter.actor.hp -= 3
    assert "Second Wind" in fighter.bonus_options()


def test_action_surge_after_the_action_gives_another_one():
    turn = strike(duelist("dagger", "dagger", class_name="fighter"), "Dagger", 2)
    assert turn.stays_open()
    abilities.use(turn, "action_surge", "")
    assert not turn.state.encounter.acted and not turn.state.encounter.extra_actions


# --- through the API --------------------------------------------------------------------

def duel(client, fake, other="wizard"):  # noqa: F811
    """A fighter, whose bonus action is Second Wind once they are hurt, and a friend."""
    host = host_game(client)
    guest = join(client, host, other)
    fake.script = [spawn("orc"), Step(text="An orc appears.")]
    host.act()
    fake.script = []
    return host, guest


def hurt(client, seat, hp=3):  # noqa: F811
    async def change(db, session, state):
        state.characters[seat.character_id].hp = hp

    manager = client.app.state.manager
    client.portal.call(manager._mutate, seat.session_id, change)


ATTACK = {"type": "attack", "target_id": "orc-1"}


def test_the_story_follows_when_the_turn_is_over(client, fake):  # noqa: F811
    host, guest = duel(client, fake)
    hurt(client, host)
    client.app.state.manager._rng.fallback = 2  # everybody misses
    asked = len(fake.prompts)
    done = host.act("I lunge at it", intent=ATTACK)
    assert done.status_code == 200, done.text
    state = host.state()
    assert done.json()["turn"]["log"] and done.json()["narrative"] == ""
    assert len(fake.prompts) == asked and turn_of(host) == host.character_id
    assert state["encounter"]["acted"] and state["encounter"]["bonus_options"] == ["Second Wind"]
    assert "untold" not in state["encounter"]
    # No second action, and nobody else's turn.
    again_ = host.act("I lunge again", intent=ATTACK)
    assert again_.status_code == 422 and "bonus action" in again_.text
    assert guest.act(intent=ATTACK).status_code == 409
    # The bonus action ends it, and now all of it is told.
    used = host.call("POST", "/api/character/abilities", json={"ability": "second_wind"})
    assert used.status_code == 200, used.text
    assert len(fake.prompts) == asked + 1 and turn_of(host) == guest.character_id
    told = used.json()["turns"][-1]
    assert told["narrative"] and told["intent"]["type"] == "end"
    assert "I lunge at it" in fake.prompts[-1] and "second wind" in fake.prompts[-1]
    assert "attacks Orc 1" in fake.prompts[-1]
    # The first part is not in the story a second time.
    fake.script = [Step(text="On it goes.")]
    guest.act("I shout")
    assert fake.prompts[-1].count("I lunge at it") == 1


def test_end_turn(client, fake):  # noqa: F811
    host, guest = duel(client, fake)
    early = host.act("I end my turn.", intent={"type": "end"})
    assert early.status_code == 409 and "still have your action" in early.text
    hurt(client, host)
    host.act("I lunge at it", intent=ATTACK)
    done = host.act("I end my turn.", intent={"type": "end"})
    assert done.status_code == 200, done.text
    assert done.json()["narrative"] and turn_of(host) == guest.character_id
    assert not host.state()["encounter"]["acted"]


def test_a_described_action_is_answered_first(client, fake):  # noqa: F811
    host, guest = duel(client, fake)
    hurt(client, host)
    asked = len(fake.prompts)
    done = host.act("I kick sand in its eyes")
    assert done.json()["narrative"] and len(fake.prompts) == asked + 1
    assert host.state()["encounter"]["acted"]
    # Only the creatures' answer is left, which needs no model.
    assert host.act("End", intent={"type": "end"}).status_code == 200
    assert len(fake.prompts) == asked + 1 and turn_of(host) == guest.character_id


def test_a_failed_story_leaves_the_turn_open(client, fake):  # noqa: F811
    from app.llm.base import LLMError

    host, _ = duel(client, fake)
    hurt(client, host)
    host.act("I lunge at it", intent=ATTACK)
    before = host.state()
    fake.script = [LLMError("offline")]
    assert host.act("End", intent={"type": "end"}).status_code == 502
    assert host.state() == before


def test_the_host_can_skip_what_is_left_of_a_turn(client, fake):  # noqa: F811
    host, guest = duel(client, fake, "barbarian")  # who could rage
    assert host.act("Hold", intent={"type": "pass"}).status_code == 200
    guest.act("I lunge at it", intent=ATTACK)
    asked = len(fake.prompts)
    skipped = host.call("POST", f"/api/session/{host.session_id}/combat/skip",
                        json={"character_id": guest.character_id})
    assert skipped.status_code == 200, skipped.text
    assert turn_of(host) != guest.character_id and len(fake.prompts) == asked + 1
    assert "I lunge at it" in fake.prompts[-1]


def test_victory_ends_the_turn_at_once(client, fake):  # noqa: F811
    host, _ = duel(client, fake)
    hurt(client, host)

    async def weaken(db, session, state):
        state.encounter.enemies[0].hp = 1

    manager = client.app.state.manager
    client.portal.call(manager._mutate, host.session_id, weaken)
    manager._rng.fallback = 15
    done = host.act("I lunge at it", intent=ATTACK)
    assert done.json()["narrative"] and host.state()["encounter"]["enemies"] == []
