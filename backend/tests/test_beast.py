"""Lycanthropes that pass for animals, heroes with the curse, and a night hag's visits."""

import pytest

from app.game import combat
from app.game.beast import SHAPE, beast_view
from app.game.encounter import resolve_departure
from app.game.engine import Intent
from app.game.prompt_state import state_json
from app.game.rest import resolve_night
from app.game.state import ActiveSpell, Affliction, GameState, RestProposal
from app.game.told import _CALLED
from app.rules import srd
from app.rules.blows import blow
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from app.rules.lures import BEASTS
from app.rules.monsters import find_monster
from tests.conftest import ScriptedRng
from tests.test_enemy_magic import fight
from tests.test_magic import again, log
from tests.test_rules import context, hero
from tests.test_sustained import foe

FORMS = {"werewolf-wolf": "wolf", "wererat-rat": "giant-rat", "wereboar-boar": "boar",
         "weretiger-tiger": "tiger", "werebear-bear": "brown-bear"}


# --- wolves that are none -------------------------------------------------------------

def test_every_lycanthrope_passes_for_its_animal():
    assert {k: m.poses_as for k, m in MONSTERS.items() if m.poses_as} == FORMS
    for key in FORMS:
        kind = key.split("-")[0]
        assert MONSTERS[key].changes_to == f"{kind}-hybrid"
        assert MONSTERS[key].dies_as == f"{kind}-human"
    assert find_monster("wolf").key == "wolf" and find_monster("werewolf").key == "werewolf-human"
    assert {key for name, key in _CALLED if name == "Wolf"} == {"wolf"}


def test_nobody_is_told_before_it_changes():
    turn = fight("werewolf-wolf")
    turn.spawn_enemy("werewolf-wolf")
    wolf = foe(turn)
    assert wolf.name.startswith("Wolf") and wolf.id.startswith("wolf-")
    assert "were" not in log(turn).lower()
    assert "passes for a plain wolf" in state_json(turn)
    wolf.hp -= 5
    turn._enemies_acted.clear()
    turn.enemy_attack(wolf.id, "c1")
    assert wolf.monster == "werewolf-hybrid" and wolf.name.startswith("Werewolf")
    assert "half beast, a werewolf" in log(turn) and "passes for" not in state_json(turn) or (
        foe(turn, 1).monster == "werewolf-wolf")


def test_killed_as_an_animal_it_turns_human():
    turn = fight("werewolf-wolf", "goblin")
    turn._hurt_enemy(foe(turn), 500, "fire")
    assert turn.state.loot.remains[-1].monster == "werewolf-human"


# --- heroes with the curse --------------------------------------------------------------

def cursed(kind="werewolf", *enemies, hp=10, dc=12, allies=0, **kwargs):
    turn = context(hero(**kwargs))
    for number in range(allies):
        turn.state.characters[f"c{number + 2}"] = hero(character_id=f"c{number + 2}")
    for enemy in enemies or ("ogre",):
        turn.spawn_enemy(enemy)
    combat.sync(turn)
    turn.state.encounter.afflictions = [Affliction(
        target_id="c1", harm="curse", name=f"{kind} lycanthropy", dc=dc, lasts="cured")]
    turn.actor.max_hp, turn.actor.hp = 40, hp
    turn.actor.effects = {}
    return again(turn)


def change(turn, roll=20, fallback=10):
    turn.rng = ScriptedRng(roll, fallback=fallback)
    turn.resolve_intent(Intent(type="change"))
    return turn


def test_the_shape_brings_claws_armor_strength_and_a_hide():
    turn = cursed()
    before = turn.armor_class(turn.actor)
    assert beast_view(turn.state, turn.actor) == {
        "beast": {"kind": "werewolf", "changed": False, "ready": True}}
    change(turn)
    assert turn.action_used and "changes shape" in log(turn)
    assert turn.armor_class(turn.actor) == before + 1
    strike = blow(turn.actor, None)
    assert (strike.name, strike.dice, strike.kind) == ("Claws", "2d4", "slashing")
    assert turn.harm(turn.actor, [(8, "slashing")])[1] == 4
    assert turn.harm(turn.actor, [(4, "slashing")], magical=True)[1] == 4
    assert turn.harm(turn.actor, [(1, "fire")])[1] == 1
    assert beast_view(turn.state, turn.actor)["beast"]["changed"]
    again(turn, fallback=12).attack(foe(turn).id, "unarmed")
    assert log(turn).count("with Claws") == 2


@pytest.mark.parametrize("kind", sorted(BEASTS))
def test_every_kind_has_its_own_shape(kind):
    turn = change(cursed(kind))
    beast, strike = BEASTS[kind], blow(turn.actor, None)
    assert strike.name == beast.attack and strike.dice == beast.dice
    assert turn.actor.abilities["str"] >= 8 and turn.state.spells[0].choice == kind
    hybrid = next(m for m in srd.load("Monsters") if m["index"] == f"{kind}-hybrid")
    text = next(a["desc"] for a in hybrid["actions"] if a["name"].startswith(
        beast.attack.rstrip("s")))
    assert f"({beast.dice} + " in text and f"{beast.kind} damage" in text


