"""Creatures that slip out of sight, turn invisible or pass for an object."""

import pytest

from app.game import abilities, combat, companions, prose
from app.game.dm import execute_tool
from app.game.engine import GameState, Intent
from app.game.hiding import TRIED
from app.game.prompt_state import state_json
from app.game.state import ActiveSpell
from app.llm.base import ToolCall
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from app.rules.hiding import read_hiding
from tests.conftest import ScriptedRng
from tests.test_ambush import party, told
from tests.test_human_dm import _tool, client, fake, table  # noqa: F401
from tests.test_talents import fighting, foe


def fight(*enemies, allies=1, class_name="fighter", **kwargs):
    """A fight under way; every later die shows what the test says."""
    turn = fighting(class_name, enemies=enemies or ("goblin",), allies=allies, **kwargs)
    turn.state.encounter.round = 3
    for enemy in turn.state.encounter.enemies:
        enemy.spent, enemy.hidden, enemy.invisible = [], 0, False
    for character in turn.state.characters.values():  # see test_openings.py
        character.reactions = {"opportunity": "off"}
    turn.log.clear()
    turn.outcomes.clear()
    return turn


def acts(turn, *rolls, number=0, fallback=3):
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    turn._enemies_acted.clear()
    turn.enemy_turn(foe(turn, number).id, "c1")
    return foe(turn, number)


def hidden(turn, number=0, total=15, invisible=False):
    foe(turn, number).hidden, foe(turn, number).invisible = total, invisible
    return foe(turn, number)


def dice(turn, *rolls, fallback=10):
    turn.rng, turn.action_used = ScriptedRng(*rolls, fallback=fallback), False


# --- what the data says -----------------------------------------------------------

def test_who_hides_and_who_vanishes():
    slips = {key for key, m in MONSTERS.items() if m.hiding.slips}
    assert slips == {"goblin", "shadow", "spy"}
    vanishes = {key for key, m in MONSTERS.items() if m.hiding.vanishes}
    assert vanishes == {"imp", "quasit", "sprite", "will-o-wisp", "green-hag", "duergar",
                        "invisible-stalker"}
    assert [key for key, m in MONSTERS.items() if m.hiding.unseen] == ["invisible-stalker"]
    assert MONSTERS["shadow"].hiding.stealth == 6


def test_what_creatures_are_taken_for():
    poses = {key: m.hiding.poses for key, m in MONSTERS.items() if m.hiding.poses}
    assert poses["gargoyle"] == "an inanimate statue"
    assert poses["darkmantle"] == poses["roper"].replace("normal ", "") == "a cave formation"
    assert {"animated-armor", "flying-sword", "mimic", "gray-ooze", "ice-mephit"} <= set(poses)
    assert [(k, m.hiding.spot) for k, m in MONSTERS.items() if m.hiding.spot] == [
        ("gelatinous-cube", 15)]


def test_other_wording_gives_nothing():
    record = {"special_abilities": [{"name": "Shy", "desc": "It would rather hide."}]}
    assert read_hiding(record) == read_hiding({})


# --- slipping away ----------------------------------------------------------------

def test_a_goblin_slips_away_after_its_attack():
    turn = fight("goblin")
    goblin = acts(turn, 2, 15)  # a miss, then stealth
    assert goblin.hidden == 21 and turn.in_sight() == []
    assert "slips away: stealth" in turn.log[-1] and turn.outcomes[-1] == "failed"
    assert prose.tell(turn.log[-1:]) == "Goblin 1 slips away, out of sight."


def test_a_watchful_party_keeps_it_in_sight():
    turn = fight("goblin")
    turn.state.characters["c2"].abilities["wis"] = 30
    goblin = acts(turn, 2, 5)
    assert not goblin.hidden and goblin.spent == [TRIED]
    assert "passive perception 20 (Ally 1), noticed and still there" in turn.log[-1]
    assert turn.outcomes[-1] == "passed"
    assert prose.tell(turn.log[-1:]) == "Goblin 1 tries to slip away, but is noticed."
    acts(turn, 2, 20)
    assert not goblin.hidden  # it tried already


