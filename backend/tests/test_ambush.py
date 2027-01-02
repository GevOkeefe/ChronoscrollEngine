"""Sneaking up, lying in wait, and what surprise is worth."""

import pytest

from app.game import combat, prose
from app.game.dm import execute_tool
from app.game.engine import Encounter, GameState, Intent, TurnContext
from app.game.prompt_state import state_json
from app.llm.base import ToolCall
from app.rules.data import MONSTERS
from app.rules.sheet import passive_perception
from tests.conftest import ScriptedRng
from tests.test_rules import hero
from tests.test_talents import fighting, foe


def party(*rolls, size=1, fallback=10):
    """Characters with Dexterity +2 and passive perception as their sheet says."""
    heroes = {}
    for number in range(1, size + 1):
        one = hero(character_id=f"c{number}")
        one.name = f"H{number}"
        heroes[one.id] = one
    return TurnContext(GameState(characters=heroes), "c1", ScriptedRng(*rolls, fallback=fallback))


def sneak(turn, group=False):
    turn.resolve_intent(Intent(type="check", skill="stealth", group=group))
    return turn


def told(turn, text):
    return [line for line in turn.log if text in line]


def fight(turn):
    return turn.state.encounter


# --- the party sneaks -------------------------------------------------------------

def test_stealth_before_a_fight_surprises_creatures():
    turn = sneak(party(15, 9, 14, 3))  # stealth, then initiative: mine, the goblin's two
    bonus = fight(turn).stealth["c1"] - 15
    assert "sneaking_unnoticed" in state_json(turn)
    assert "taken by surprise" in turn.bring_in("goblin")
    combat.sync(turn)
    assert fight(turn).surprised == ["goblin-1"] and not fight(turn).stealth
    assert fight(turn).order[-1].id == "goblin-1" and fight(turn).order[-1].initiative == 5
    assert bonus >= 0 and turn.actor.effects["hidden"] == "first"
    assert turn.attack_mode("goblin-1", turn.actor) == "advantage"


def test_a_noticed_party_surprises_nobody():
    turn = sneak(party(2))
    assert "noticed the party coming" in turn.bring_in("goblin")
    combat.sync(turn)
    assert not fight(turn).surprised and "hidden" not in turn.actor.effects


def test_without_sneaking_nothing_is_compared():
    turn = party()
    turn.looks_for_trouble = True
    assert turn.bring_in("goblin") == "Goblin 1 (id goblin-1) joins the encounter"


def test_half_of_the_party_must_go_unnoticed():
    for quiet, caught in ((2, True), (1, False)):
        turn = party(size=4)
        fight(turn).stealth = {"c1": 20, "c2": 20 if quiet == 2 else 1, "c3": 1}
        turn.bring_in("goblin", count=2)
        assert bool(fight(turn).surprised) is caught
        combat.sync(turn)
        assert turn.actor.effects["hidden"] == "first"  # whatever the others do
        assert "hidden" not in turn.state.characters["c3"].effects


def test_the_unconscious_do_not_count():
    turn = party(size=3)
    for number in (2, 3):
        turn.state.characters[f"c{number}"].hp = 0
    fight(turn).stealth = {"c1": 20}
    turn.bring_in("goblin")
    assert fight(turn).surprised


def test_each_kind_notices_for_itself_and_the_sharpest_decides_who_is_hidden():
    turn = party(size=3)
    fight(turn).stealth = {"c1": 10, "c2": 10, "c3": 10}
    turn.bring_in("goblin")  # passive perception 9
    turn.bring_in("wolf")  # 13
    combat.sync(turn)
    assert fight(turn).surprised == ["goblin-1"]
    assert not turn.actor.effects.get("hidden")


def test_the_first_roll_stands():
    turn = sneak(party(4, 20))
    first = fight(turn).stealth["c1"]
    turn.action_used = False
    sneak(turn)
    assert fight(turn).stealth["c1"] == first and told(turn, "the first roll counts")
    assert prose.tell(told(turn, "already")) == "H1 keeps sneaking."


def test_sneaking_wears_off():
    turn = sneak(party(15, size=2))
    for _ in range(3):  # as many actions as there are characters, and one more
        turn.count_action()
        assert fight(turn).stealth
    turn.count_action()
    assert not fight(turn).stealth
    turn.action_used = False
    sneak(turn)
    assert fight(turn).stealth  # and may be tried anew