def test_it_is_refused_when_there_is_no_reason_for_it():
    for turn, why in (
        (cursed(hp=20), "below half"), (change(cursed()), "already"),
    ):
        with pytest.raises(RuleError, match=why):
            again(turn).change_form()
    turn = cursed()
    turn.state.encounter.afflictions = []
    with pytest.raises(RuleError, match="no lycanthrope"):
        turn.change_form()
    turn = cursed()
    turn.state.encounter.enemies = []
    with pytest.raises(RuleError, match="only in a fight"):
        turn.change_form()


def test_it_ends_with_the_fight_and_with_the_curse():
    turn = change(cursed())
    turn.end_encounter("over")
    assert not turn.state.spells and "beast" not in turn.actor.effects
    turn = change(cursed())
    turn.cure(turn.actor, "curse")
    assert not any(s.spell == SHAPE for s in turn.state.spells)


def wild(target, **kwargs):
    """The save failed; on the next turn the beast picks by the die: foes, friends, pets."""
    turn = change(cursed(hp=18, **kwargs), roll=1)
    assert turn.actor.effects["wild"]
    turn.log.clear()
    turn.rng = ScriptedRng(target, fallback=15)
    return turn


def test_the_beast_may_turn_on_a_friend():
    turn = wild(2, allies=1)
    friend = turn.state.characters["c2"]
    before = friend.hp
    assert turn.run_wild(turn.actor)
    assert "lashes out at" in log(turn) and "with Claws" in log(turn)
    assert friend.hp < before and "wild" not in turn.actor.effects
    assert not turn.run_wild(turn.actor)


def test_or_on_the_enemy():
    turn = wild(1, allies=1)
    ogre = foe(turn)
    turn.run_wild(turn.actor)
    assert ogre.hp < ogre.max_hp and turn.actor_id == "c1"


def test_the_turn_is_lost_to_the_beast_in_the_fight():
    turn = cursed(allies=1, hp=39)
    turn.actor.max_hp = 200
    change(turn, roll=1, fallback=1)
    for _ in range(4):
        again(turn, fallback=1)
        combat.end_turn(turn)
        if "lashes out" in log(turn):
            break
    assert "lashes out" in log(turn)
    assert combat.active_id(turn) != "c1"


# --- a night hag ------------------------------------------------------------------------

def haunted(size=1, nights=3, **kwargs):
    turn = context(hero(**kwargs))
    for number in range(1, size):
        turn.state.characters[f"c{number + 1}"] = hero(character_id=f"c{number + 1}")
    for character in turn.state.characters.values():
        character.race, character.max_hp, character.hp = "human", 40, 15
    turn.state.encounter.haunter, turn.state.encounter.haunted = "night-hag", nights
    return turn


def sleep(turn, *rolls, kind="long"):
    turn.log.clear()
    turn.rng = ScriptedRng(*rolls, fallback=4 if not rolls else 5)
    proposal = RestProposal(kind=kind, proposed_by="c1", plans={})
    assert resolve_night(turn, proposal)
    return turn


def test_only_a_night_hag_haunts():
    assert {k: m.haunts for k, m in MONSTERS.items() if m.haunts} == {"night-hag": "1d10"}


def test_running_from_a_hag_is_remembered_and_killing_her_ends_it():
    turn = fight("night-hag", level=5)
    turn.rng = ScriptedRng(fallback=20)
    resolve_departure(turn, RestProposal(kind="flee", proposed_by="c1", plans={}))
    state = turn.state.encounter
    assert not turn.living_enemies() and (state.haunter, state.haunted) == ("night-hag", 3)
    turn.spawn_enemy("night-hag")
    turn._hurt_enemy(turn.living_enemies()[0], 500, "fire")
    assert state.haunted == 0


def test_her_victim_gets_nothing_from_the_rest_and_loses_life():
    turn = sleep(haunted())
    victim = turn.actor
    assert "nightmares" in log(turn)
    assert victim.hp <= 15 and victim.max_hp == 36 and turn.state.encounter.haunted == 2


def test_others_sleep_well_beside_the_victim():
    turn = sleep(haunted(size=2), 20, 20, 20, 1)
    first, second = turn.state.characters.values()
    assert first.max_hp == 35 and first.hp == 15 and second.hp == second.max_hp == 40


def test_the_first_quiet_night_heals_it():
    turn = haunted(nights=1)
    sleep(turn)
    assert turn.actor.max_hp == 36
    sleep(turn)
    assert turn.actor.max_hp == turn.actor.hp == 40 and "nightmares" not in log(turn)


def test_protection_elves_and_short_rests():
    turn = haunted()
    turn.state.spells = [ActiveSpell(spell="protection_from_evil", caster_id="c1",
                                     targets=["c1"])]
    sleep(turn)
    assert "cannot touch them" in log(turn) and turn.actor.hp == 40
    elf = haunted()
    elf.actor.race = "elf"
    sleep(elf)
    assert elf.actor.hp == 40 and elf.state.encounter.haunted == 2
    turn = sleep(haunted(), kind="short")
    assert turn.state.encounter.haunted == 3 and "nightmares" not in log(turn)


def test_old_saves_are_not_haunted():
    assert GameState.model_validate({"characters": {}}).encounter.haunted == 0


def test_a_lone_hero_gets_the_turn_after_the_beasts():
    turn = cursed("werewolf", "ogre")
    turn.actor.hp = turn.actor.max_hp = 200
    turn.actor.hp = 90
    change(turn, roll=1, fallback=10)
    combat.end_turn(turn)
    assert "lashes out" in log(turn)
    assert turn.state.encounter.active_id == "c1" and turn.living_enemies()