def test_a_companion_keeps_watch_but_the_blind_do_not():
    turn = fight("goblin")
    companions.add_ally(turn, "c1", "panther", "Shade")  # passive perception 14
    acts(turn, 2, 6)
    assert "14 (Shade)" in turn.log[-1]
    dark = fight("goblin")
    for character in dark.state.characters.values():
        character.set_condition("blinded", True)
    assert acts(dark, 2, 2, 2, fallback=1).hidden  # nobody is able to watch


def test_half_of_them_at_most_are_out_of_sight():
    turn = fight("goblin", "goblin", "goblin", "goblin", "goblin")
    for number in range(5):
        acts(turn, 2, 20, number=number)
    assert [bool(e.hidden) for e in turn.living_enemies()] == [True, True, False, False, False]


def test_one_against_one_it_stays():
    turn = fight("goblin", allies=0)
    assert not acts(turn, 2, 20).hidden
    two = fight("goblin", "goblin", allies=0)
    assert acts(two, 2, 20).hidden


@pytest.mark.parametrize("spell", ["faerie_fire", "entangle", "hold_person"])
def test_spells_that_hold_or_outline_it_prevent_that(spell):
    turn = fight("goblin")
    turn.state.spells = [ActiveSpell(spell=spell, caster_id="c1", targets=["goblin-1"], dc=30)]
    assert not acts(turn, 2, 20).hidden


def test_others_never_hide():
    turn = fight("orc")
    assert not acts(turn, 2, 20, 20).hidden and not told(turn, "stealth")


def test_its_next_attack_has_advantage_and_shows_it():
    turn = fight("goblin")
    goblin = hidden(turn)
    goblin.spent = [TRIED]
    acts(turn, 2, 19, fallback=1)  # the better of two dice
    assert "hit" in turn.log[0] and told(turn, "in sight again")
    assert not goblin.hidden


def test_only_the_first_of_several_attacks_has_it():
    turn = fight("spy")
    spy = hidden(turn)
    spy.spent = [TRIED]
    acts(turn, 2, 19, 2, 19, fallback=1)
    attacks = told(turn, "Spy 1 attacks")
    assert len(attacks) == 2 and "hit" in attacks[0] and "miss" in attacks[1]


# --- out of reach -----------------------------------------------------------------

def test_no_attack_reaches_it():
    turn = fight("goblin")
    hidden(turn)
    with pytest.raises(RuleError, match="out of sight"):
        turn.attack("goblin-1", None)
    assert not turn.action_used


def test_no_spell_reaches_it():
    turn = fight("goblin", class_name="wizard")
    hidden(turn)
    slots = {k: p.used for k, p in turn.actor.spell_slots.items()}
    turn.actor.spells = ["fire_bolt", "magic_missile", "fireball", "sleep", "slow"]
    for spell, target in (("fire_bolt", "goblin-1"), ("magic_missile", "goblin-1"),
                          ("fireball", None), ("sleep", None), ("slow", None)):
        with pytest.raises(RuleError, match="sight"):
            turn.cast(spell, 0, target)
    assert slots == {k: p.used for k, p in turn.actor.spell_slots.items()}


def test_an_area_spell_catches_only_those_in_sight():
    turn = fight("goblin", "goblin", class_name="wizard")
    turn.actor.spells = ["fireball"]
    lurking = hidden(turn)
    dice(turn, fallback=4)
    turn.cast("fireball", 0, None)
    assert lurking.hp == lurking.max_hp and foe(turn, 1).hp == 0


def test_no_companion_reaches_it():
    turn = fight("goblin", "goblin")
    hidden(turn)
    companions.add_ally(turn, "c1", "wolf", "Fang")
    wolf = turn.state.companions[0]
    with pytest.raises(RuleError, match="in sight"):
        companions.command(turn.state, wolf.id, "attack", "goblin-1")
    companions.command(turn.state, wolf.id, "attack", "goblin-2")
    turn.log.clear()
    hidden(turn, 1)  # it hides after the order was given
    companions.take_turn(turn, "c1")
    assert not turn.log