@pytest.mark.parametrize("skill,over", [("persuasion", True), ("perception", False)])
def test_talking_gives_a_character_away(skill, over):
    turn = sneak(party(15))
    turn.action_used = False
    turn.resolve_intent(Intent(type="check", skill=skill))
    assert (not fight(turn).stealth) is over


def test_a_spell_gives_its_caster_away():
    turn = sneak(party(15))
    turn.reveal(turn.actor)  # every spell and every attack does this
    assert not fight(turn).stealth


def test_a_group_sneaks_without_a_fixed_difficulty():
    turn = sneak(party(8, 9, size=2), group=True)
    assert len(fight(turn).stealth) == 2 and not told(turn, "vs DC")
    assert set(turn.outcomes) == {""}


def test_failing_the_dungeon_masters_check_ends_it():
    turn = party(3, 15)
    turn.ability_check("c1", "stealth", 15, "none", False)
    assert not fight(turn).stealth
    turn.ability_check("c1", "stealth", 12, "none", False)
    assert fight(turn).stealth
    group = party(2, 2, 19, size=3)
    group.party_check("stealth", 15)
    assert not fight(group).stealth
    quiet = party(2, 19, 19, size=3)
    quiet.party_check("stealth", 15)
    assert len(fight(quiet).stealth) == 3


def test_a_place_to_hide_lasts_through_the_first_turn():
    turn = party(1, 20, fallback=1, size=2)  # H2 acts first, then the goblin or H1
    fight(turn).stealth = {"c1": 20, "c2": 20}
    turn.bring_in("goblin")
    combat.sync(turn)
    active = turn.state.characters[fight(turn).active_id]
    assert active.effects["hidden"] == "first"
    combat.end_turn(turn)
    assert "hidden" not in active.effects


def test_ending_a_turn_does_not_end_invisibility():
    from app.game.state import ActiveSpell
    turn = party(20, fallback=1)
    turn.state.spells = [ActiveSpell(
        spell="invisibility", caster_id="c1", targets=["c1"], actions=3)]
    fight(turn).stealth = {"c1": 20}
    turn.bring_in("goblin")
    combat.sync(turn)
    combat.end_turn(turn)
    assert turn.state.spells


def test_an_attack_gives_the_place_away():
    turn = party(20, fallback=5)
    fight(turn).stealth = {"c1": 20}
    turn.bring_in("zombie")
    combat.sync(turn)
    turn.attack("zombie-1", None)
    assert "hidden" not in turn.actor.effects
    assert turn.attack_mode("zombie-1", turn.actor) == "none"


# --- creatures in ambush ----------------------------------------------------------

def test_sneaky_creatures_lie_in_wait():
    turn = party(15, 12, 3, 10, size=2)
    turn.state.characters["c2"].skills = ["perception"]
    turn.state.characters["c2"].abilities["wis"] = 30
    line = turn.bring_in("goblin", count=2)
    assert "H1 taken by surprise" in line and fight(turn).surprised == ["c1"]
    assert prose.tell(told(turn, "ambush")) == (
        "An ambush by Goblin 1, Goblin 2, H1 taken by surprise.")
    combat.sync(turn)
    mine = next(e for e in fight(turn).order if e.id == "c1")
    assert mine.initiative == 3 + turn.actor.initiative  # the lower of 12 and 3


def test_a_watchful_party_is_not_surprised():
    turn = party(1)
    assert "nobody taken by surprise" in turn.bring_in("wolf")
    assert not fight(turn).surprised


@pytest.mark.parametrize("monster", ["orc", "skeleton", "zombie"])
def test_clumsy_creatures_never_do(monster):
    assert MONSTERS[monster].stealth is None
    turn = party(20)
    assert "ambush" not in turn.bring_in(monster)


def test_creatures_that_were_seen_cannot_ambush():
    for lately in ("I attack the goblins", "Two Goblins argue by the fire."):
        turn = party(20)
        turn.lately = lately
        assert "ambush" not in turn.bring_in("goblin")
    turn = party(20)
    turn.looks_for_trouble = True
    assert "ambush" not in turn.bring_in("goblin")


def test_reinforcements_and_whoever_meets_a_sneaking_party_do_not():
    turn = party(20, size=3)
    turn.bring_in("orc")
    combat.sync(turn)
    assert "ambush" not in turn.bring_in("goblin")
    quiet = party(20)
    fight(quiet).stealth = {"c1": 1}
    assert "ambush" not in quiet.bring_in("goblin")


