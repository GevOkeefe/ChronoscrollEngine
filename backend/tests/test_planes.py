"""Creatures that step into the Ethereal Plane, seeing the invisible, webs that are cut, and
missiles that are thrown back."""

import pytest

from app.game import prose
from app.game.engine import GameState, Intent
from app.game.hiding import TRIED
from app.game.prompt_state import state_json
from app.game.state import Affliction
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from tests.test_hiding import acts, dice, fight
from tests.test_talents import BOW, foe


# --- the Ethereal Plane -----------------------------------------------------------

def test_who_goes_there():
    assert {k for k, m in MONSTERS.items() if m.hiding.phases} == {"phase-spider"}
    assert {k for k, m in MONSTERS.items() if m.hiding.steps_out} == {
        "ghost", "night-hag", "nightmare", "succubus-incubus"}


def test_a_phase_spider_fades_after_its_attack_once_a_fight():
    turn = fight("phase-spider", allies=2)
    spider = acts(turn, 2)
    assert spider.ethereal and turn.in_sight() == [] and TRIED in spider.spent
    assert "fades into the Ethereal Plane" in turn.log[-1]
    with pytest.raises(RuleError, match="out of reach until it comes back"):
        turn.attack(spider.id, None)
    turn.search(turn.actor, 30)
    assert spider.ethereal  # no search reaches that far
    turn.log.clear()
    spider = acts(turn, 2)
    assert not (spider.ethereal or spider.hidden) and "is back from" in turn.log[0]
    assert "with advantage" not in " ".join(turn.log)


@pytest.mark.parametrize("allies", [0, 1])
def test_against_one_or_two_it_stays(allies):
    assert not acts(fight("phase-spider", allies=allies), 2).ethereal


@pytest.mark.parametrize("kind", ["ghost", "succubus-incubus", "nightmare", "night-hag"])
def test_the_badly_hurt_step_out(kind):
    turn = fight(kind, allies=1)
    foe(turn).spent = ["Horrifying Visage"]
    assert not turn.vanish(foe(turn))
    foe(turn).hp = foe(turn).max_hp // 2 - 1
    assert turn.vanish(foe(turn)) and foe(turn).ethereal
    assert '"on_the_ethereal_plane":true' in state_json(turn)
    turn.show(foe(turn))
    assert not turn.vanish(foe(turn))  # once in a fight


# --- seeing the invisible ---------------------------------------------------------

def sighted(*enemies, **kwargs):
    turn = fight(*(enemies or ("imp",)), class_name="wizard", allies=1, **kwargs)
    turn.actor.spells = ["see_invisibility", "fire_bolt"]
    return turn


def test_see_invisibility_points_them_out():
    turn = sighted()
    imp = foe(turn)
    imp.invisible, imp.hidden = True, 15
    dice(turn)
    turn.cast("see_invisibility", 2, None)
    assert not imp.hidden and imp.invisible and "invisible or not" in " ".join(turn.log)
    assert turn.attack_mode(imp.id, turn.actor) == "none"
    assert turn.enemy_attack_mode(imp, "c1") == "none"
    # The others only know where it is.
    ally = turn.state.characters["c2"]
    assert turn.attack_mode(imp.id, ally) == "disadvantage"
    assert turn.enemy_attack_mode(imp, "c2") == "advantage"


def test_turning_invisible_fools_nobody_then():
    turn = sighted()
    dice(turn)
    turn.cast("see_invisibility", 2, None)
    foe(turn).hp = 1
    assert turn.vanish(foe(turn))
    assert foe(turn).invisible and not foe(turn).hidden
    assert "still sees it" in turn.log[-1]


def test_it_does_not_reach_those_who_only_hide_or_left_this_plane():
    turn = sighted("goblin", "phase-spider")
    foe(turn, 0).hidden = 15
    foe(turn, 1).hidden, foe(turn, 1).ethereal = 1, True
    dice(turn)
    turn.cast("see_invisibility", 2, None)
    assert foe(turn, 0).hidden and foe(turn, 1).hidden


def test_a_lantern_of_revealing_serves_the_whole_party():
    turn = fight("imp", allies=1)
    foe(turn).invisible = True
    assert turn.attack_mode(foe(turn).id, turn.actor) == "disadvantage"
    turn.state.characters["c2"].add_item("Lantern of Revealing", 1, "gear", {})
    assert turn.attack_mode(foe(turn).id, turn.actor) == "none"
    turn.actor.set_condition("blinded", True)
    assert not turn.sees(turn.actor)


def test_a_gem_of_seeing_casts_it():
    turn = fight("imp", allies=1)
    turn.actor.add_item("Gem of Seeing", 1, "gear", {})
    gem = turn.actor.find_item("Gem of Seeing")
    gem.worn = True
    dice(turn)
    turn.use_item("Gem of Seeing", None)
    assert turn.under("c1", "sees") and turn.actor.find_item("Gem of Seeing").charges_left == 2


# --- webs -------------------------------------------------------------------------