def test_no_holy_symbol_reaches_it():
    turn = fight("shadow", class_name="cleric")
    hidden(turn)
    with pytest.raises(RuleError, match="no undead to turn"):
        abilities.use(turn, "turn_undead")


def test_the_ai_cannot_harm_it_but_a_human_dungeon_master_can():
    turn = fight("goblin")
    goblin = hidden(turn)
    call = ToolCall("1", "damage_enemy", {"enemy_id": "goblin-1", "dice": "1d4"})
    assert execute_tool(turn, call).is_error and goblin.hp == goblin.max_hp
    turn.human_dm = True
    assert not execute_tool(turn, call).is_error
    assert foe(turn).hp < foe(turn).max_hp


# --- finding it -------------------------------------------------------------------

def test_a_search_finds_it_for_everybody():
    turn = fight("goblin", "goblin", "goblin")
    hidden(turn, 0, total=12)
    hidden(turn, 1, total=25)
    dice(turn, 15)
    turn.resolve_intent(Intent(type="check", skill="perception"))
    assert [e.hidden for e in turn.living_enemies()] == [0, 25, 0]
    assert turn.log[-1].endswith("finds Goblin 1") and turn.action_used
    turn.actor_id, turn.action_used = "c2", False
    turn.attack("goblin-1", None)


def test_a_tie_changes_nothing():
    turn = fight("goblin")
    total = 10 + turn.actor.skill_modifier("perception")
    for needed, found in ((total, False), (total - 1, True)):
        goblin = hidden(turn, total=needed)
        dice(turn, 10)
        turn.resolve_intent(Intent(type="check", skill="perception"))
        assert (goblin.hidden == 0) is found
        assert ("finds nobody" in turn.log[-1]) is not found


def test_the_ais_check_searches_as_well():
    turn = fight("goblin")
    goblin = hidden(turn, total=12)
    turn.rng = ScriptedRng(19)
    turn.ability_check("c1", "investigation", 10, "none", False)
    assert not goblin.hidden


def test_other_checks_find_nobody():
    turn = fight("goblin")
    goblin = hidden(turn, total=2)
    dice(turn, 20)
    turn.resolve_intent(Intent(type="check", skill="arcana"))
    assert goblin.hidden and not told(turn, "finds")
    calm = party(20)
    calm.resolve_intent(Intent(type="check", skill="perception"))
    assert not told(calm, "finds")


# --- invisible --------------------------------------------------------------------

def test_a_wounded_imp_spends_its_turn_on_vanishing():
    turn = fight("imp")
    imp = foe(turn)
    acts(turn, 2, 2)
    assert not imp.invisible  # unhurt, it fights
    imp.hp = 4
    turn.log.clear()
    acts(turn, 18)
    assert imp.invisible and imp.hidden and not told(turn, "attacks")
    acts(turn, 2, 19, fallback=1)
    assert not imp.invisible and "hit" in told(turn, "attacks")[0]
    imp.hp = 4
    acts(turn, 2, 2)
    assert not imp.invisible  # once in a fight


def test_noticed_or_found_it_is_still_hard_to_hit():
    turn = fight("imp")
    imp = foe(turn)
    imp.hp = 4
    acts(turn, 1)
    assert imp.invisible and not imp.hidden and "noticed" in turn.log[-1]
    assert turn.attack_mode("imp-1", turn.actor) == "disadvantage"
    hidden(turn, total=5, invisible=True)
    dice(turn, 20)
    turn.resolve_intent(Intent(type="check", skill="perception"))
    assert "though it stays invisible" in turn.log[-1]
    assert turn.attack_mode("imp-1", turn.actor) == "disadvantage"


