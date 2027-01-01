"""Creatures that shoot, throw and spin webs, and who of them stays back."""

import json

import pytest

from app.game import combat, prose
from app.game.archery import stays_back
from app.game.engine import GameState, Intent
from app.game.prompt_state import state_json
from app.game.state import ActiveSpell
from app.rules.data import MONSTERS
from app.rules.monsters import ALL_MONSTERS
from tests.test_curses import SHIELD
from tests.test_enemy_magic import acts, foe, why
from tests.test_enemy_magic import fight as melee
from tests.test_gear import carry
from tests.test_magic import again, log
from tests.test_talents import fighting

HIT, MISS = 19, 2


def fight(*enemies, **kwargs):
    """A fight that has only just begun: nobody is hand to hand."""
    return fresh(melee(*enemies, **kwargs))


def fresh(turn):
    for enemy in turn.state.encounter.enemies:
        enemy.engaged = enemy.opened = enemy.reacted = False
        enemy.spent = []
    turn.state.encounter.afflictions, turn.state.encounter.braved = [], []
    for character in turn.state.characters.values():
        character.conditions, character.hp = [], character.max_hp
    return turn


# --- the data ------------------------------------------------------------------------

@pytest.mark.parametrize(("key", "name", "count", "thrown"), [
    ("goblin", "Shortbow", 1, False), ("scout", "Longbow", 2, False),
    ("drider", "Longbow", 3, False), ("manticore", "Tail Spike", 3, False),
    ("medusa", "Longbow", 2, False), ("bandit-captain", "Dagger", 2, True),
    ("gladiator", "Spear", 2, True), ("orc", "Javelin", 1, True),
    ("veteran", "Heavy Crossbow", 1, False), ("hill-giant", "Rock", 1, False),
])
def test_a_volley_is_what_the_creatures_entry_says(key, name, count, thrown):
    shots = ALL_MONSTERS[key].shots
    assert [s.name for s in shots] == [name] * count
    assert all(s.ranged and not s.melee and s.thrown is thrown for s in shots)


def test_who_has_nothing_to_shoot_has_no_shots():
    for key in ("wolf", "zombie", "ogre-zombie", "giant-spider", "ghost"):
        assert key not in ALL_MONSTERS or ALL_MONSTERS[key].shots == ()
    assert sum(bool(m.shots) for m in ALL_MONSTERS.values()) >= 40


def test_a_hurled_flame_is_a_spell_and_not_a_missile():
    flame = ALL_MONSTERS["barbed-devil"].shots[0]
    assert flame.spell and not flame.ranged and flame.damage == (("3d6", "fire"),)


def test_webs():
    for key, to_hit, dc in (("giant-spider", 5, 12), ("ettercap", 4, 11)):
        web = ALL_MONSTERS[key].web
        assert (web.attack.to_hit, web.attack.rider.escape_dc, web.recharge) == (to_hit, dc, 5)


# --- who shoots ----------------------------------------------------------------------

def test_a_lone_goblin_shoots_once_and_closes_in():
    turn = acts(fight("goblin"), HIT, 3)
    assert "Goblin 1 attacks Ada from afar (Shortbow)" in log(turn) and turn.actor.hp == 55
    acts(turn, HIT, 3)
    assert "from afar" not in log(turn) and foe(turn).engaged
    acts(turn, HIT, 3)
    assert "from afar" not in log(turn)


def test_half_of_them_stay_back():
    turn = fight("goblin", "goblin", "goblin", "goblin", "goblin")
    for number in range(5):
        assert "from afar" in log(acts(turn, number=number))
    afar = ["from afar" in log(acts(turn, number=n)) for n in range(5)]
    assert afar == [True, True, False, False, False]
    foe(turn, 4).hp = foe(turn, 3).hp = foe(turn, 2).hp = 0  # two are left, so one may stay
    assert ["from afar" in log(acts(turn, number=n)) for n in range(2)] == [True, False]


def test_throwers_close_in_after_their_throw():
    turn = fight("orc", "orc", "orc", "orc")
    for number in range(4):
        assert "(Javelin)" in log(acts(turn, number=number))
    assert not any("from afar" in log(acts(turn, number=n)) for n in range(4))


def test_archers_shoot_while_brutes_close_in():
    turn = fight("ogre", "skeleton")
    acts(turn, number=0), acts(turn, number=1)
    assert "from afar" not in log(acts(turn, number=0))
    assert "from afar" in log(acts(turn, number=1))


def test_a_blow_draws_an_archer_into_the_melee():
    turn = fighting("fighter", "champion", 5, ("longsword", "longbow"),
                    enemies=("goblin", "goblin"))
    fresh(turn)
    for enemy in turn.state.encounter.enemies:
        enemy.hp = enemy.max_hp = 100
    sword, bow = (item.id for item in turn.actor.items)
    again(turn, MISS).attack(foe(turn).id, bow)
    assert stays_back(turn.state, foe(turn))
    again(turn, MISS).attack(foe(turn).id, sword)
    assert foe(turn).engaged and not stays_back(turn.state, foe(turn))
    assert stays_back(turn.state, foe(turn, 1))  # the other takes its place
    assert "from afar" not in log(acts(turn))