def webbed(target="c2", weapons=("longsword",), class_name="fighter", clings=True):
    turn = fight("giant-spider", allies=1, class_name=class_name, weapons=weapons)
    turn.end_afflictions("fight")  # it may have thrown a web already
    turn.state.characters[target].set_condition("restrained", True)
    turn._keep(Affliction(
        target_id=target, source_id=foe(turn).id, source="Giant Spider",
        conditions=["restrained"], escape_dc=12, clings=clings))
    return turn


def cut(turn, *rolls, fallback=1, **intent):
    dice(turn, *rolls, fallback=fallback)
    turn.resolve_intent(Intent(type="cut", **intent))
    return turn.state.encounter.afflictions


def test_a_blade_frees_a_friend():
    turn = webbed()
    assert cut(turn, 15, 5, target_id="c2") == []
    assert turn.state.characters["c2"].conditions == [] and turn.action_used
    assert "vs AC 10" in " ".join(turn.log) and "is free of it" in turn.log[-1]
    story = prose.tell(turn.log)
    assert "AC" not in story and "The web comes apart" in story


def test_the_damage_adds_up():
    turn = webbed(weapons=("dagger",))
    turn.actor.abilities = {**turn.actor.abilities, "str": 10, "dex": 10}
    web = cut(turn, 15, 2, 2, target_id="c2")  # a fighter of level 5 strikes twice
    assert web[0].torn == 2 and "but it holds" in " ".join(turn.log)
    assert cut(turn, 15, 3, target_id="c2") == []


def test_cutting_oneself_loose_is_harder():
    turn = webbed("c1")
    assert cut(turn, 15, 2, 15, 3)  # the lower die counts
    assert turn.log[0].endswith("miss") and "15" in turn.log[0]


@pytest.mark.parametrize("weapon", ["mace", "unarmed"])
def test_blunt_things_do_nothing(weapon):
    turn = webbed(weapons=("mace",))
    with pytest.raises(RuleError, match="to a web"):
        cut(turn, target_id="c2", item=turn.actor.items[0].id if weapon == "mace" else weapon)
    assert not turn.action_used


def test_fire_burns_it():
    turn = webbed(class_name="wizard")
    turn.actor.spells = ["fire_bolt", "fireball", "ray_of_frost"]
    for spell, why in (("fireball", "cantrip"), ("ray_of_frost", "cantrip"), ("light", "know")):
        with pytest.raises(RuleError, match=why):
            cut(turn, target_id="c2", spell=spell)
    assert cut(turn, 15, 2, 1, target_id="c2", spell="fire_bolt") == []  # 3, doubled


def test_no_web_no_cutting():
    turn = webbed(clings=False)
    with pytest.raises(RuleError, match="No web"):
        cut(turn, target_id="c2")


def test_a_flame_tongue_burns_it_as_well():
    turn = webbed(weapons=())
    turn.actor.add_item("Flame Tongue (Longsword)", 1, "weapon", {
        "damage": "1d8", "ability": "str", "weapon": "longsword"})
    turn.actor.items[0].worn = True
    turn.actor.abilities = {**turn.actor.abilities, "str": 10}
    assert cut(turn, 15, 1, 1, 1, target_id="c2") == []  # 1 and twice 2


# --- missiles ---------------------------------------------------------------------

def monk(**changes):
    turn = fight("goblin", class_name="monk", weapons=(), level=5)
    turn.actor.reactions = {"throw_back": "auto" if changes.get("allowed", True) else "off"}
    return turn


def shot(turn, *rolls, attack=BOW):
    turn.log.clear()
    dice(turn, *rolls, fallback=1)
    turn.strike(foe(turn), attack, turn.actor, "none")


def test_a_monk_throws_a_missile_back():
    turn = monk()
    hp, ki = foe(turn).hp, turn.actor.resources_used.get("ki", 0)
    shot(turn, 15, 1, 10, 15, 3)
    assert foe(turn).hp < hp and turn.actor.resources_used["ki"] == ki + 1
    assert "catches the missile and throws it at" in " ".join(turn.log)
    story = prose.tell(turn.log)
    assert "AC" not in story and "throws it at" in story


def test_only_if_the_player_allows_it_and_has_ki():
    turn = monk(allowed=False)
    shot(turn, 15, 1, 10, 15, 3)
    assert "catches" not in " ".join(turn.log)
    turn = monk()
    turn.actor.resources_used = {"ki": 5}
    shot(turn, 15, 1, 10, 15, 3)
    assert "catches" not in " ".join(turn.log)


def test_what_is_not_stopped_is_not_caught():
    turn = monk()
    turn.actor.level = 3
    turn.actor.abilities = {**turn.actor.abilities, "dex": 10}
    shot(turn, 20, 8, 8, 1)
    assert turn.actor.hp < turn.actor.max_hp
    assert "catches" not in " ".join(turn.log)


def test_boulders_fly_on():
    from dataclasses import replace
    turn = monk()
    shot(turn, 15, 1, 10, 15, 3, attack=replace(BOW, name="Rock"))
    assert "catches" not in " ".join(turn.log)


def test_old_games_have_no_ethereal_creatures():
    state = fight("goblin").state.model_dump()
    del state["encounter"]["enemies"][0]["ethereal"]
    assert not GameState.model_validate(state).encounter.enemies[0].ethereal