def test_the_model_is_told():
    turn = party(20)
    result = execute_tool(turn, ToolCall("1", "spawn_enemy", {"monster": "goblin"}))
    assert not result.is_error and "H1 taken by surprise" in result.content


def test_passive_perception_is_the_one_on_the_sheet():
    assert passive_perception(hero()) == 10 + hero().skill_modifier("perception")


# --- what it is worth -------------------------------------------------------------

def struck_by(monster, *rolls, surprised=True, round_number=1, allies=0, fallback=3, extra=()):
    """The creature attacks the first character; returns the lines of its turn."""
    turn = fighting("fighter", enemies=(monster, *extra), allies=allies)
    encounter = fight(turn)
    encounter.surprised = ["c1"] if surprised else []
    encounter.round = round_number
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    turn.log.clear()
    turn._enemies_acted.clear()
    turn.enemy_turn(foe(turn).id, "c1")
    return turn


@pytest.mark.parametrize("surprised,round_number,hits", [(True, 1, 1), (False, 1, 0), (True, 2, 0)])
def test_a_bugbear_strikes_harder_at_the_surprised(surprised, round_number, hits):
    assert MONSTERS["bugbear"].traits.surprise_attack == "2d6"
    turn = struck_by("bugbear", 18, surprised=surprised, round_number=round_number)
    lines = told(turn, "before")
    assert len(lines) == hits
    assert prose.tell(lines) == "Bugbear 1 strikes before Ada is ready." * hits


def test_a_doppelganger_has_advantage_on_the_surprised():
    traits = MONSTERS["doppelganger"].traits
    assert traits.ambusher and traits.surprise_attack == "3d6"
    turn = struck_by("doppelganger", fallback=18)
    assert len(told(turn, "before")) == 2  # every hit
    assert turn.opening(foe(turn), turn.actor) == "advantage"
    calm = struck_by("doppelganger", fallback=18, surprised=False)
    assert not told(calm, "before") and calm.opening(foe(calm), calm.actor) == "none"


def test_a_spy_finds_one_opening_a_turn():
    assert MONSTERS["spy"].traits.sneak_attack == "2d6"
    alone = struck_by("spy", 18, 4, 18)
    assert not told(alone, "opening")
    backed = struck_by("spy", 18, 3, 3, 3, 18, extra=("ogre",))
    assert len(told(backed, "opening")) == 1
    spy = foe(backed)
    assert "Sneak Attack" in spy.spent
    backed.start_enemy_turn(spy)
    assert "Sneak Attack" not in spy.spent


def test_no_opening_at_disadvantage():
    turn = fighting("fighter", enemies=("spy", "ogre"))
    attack = MONSTERS["spy"].attacks[0]
    assert not turn.cheap_shot(foe(turn), attack, turn.actor, "disadvantage", False)
    assert turn.cheap_shot(foe(turn), attack, turn.actor, "advantage", False)


def test_an_assassin_is_deadly_in_the_first_round():
    turn = fighting("fighter", enemies=("ogre",), allies=1)
    turn.human_dm = True
    turn.spawn_enemy("assassin")
    killer, encounter = foe(turn, 1), fight(turn)
    assert MONSTERS["assassin"].traits.assassinate
    encounter.order = [next(e for e in encounter.order if e.id == "c1"),
                       encounter.order[0].model_copy(update={"id": killer.id, "side": "enemy"}),
                       next(e for e in encounter.order if e.id == "c2")]
    encounter.current, encounter.round = 1, 1
    ally = turn.state.characters["c2"]
    assert turn.opening(killer, ally) == "advantage"
    assert turn.opening(killer, turn.actor) == "none"  # has had a turn
    encounter.surprised = ["c2"]
    turn.rng = ScriptedRng(17, 17, fallback=1)
    line = turn.strike(killer, MONSTERS["assassin"].attacks[0], ally, "none")[0]
    assert "hit" in line and told(turn, "finds an opening: 8 more")  # 4d6, doubled, all ones
    encounter.round = 2
    assert turn.opening(killer, ally) == "none"


# --- what is saved ----------------------------------------------------------------

def test_games_saved_before_this_still_load():
    old = Encounter().model_dump()
    for key in ("stealth", "stealth_left", "surprised"):
        del old[key]
    assert Encounter.model_validate(old).stealth == {}


def test_surprise_is_forgotten_with_the_fight():
    turn = party(20)
    turn.bring_in("goblin")
    combat.sync(turn)
    assert fight(turn).surprised
    turn.end_encounter("Over")
    assert not fight(turn).surprised