def test_a_scout_shoots_twice_but_once_when_slowed():
    turn = acts(fight("scout"), MISS, MISS)
    assert log(turn).count("from afar (Longbow)") == 2
    turn = fight("scout")
    turn.state.spells = [ActiveSpell(
        id="s", spell="slow", caster_id="c1", targets=[foe(turn).id], level=3, rounds=10)]
    assert log(acts(turn, MISS, MISS)).count("from afar") == 1


def test_saved_fights_go_on():
    """A fight from before creatures could shoot has none of the new fields."""
    turn = fight("goblin", "goblin")
    saved = json.loads(turn.state.model_dump_json())
    for enemy in saved["encounter"]["enemies"]:
        for field in ("opened", "engaged", "reacted", "spent", "large"):
            del enemy[field]
    del saved["encounter"]["braved"]
    turn.state = GameState.model_validate(saved)
    assert "from afar" in log(acts(turn))


# --- what stops or draws a missile ------------------------------------------------------

def test_a_monk_catches_a_goblins_arrow():
    turn = fighting("monk", "open_hand", 3, ("quarterstaff",), enemies=("goblin",))
    fresh(turn)
    acts(turn, HIT, 4, 9)
    assert "deflects the missile" in log(turn) and turn.actor.hp == 60


def test_the_cursed_shield_draws_a_goblins_arrow():
    turn = fight("goblin", allies=1)
    carry(turn.actor, SHIELD)
    turn.actor.put_on(turn.actor.items[-1].id)
    acts(turn, HIT, 4, target="c2")
    assert "turns in the air toward Ada" in log(turn)


def test_someone_on_the_ground_is_hard_to_shoot():
    turn = fight("goblin")
    turn.actor.conditions = ["prone"]
    assert "disadvantage" in log(acts(turn, HIT, HIT, 3))


# --- webs -----------------------------------------------------------------------------

def test_a_web_holds_even_when_the_spider_is_dead():
    turn = acts(fight("giant-spider"), HIT)
    assert "caught in the web" in log(turn) and turn.actor.conditions == ["restrained"]
    assert turn.actor.hp == 60 and why(turn)[0].clings
    acts(turn, HIT, 3, 20, 2, 2)
    assert "from afar" not in log(turn) and turn.actor.hp < 60  # now it bites
    turn.loosen()
    foe(turn).hp = 0
    turn.loosen()
    assert turn.actor.conditions == ["restrained"]


def test_strength_breaks_the_web():
    turn = acts(fight("giant-spider"), HIT)
    again(turn, 1).resolve_intent(Intent(type="escape"))
    assert turn.actor.conditions == ["restrained"] and "vs DC 12" in log(turn)
    again(turn, 20).resolve_intent(Intent(type="escape"))
    assert turn.actor.conditions == [] and why(turn) == [] and turn.action_used


def test_a_web_must_be_spun_anew():
    turn = acts(fight("giant-spider"), MISS)
    assert turn.actor.conditions == [] and foe(turn).spent == ["Web"]
    acts(turn, 4, HIT, 1, 20, 1, 1)
    assert "(Web)" not in log(turn)
    acts(turn, 5, HIT, HIT)  # at arm's length by now, so it throws at a disadvantage
    assert "(Web)" in log(turn) and turn.actor.conditions == ["restrained"]


def test_a_web_is_hard_to_throw_hand_to_hand():
    turn = fight("giant-spider")
    foe(turn).engaged = True
    assert "disadvantage" in log(acts(turn, HIT, MISS))


# --- telling --------------------------------------------------------------------------

def test_the_model_and_the_page_know_who_shoots():
    turn = fight("goblin", "goblin")
    enemies = json.loads(state_json(turn))["enemies"]
    assert [e.get("shoots") for e in enemies] == [True, None]
    assert not {"opened", "engaged", "reacted", "spent"} & set(enemies[0])


def test_the_story_has_no_numbers():
    told = prose.tell(["Giant Spider 1 attacks Ada from afar (Web): d20 [19] +5 = 24 vs AC 15, hit",
                       "Ada is caught in the web"])
    assert "24" not in told and "AC" not in told and "caught in a web" in told


def test_whole_rounds_run_by_themselves():
    turn = fight("goblin", "giant-spider", "orc", "mummy" if "mummy" in MONSTERS else "ogre")
    turn.actor.hp = turn.actor.max_hp = 1000
    for _ in range(12):
        again(turn, fallback=12)
        combat.end_turn(turn)
    assert turn.state.encounter.round > 3
