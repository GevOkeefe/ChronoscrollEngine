"""A ghost that takes a hero's body, and how it is driven out."""

import pytest

from app.game import abilities, combat, companions, prose
from app.game.engine import GameState, Intent
from app.game.possession import POSSESSION, possessor
from app.game.prompt_state import state_json
from app.game.state import ActiveSpell
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from tests.test_hiding import dice, fight
from tests.test_rules import item
from tests.test_talents import foe

LOW, HIGH = 1, 20


def haunted(*enemies, allies=1, **kwargs):
    """A fight with a ghost that has shown its visage already."""
    turn = fight(*(enemies or ("ghost",)), allies=allies, **kwargs)
    foe(turn).spent = ["Horrifying Visage"]
    return turn


def takes(turn, target="c2", save=LOW, fallback=10):
    dice(turn, save, fallback=fallback)
    turn._enemies_acted.clear()
    turn.enemy_turn(foe(turn).id, target)
    return foe(turn)


def taken(**kwargs):
    turn = haunted(**kwargs)
    takes(turn)
    assert foe(turn).possesses == "c2"
    turn.log.clear()
    turn.outcomes.clear()
    return turn, foe(turn), turn.state.characters["c2"]


def test_only_a_ghost_possesses():
    assert [k for k, m in MONSTERS.items() if m.possession] == ["ghost"]
    rule = MONSTERS["ghost"].possession
    assert (rule.dc, rule.ability, rule.recharge) == (13, "cha", 6)


def test_it_slips_into_a_body():
    turn, ghost, host = taken()
    assert ghost.name == "Ghost 1 (in Ally 1)"
    assert "incapacitated" in host.conditions and "c2" not in turn.prey()
    assert possessor(turn.state, "c2") is ghost
    assert [a.name for a in turn.state.encounter.afflictions] == [POSSESSION]


def test_who_resists_is_safe_from_it():
    turn = haunted()
    ghost = takes(turn, save=HIGH)
    assert not ghost.possesses and turn.state.encounter.braved
    ghost.spent = ["Horrifying Visage"]
    takes(turn)
    assert not foe(turn).possesses and "attacks" in turn.log[-1]


@pytest.mark.parametrize("why", ["alone", "down", "held", "protected"])
def test_whom_it_leaves_alone(why):
    turn = haunted(allies=0 if why == "alone" else 1)
    target = "c1" if why in ("alone", "down", "held") else "c2"
    if why == "down":
        turn.state.characters["c2"].hp = 0
    if why == "held":
        turn.state.characters["c2"].set_condition("paralyzed", True)
    if why == "protected":
        turn.state.spells = [ActiveSpell(
            spell="protection_from_evil", caster_id="c1", targets=["c2"])]
    assert not takes(turn, target).possesses


def test_it_recharges_on_a_six():
    turn = haunted()
    foe(turn).spent = ["Horrifying Visage", POSSESSION]
    dice(turn, 5, fallback=LOW)
    turn.enemy_turn(foe(turn).id, "c2")
    assert not foe(turn).possesses
    turn._enemies_acted.clear()
    dice(turn, 6, fallback=LOW)
    turn.enemy_turn(foe(turn).id, "c2")
    assert foe(turn).possesses == "c2"


def test_it_fights_with_the_body_but_without_its_training():
    turn, ghost, host = taken(weapons=("longsword",))
    host.items = [item("longsword")]
    host.abilities = {**host.abilities, "str": 16}
    dice(turn, 15, 4)
    turn._enemies_acted.clear()
    before = turn.actor.hp
    turn.enemy_turn(ghost.id, "c1")
    assert "d20 [15] +3 = 18" in turn.log[-1]
    assert before - turn.actor.hp == 4 + 3
    assert "turns Ally 1's body against" in " ".join(turn.log)


def test_blows_strike_the_body():
    turn, ghost, host = taken()
    full, hp = ghost.hp, host.hp
    assert turn.enemy_armor_class(ghost) == turn.armor_class(host)
    dice(turn, 19, 5)
    turn.attack(ghost.id, None)
    assert ghost.hp == full and host.hp < hp


