"""What magic weapons do besides damage: toppling, destroying, bleeding, stealing and slaying."""

import pytest

from app.game import combat
from app.game.deeds import mend
from app.game.state import Enemy
from app.rules import gear, srd
from app.rules.character import RuleError
from app.rules.items import MAGIC_ITEMS
from app.rules.light import has_light
from tests.conftest import ScriptedRng
from tests.test_game import client, fake, host_game  # noqa: F401  (fixture)
from tests.test_gear import carry
from tests.test_magic import log
from tests.test_possession import foe, haunted, takes
from tests.test_wearing import ready


def hits(weapon, *rolls, enemy="ogre", hp=200, charges=0, fallback=3, class_name="fighter"):
    """One strike with this weapon on a creature with so many hit points."""
    turn = ready(weapon, enemies=(enemy,), class_name=class_name, level=1)
    target = foe(turn)
    target.hp = target.max_hp = hp
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    turn.attack(target.id, weapon, charges=charges)
    return turn, target


def test_the_deeds_follow_their_texts():
    for name, power in gear.POWERS.items():
        if power.deed:
            text = " ".join(srd.text(MAGIC_ITEMS[name]).lower().split())
            assert "dc 15" in text or power.deed == "steal", name
            assert gear.DEEDS[power.deed].split()[0]
    assert {p.deed for p in gear.POWERS.values()} - {""} == set(gear.DEEDS)


def test_giants_fall_and_others_do_not():
    turn, ogre = hits("Giant Slayer (Battleaxe)", 15, 3, 3, 3, 2)
    assert ogre.prone and "falls prone" in log(turn)
    turn, ogre = hits("Giant Slayer (Battleaxe)", 15, 3, 3, 3, 19)
    assert not ogre.prone
    turn, goblin = hits("Giant Slayer (Battleaxe)", 15, 3, 3, 3, 2, enemy="goblin")
    assert not goblin.prone and "save" not in log(turn)


def test_the_mace_of_disruption_destroys_the_weak_undead():
    turn, zombie = hits("Mace of Disruption", 15, 3, 3, 3, 2, enemy="zombie", hp=30)
    assert zombie.hp == 0 and "is destroyed" in log(turn) and "XP" in log(turn)
    turn, zombie = hits("Mace of Disruption", 15, 3, 3, 3, 19, enemy="zombie", hp=30)
    assert zombie.hp > 0 and "is frightened" in log(turn)
    assert turn.enemy_attack_mode(zombie, "c1") == "disadvantage"
    turn.count_round("c1")
    assert turn.enemy_attack_mode(zombie, "c1") == "disadvantage"  # to the end of that turn
    turn.count_round("c1")
    assert turn.enemy_attack_mode(zombie, "c1") == "none"


def test_the_mace_leaves_the_strong_and_the_living_alone():
    for enemy, hp in (("zombie", 200), ("ogre", 30)):
        turn, target = hits("Mace of Disruption", 15, 3, 3, 3, 2, enemy=enemy, hp=hp)
        assert target.hp > 0 and "save" not in log(turn)


def test_wounds_bleed_until_a_save():
    turn, ogre = hits("Sword of Wounding (Longsword)", 15)
    assert ogre.wounds == 1
    lost = 200 - ogre.hp
    assert ogre.unhealing == lost
    turn.rng = ScriptedRng(4, 2)
    turn.start_enemy_turn(ogre)
    assert 200 - ogre.hp == lost + 4 and ogre.wounds == 1
    turn.rng = ScriptedRng(4, 19)
    turn.start_enemy_turn(ogre)
    assert ogre.wounds == 0 and ogre.unhealing == lost + 8
    assert "wounds close" in log(turn)


def test_one_wound_a_turn():
    turn = ready("Sword of Wounding (Longsword)", level=5)  # two strikes
    foe(turn).hp = foe(turn).max_hp = 200
    turn.rng = ScriptedRng(fallback=15)
    turn.attack(foe(turn).id, None)
    assert log(turn).count(", hit") + log(turn).count("critical hit") == 2
    assert foe(turn).wounds == 1


def test_what_the_sword_took_does_not_regenerate():
    turn, troll = hits("Sword of Wounding (Longsword)", 15, enemy="ogre", hp=84)
    troll.monster = "troll"
    troll.wounds = 0
    turn.start_enemy_turn(troll)
    assert troll.hp == 84 - troll.unhealing and "do not close" in log(turn)
    troll.hp -= 5  # another weapon
    turn.start_enemy_turn(troll)
    assert troll.hp == 84 - troll.unhealing


def test_mending_never_takes_hit_points_away():
    beast = Enemy(id="x", monster="ogre", name="X", armor_class=10, hp=30, max_hp=40, unhealing=20)
    assert mend(beast, 5) == 0 and beast.hp == 30


def test_a_creature_may_bleed_to_death():
    turn = ready("Sword of Wounding (Longsword)", enemies=("ogre", "goblin"))
    combat.sync(turn)
    ogre, goblin = turn.state.encounter.enemies
    ogre.hp, ogre.wounds = 1, 1
    goblin.hp, goblin.wounds = 1, 1
    for entry in turn.state.encounter.order:  # the hero acts first
        entry.initiative = 30 if entry.side == "party" else 5
    turn.state.encounter.order.sort(key=lambda e: -e.initiative)
    turn.state.encounter.current = 0
    hp = turn.actor.hp
    combat.end_turn(turn)
    assert not turn.living_enemies() and turn.actor.hp == hp