def test_faerie_fire_undoes_invisibility():
    turn = fight("imp")
    hidden(turn, total=0, invisible=True)
    turn.state.spells = [ActiveSpell(spell="faerie_fire", caster_id="c1", targets=["imp-1"])]
    assert turn.attack_mode("imp-1", turn.actor) == "advantage"
    assert turn.enemy_attack_mode(foe(turn), "c1") == "none"


def test_an_invisible_stalker_comes_unseen():
    turn = fight("ogre")
    turn.human_dm = True
    turn.spawn_enemy("invisible-stalker")
    stalker = foe(turn, 1)
    assert stalker.invisible and not stalker.hidden
    assert turn.attack_mode(stalker.id, turn.actor) == "disadvantage"
    turn.show(stalker)
    assert turn.attack_mode(stalker.id, turn.actor) == "none"


# --- objects ----------------------------------------------------------------------

def test_a_statue_surprises_everybody_without_a_roll():
    turn = party(size=4)
    turn.state.characters["c2"].abilities["wis"] = 30
    turn.state.characters["c3"].hp = turn.state.characters["c4"].hp = 0
    line = turn.bring_in("gargoyle")
    assert "An ambush by Gargoyle 1, taken for an inanimate statue: H1, H2 taken by" in line
    assert turn.state.encounter.surprised == ["c1", "c2"]
    assert prose.tell(told(turn, "ambush")) == (
        "An ambush by Gargoyle 1, taken for an inanimate statue: H1, H2 taken by surprise.")


def test_a_sharp_eye_notices_the_cube():
    turn = party(size=4)
    turn.state.characters["c2"].abilities["wis"] = 30
    assert "H1, H3, H4 taken by surprise" in turn.bring_in("gelatinous-cube")
    assert turn.state.encounter.surprised == ["c1", "c3", "c4"]
    assert "15" not in prose.tell(told(turn, "ambush"))


def test_it_surprises_nobody_who_knew_or_sneaks():
    warned = party(size=4)
    warned.lately = "One of the gargoyles blinks."
    assert "ambush" not in warned.bring_in("gargoyle")
    eager = party(size=4)
    eager.looks_for_trouble = True
    assert "ambush" not in eager.bring_in("gargoyle")
    quiet = party(size=4)
    quiet.state.encounter.stealth = {"c1": 1}
    assert "ambush" not in quiet.bring_in("gargoyle")


def test_a_human_dungeon_master_decides_about_statues():
    for waits in (False, True):
        turn = party()
        turn.human_dm, turn.lying_in_wait = True, waits
        turn.looks_for_trouble = True
        assert ("taken for" in turn.bring_in("gargoyle")) is waits


# --- around it --------------------------------------------------------------------

def test_a_fight_goes_on_while_everybody_hides():
    turn = fight("goblin")
    hidden(turn).spent = [TRIED]
    turn.end_if_won()
    assert turn.state.encounter.enemies and combat.active_id(turn)
    for _ in range(3):  # the goblin attacks in its turn, and is there again
        dice(turn)
        turn.resolve_intent(Intent(type="pass"))
        combat.end_turn(turn)
        turn.actor_id = combat.active_id(turn)
        if not foe(turn).hidden:
            break
    assert not foe(turn).hidden


def test_the_model_learns_that_it_hides_but_no_number():
    turn = fight("goblin", "imp")
    hidden(turn, total=23)
    hidden(turn, 1, total=0, invisible=True)
    told_state = state_json(turn)
    assert '"out_of_sight":true' in told_state and '"invisible":true' in told_state
    assert "23" not in told_state and '"hidden"' not in told_state


def test_saved_fights_go_on():
    turn = fight("goblin")
    saved = turn.state.model_dump()
    for enemy in saved["encounter"]["enemies"]:
        del enemy["hidden"], enemy["invisible"]
    assert GameState.model_validate(saved).encounter.enemies[0].hidden == 0


def test_every_seat_is_told(table):
    host, dm = table
    _tool(dm, "spawn_enemy", monster="invisible-stalker")
    seen = host.state()["encounter"]["enemies"][0]
    assert seen["invisible"] is True and seen["out_of_sight"] is False