def test_the_body_is_knocked_out_and_the_ghost_stands_there():
    turn, ghost, host = taken()
    host.hp = 2
    dice(turn, 19, 8, 2, 2)  # the second strike goes for the ghost itself, and misses
    turn.attack(ghost.id, None)
    assert host.hp == 0 and host.status == "stable"
    assert "knocked out, but not dying" in " ".join(turn.log)
    assert not ghost.possesses and "(in" not in ghost.name
    assert "incapacitated" not in host.conditions and "unconscious" in host.conditions
    assert "attacks Ghost" in turn.log[-1] and "(in" not in turn.log[-1]


def test_even_a_mighty_blow_does_not_kill():
    turn, ghost, host = taken()
    host.hp = 1
    turn._hurt_enemy(ghost, 500, "slashing")
    assert host.status == "stable"


def test_areas_pass_the_body_by():
    turn, ghost, host = taken(class_name="wizard")
    turn.actor.spells = ["fireball", "fire_bolt", "hypnotic_pattern", "hold_person"]
    dice(turn)
    with pytest.raises(RuleError, match="friend with a ghost inside"):
        turn.cast("fireball", 3, None)
    with pytest.raises(RuleError, match="cannot reach"):
        turn.cast("hold_person", 2, ghost.id)
    hp = host.hp
    dice(turn, 19)
    turn.cast("fire_bolt", 0, ghost.id)
    assert host.hp < hp


def test_a_cleric_turns_it_out():
    turn, ghost, host = taken(class_name="cleric")
    dice(turn, LOW)
    abilities.use(turn, "turn_undead", "")
    assert not ghost.possesses and ghost.turned and host.hp == host.max_hp
    assert "incapacitated" not in host.conditions


def test_it_leaves_when_nobody_else_is_left():
    turn, ghost, host = taken()
    turn.actor.hp = 0
    turn.actor.set_condition("unconscious", True)
    turn.start_enemy_turn(ghost)
    assert not ghost.possesses and turn.prey() == ["c2"]


def test_the_turn_of_the_possessed_passes():
    turn, ghost, host = taken(allies=2)
    order = turn.state.encounter.order
    assert {entry.id for entry in order} >= {"c1", "c2", "c3"}
    dice(turn, fallback=2)
    seen = []
    for _ in range(4):
        combat.end_turn(turn)
        seen.append(turn.state.encounter.active_id)
        if not ghost.possesses:
            break
    assert "c2" not in seen


def test_the_possessed_cannot_act():
    turn, _, _ = taken()
    turn.actor_id = "c2"
    with pytest.raises(RuleError, match="incapacitated"):
        turn.resolve_intent(Intent(type="attack", target_id=foe(turn).id))


def test_other_creatures_and_companions_leave_the_body_alone():
    turn = haunted("ghost", "goblin", allies=1)
    takes(turn)
    assert turn.prey() == ["c1"]
    wolf = turn.join(turn.actor, "wolf", "Fang", "ally")
    foe(turn, 1).hp = 0
    hp = turn.state.characters["c2"].hp
    dice(turn, fallback=15)
    companions.take_turn(turn, "c1")
    assert turn.state.characters["c2"].hp == hp
    companions.command(turn.state, wolf.id, "attack", foe(turn).id)
    companions.take_turn(turn, "c1")
    assert turn.state.characters["c2"].hp < hp


def test_the_end_of_the_fight_frees_everybody():
    turn, ghost, host = taken()
    turn.end_encounter("It is over")
    assert host.conditions == [] and not turn.state.encounter.afflictions


def test_a_ghost_that_is_taken_away_holds_nobody():
    turn, ghost, host = taken()
    turn.state.encounter.enemies = []
    turn.drive_out()
    assert host.conditions == []


def test_what_the_model_and_the_story_hear():
    turn, ghost, host = taken()
    told = state_json(turn)
    assert '"controls_the_body_of":"Ally 1"' in told and "possesses" not in told
    host.hp = 1
    dice(turn, 19, 8, 2, 2)
    turn.attack(ghost.id, None)
    story = prose.tell(turn.log)
    assert "is knocked out" in story and not any(c.isdigit() for c in story.replace(
        "Ghost 1", "").replace("Ally 1", ""))


def test_old_games_know_nothing_of_it():
    state = haunted().state.model_dump()
    for enemy in state["encounter"]["enemies"]:
        del enemy["possesses"], enemy["ethereal"]
    loaded = GameState.model_validate(state)
    assert loaded.encounter.enemies[0].possesses == ""