def test_life_stealing_needs_a_natural_20_and_a_soul():
    turn, ogre = hits("Sword of Life Stealing (Longsword)", 20, hp=200)
    assert turn.actor.temp_hp == 9 and "necrotic" not in log(turn).lower().split("save")[0]
    turn, _ = hits("Sword of Life Stealing (Longsword)", 15)
    assert turn.actor.temp_hp == 0
    turn, _ = hits("Sword of Life Stealing (Longsword)", 20, enemy="zombie")
    assert turn.actor.temp_hp == 0


def test_a_champion_steals_nothing_on_a_19():
    turn = ready("Sword of Life Stealing (Longsword)", level=3)
    turn.actor.subclass = "champion"
    foe(turn).hp = foe(turn).max_hp = 200
    turn.rng = ScriptedRng(19, fallback=3)
    turn.attack(foe(turn).id, None)
    assert "critical hit" in log(turn) and turn.actor.temp_hp == 0


def test_the_nine_lives_stealer():
    name = "Nine Lives Stealer (Longsword)"
    turn, ogre = hits(name, 20, 3, 3, 2, hp=99)
    sword = turn.actor.find_item(name)
    assert ogre.hp == 0 and "is slain" in log(turn) and sword.charges_used == 1
    for rolls, enemy, hp in (((20, 3, 3, 19), "ogre", 99), ((20, 3, 3, 2), "ogre", 150),
                             ((15, 3, 2), "ogre", 99), ((20, 3, 3, 2), "zombie", 99)):
        turn, target = hits(name, *rolls, enemy=enemy, hp=hp)
        assert target.hp > 0 and turn.actor.find_item(name).charges_used == 0


def test_an_empty_sword_slays_nobody_and_nobody_uses_it():
    name = "Nine Lives Stealer (Longsword)"
    turn = ready(name, level=1)
    sword = turn.actor.find_item(name)
    with pytest.raises(RuleError, match="by itself"):
        turn.use_item(name, None)
    turn.action_used = False
    sword.charges_used = sword.charges_max
    foe(turn).hp = foe(turn).max_hp = 99
    turn.rng = ScriptedRng(20, 3, 3, 2, fallback=3)
    turn.attack(foe(turn).id, None)
    assert foe(turn).hp > 0


def test_a_boar_does_not_shrug_off_being_slain():
    turn, boar = hits("Nine Lives Stealer (Longsword)", 20, 3, 3, 2, enemy="giant-boar", hp=40)
    assert boar.hp == 0 and "relentless" not in log(turn)


def test_withering_and_venom():
    turn, ogre = hits("Staff of Withering", 15, 3, 3, 3, 2, charges=1, class_name="cleric")
    assert "withered" in log(turn) and 200 - ogre.hp > 6
    low = ScriptedRng(18, 2)
    turn.rng = low
    assert turn.enemy_save(ogre, "con", 15)[0] is False  # the lower of two dice
    turn, ogre = hits("Staff of Withering", 15, 3, 3, 3, 19, charges=1, class_name="cleric")
    assert "is withered" not in log(turn) and "spends its magic" in log(turn)
    turn, ogre = hits("Dagger of Venom", 15, 3, 2, charges=1)
    assert "is poisoned" in log(turn)
    assert turn.enemy_attack_mode(ogre, "c1") == "disadvantage"
    turn, ogre = hits("Dagger of Venom", 15, 3, 19, charges=1)
    assert "is poisoned" not in log(turn)


def test_the_immune_are_not_poisoned():
    turn, zombie = hits("Dagger of Venom", 15, 3, 2, charges=1, enemy="zombie")
    assert "is poisoned" not in log(turn)


def test_a_friend_with_a_ghost_inside_is_no_undead():
    turn = haunted(allies=1)
    takes(turn)
    assert foe(turn).possesses == "c2"
    carry(turn.actor, "Mace of Disruption")
    turn.actor.put_on("Mace of Disruption")
    friend = turn.state.characters["c2"]
    friend.hp = 20
    turn.action_used = False
    turn.log.clear()
    turn.rng = ScriptedRng(19, fallback=2)
    turn.attack(foe(turn).id, "Mace of Disruption")
    assert friend.hp > 0 and "radiant" not in log(turn) and "save" not in log(turn)


def test_the_story_tells_it_without_numbers():
    from app.game import prose
    lines = []
    for weapon, rolls, enemy, hp in (
        ("Giant Slayer (Battleaxe)", (15, 3, 3, 3, 2), "ogre", 200),
        ("Mace of Disruption", (15, 3, 3, 3, 19), "zombie", 30),
        ("Sword of Life Stealing (Longsword)", (20,), "ogre", 200),
        ("Nine Lives Stealer (Longsword)", (20, 3, 3, 2), "ogre", 99),
        ("Sword of Wounding (Longsword)", (15,), "ogre", 200),
    ):
        turn, target = hits(weapon, *rolls, enemy=enemy, hp=hp)
        if target.wounds:
            turn.start_enemy_turn(target)
        lines += turn.log
    told = prose.tell([*lines, "Gray Bag of Tricks: d8 [7]"])
    for name in ("Ogre 1", "Zombie 1"):
        told = told.replace(name, "")
    assert not any(c.isdigit() for c in told) and "HP" not in told, told


def test_shining_weapons_give_light():
    turn = ready("Mace of Disruption", enemies=())
    turn.actor.spells = []
    assert has_light(turn.actor)


def test_the_page_knows_that_nobody_uses_the_sword(client):  # noqa: F811
    from app.game.repository import _carried
    turn = ready("Nine Lives Stealer (Longsword)", enemies=())
    shown = _carried(turn.actor, turn.actor.items[0])["charges"]
    assert shown["by_itself"] and not shown["on_hit"] and not shown["casts"]
