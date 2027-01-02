"""Shield, wards and the other spells that change what an attack does."""

from dataclasses import replace

import pytest

from app.game import combat, magic, prose
from app.game.engine import ActiveSpell, GameState
from app.rules import monsters
from app.rules.character import RuleError
from app.rules.data import MONSTERS
from tests.conftest import ScriptedRng, auto_choices
from tests.test_game import Seat, client, fake  # noqa: F401 (fixtures)
from tests.test_magic import active, again, caster, log
from tests.test_rules import item


def wizard(*spells, allies=0, enemies=("goblin",), class_name="wizard", level=5):
    """A caster in light clothes facing an enemy, with nothing random left over."""
    turn = caster(class_name, *spells, allies=allies, enemies=enemies, level=level)
    turn.actor.items = [item("dagger")]
    turn.actor.refit(turn.actor.lent_hp)
    return turn


def struck(turn, *rolls, target="c1", enemy="goblin-1", fallback=1):
    """The enemy attacks, with these dice."""
    turn._enemies_acted.clear()
    turn.log.clear()
    turn.rng = ScriptedRng(*rolls, fallback=fallback)
    turn.enemy_attack(enemy, target)
    return turn


def shielded(**kwargs):
    turn = wizard("shield", **kwargs)
    turn.actor.reactions = {**turn.actor.reactions, "shield": "auto"}
    return turn


def used(turn, level="1"):
    return turn.actor.spell_slots[level].used


# --- Shield ----------------------------------------------------------------------

def test_shield_turns_a_hit_into_a_miss_and_lasts_until_the_next_turn():
    turn = shielded()
    armor = turn.armor_class(turn.actor)
    just_enough = armor - 4  # a goblin has +4
    hp = turn.actor.hp
    struck(turn, just_enough)
    assert f"casts Shield (level 1 slot): AC {armor + 5}" in log(turn) and "miss" in turn.log[-1]
    assert turn.actor.hp == hp and used(turn) == 1 and active(turn) == ["shield"]
    struck(turn, just_enough)  # it still stands: no second casting
    assert "casts Shield" not in log(turn) and used(turn) == 1
    turn.count_round("c1")
    assert active(turn) == [] and turn.armor_class(turn.actor) == armor


@pytest.mark.parametrize("roll, why", [(20, "natural 20"), (2, "a miss anyway"), (19, "too high")])
def test_shield_is_not_wasted(roll, why):
    turn = shielded()
    turn.actor.armor_class = 12  # 19 + 4 hits even an armor class of 17
    struck(turn, roll)
    assert used(turn) == 0 and active(turn) == [], why


@pytest.mark.parametrize("change", ["switch", "slots", "stunned", "unknown"])
def test_shield_needs_the_switch_a_slot_and_a_clear_head(change):
    turn = shielded()
    actor = turn.actor
    if change == "switch":
        actor.reactions = {**actor.reactions, "shield": "off"}
    elif change == "slots":
        for pool in actor.spell_slots.values():
            pool.used = pool.max
    elif change == "stunned":
        actor.conditions = ["stunned"]
    else:
        actor.spells = [s for s in actor.spells if s != "shield"]
    struck(turn, turn.armor_class(actor) - 4)
    assert "casts Shield" not in log(turn) and "hit" in log(turn)


def test_shield_takes_the_next_slot_or_the_feats_free_casting():
    turn = shielded()
    turn.actor.spell_slots["1"].used = turn.actor.spell_slots["1"].max
    struck(turn, turn.armor_class(turn.actor) - 4)
    assert used(turn, "2") == 1
    turn = shielded()
    turn.actor.spells.remove("shield")
    turn.actor.feat_spells = ["shield"]
    struck(turn, turn.armor_class(turn.actor) - 4)
    assert turn.actor.feat_cast_used and used(turn) == 0


def test_casting_shield_gives_the_invisible_away_and_keeps_concentration():
    turn = shielded()
    turn.cast("invisibility", 2, "c1")
    struck(turn, turn.armor_class(turn.actor) - 4, turn.armor_class(turn.actor) - 4)
    assert active(turn) == ["shield"]
    turn = shielded()
    turn.cast("haste", 3, "c1")
    struck(turn, turn.armor_class(turn.actor) - 4)
    assert active(turn) == ["haste", "shield"]


def test_shield_is_never_an_action():
    turn = shielded()
    with pytest.raises(RuleError, match="reaction"):
        turn.cast("shield", 1, "c1")
    assert used(turn) == 0 and not turn.action_used


# --- wards -----------------------------------------------------------------------

def test_agathys_strikes_back_while_its_hit_points_last():
    turn = wizard("armor_of_agathys", enemies=("ogre",))
    turn.cast("armor_of_agathys", 2, None)
    assert (turn.actor.temp_hp, turn.actor.temp_from) == (10, "armor_of_agathys")
    ogre = turn.enemy("ogre-1")
    struck(turn, 19, 1, 1, enemy="ogre-1")  # 2d8+4: six damage
    assert turn.actor.temp_hp == 4 and ogre.hp == ogre.max_hp - 10
    struck(turn, 19, 1, 1, enemy="ogre-1")  # the blow that breaks it still freezes
    assert ogre.hp == ogre.max_hp - 20 and active(turn) == [] and turn.actor.temp_from == ""
    struck(turn, 19, 1, 1, enemy="ogre-1")
    assert ogre.hp == ogre.max_hp - 20


def test_agathys_is_not_cast_for_nothing():
    turn = wizard("armor_of_agathys")
    turn.actor.temp_hp = 20
    with pytest.raises(RuleError, match="temporary"):
        turn.cast("armor_of_agathys", 1, None)
    assert used(turn) == 0


def test_a_creature_can_fall_by_its_own_attack():
    turn = wizard("armor_of_agathys")
    turn.cast("armor_of_agathys", 2, None)
    turn.log.clear()
    turn.rng = ScriptedRng(19, 1)
    turn.state.encounter.current = next(
        i for i, e in enumerate(turn.state.encounter.order) if e.id == "c1")
    turn.actor.xp = 0
    combat.end_turn(turn)
    turn.end_if_won()
    assert "is defeated" in log(turn) and "encounter is over" in turn.log[-1]
    assert turn.actor.xp == MONSTERS["goblin"].xp and turn.state.encounter.enemies == []


def test_a_warding_bond_halves_and_shares():
    turn = wizard("warding_bond", allies=1, enemies=("ogre",))
    with pytest.raises(RuleError, match="another member"):
        turn.cast("warding_bond", 2, "c1")
    ally, before = turn.state.characters["c2"], turn.actor.hp
    armor, save = turn.armor_class(ally), ally.save_modifier("wis")
    turn.cast("warding_bond", 2, "c2")
    assert turn.armor_class(ally) == armor + 1
    assert turn.check(ally, "wis", save=True).total == 10 + save + 1
    ally.effects = {"raging": "yes"}  # two resistances still halve only once
    hp = ally.hp
    struck(turn, 19, 5, 5, enemy="ogre-1", target="c2")  # 14, halved
    assert hp - ally.hp == 7 and before - turn.actor.hp == 7
    assert "shares the pain" in log(turn)
    turn.actor.hp = 3
    struck(turn, 19, 5, 5, enemy="ogre-1", target="c2")
    assert turn.actor.hp == 0 and active(turn) == []


def test_two_bonds_do_not_feed_each_other():
    turn = wizard("warding_bond", allies=1, enemies=("ogre",))
    turn.cast("warding_bond", 2, "c2")
    # Not possible by casting (a new bond ends the old), but a save must never loop.
    turn.state.spells.append(ActiveSpell(spell="warding_bond", caster_id="c2", targets=["c1"]))
    hp = {k: c.hp for k, c in turn.state.characters.items()}
    struck(turn, 19, 5, 5, enemy="ogre-1", target="c2")
    assert [hp[k] - c.hp for k, c in turn.state.characters.items()] == [7, 7]
    again(turn).cast("warding_bond", 2, "c2")
    assert len(turn.state.spells) == 1


def test_images_take_blows_until_none_is_left():
    turn = wizard("mirror_image")
    turn.cast("mirror_image", 2, None)
    hp = turn.actor.hp
    for left, needed in ((2, 6), (1, 8), (0, 11)):
        struck(turn, needed, 19)
        assert f"{left} left" in log(turn)
        assert magic.view(turn.state)[0]["left"] == left if left else active(turn) == []
    assert turn.actor.hp == hp
    turn.state.spells = []
    again(turn).cast("mirror_image", 2, None)
    struck(turn, 5, 19, 1)  # the image was not chosen
    assert turn.actor.hp < hp and turn.state.spells[0].power == 3


def test_the_blind_are_not_fooled_by_images():
    turn = wizard("mirror_image")
    turn.cast("mirror_image", 2, None)
    turn.state.spells.append(
        ActiveSpell(spell="blindness_deafness", caster_id="c1", targets=["goblin-1"]))
    struck(turn, 19, 19, 1)
    assert "Mirror Image" not in log(turn)


def test_sanctuary_sends_attackers_elsewhere():
    turn = wizard("sanctuary", allies=1)
    turn.cast("sanctuary", 1, "c1")
    assert turn.state.encounter.bonus_used
    struck(turn, 1, 19, 1)  # the save fails; the only other target is struck
    assert "turns away from Ada" in log(turn)
    ally = turn.state.characters["c2"]
    assert ally.hp < ally.max_hp and turn.actor.hp == turn.actor.max_hp
    ally.hp = 0
    struck(turn, 1)
    assert "nobody else to attack" in log(turn)
    struck(turn, 20, 19, 1)  # a good save: it attacks after all
    assert turn.actor.hp < turn.actor.max_hp


@pytest.mark.parametrize("act, ends", [
    (lambda t: t.attack("goblin-1", "dagger"), True),
    (lambda t: t.cast("fire_bolt", 0, "goblin-1"), True),
    (lambda t: t.cast("light", 0, None), False),
])
def test_sanctuary_ends_with_an_attack_or_a_harmful_spell(act, ends):
    turn = wizard("sanctuary")
    turn.cast("sanctuary", 1, "c1")
    act(again(turn))
    assert active(turn) == ([] if ends else ["sanctuary"])


# --- the party -------------------------------------------------------------------

def test_heroism_gives_temporary_hit_points_every_turn_and_takes_them_back():
    turn = wizard("heroism", class_name="bard")
    turn.actor.abilities["cha"] = 16
    actor, bonus = turn.actor, turn.actor.modifier("cha")
    actor.conditions = ["frightened"]
    turn.cast("heroism", 1, "c1")
    assert actor.conditions == [] and actor.temp_hp == 0
    with pytest.raises(RuleError, match="Heroism"):
        turn.set_condition("c1", "frightened", True)
    turn.start_turn(actor)
    assert actor.temp_hp == bonus > 0
    actor.take_damage(1)
    turn.start_turn(actor)
    assert actor.temp_hp == bonus
    turn.stop_concentrating()
    assert (actor.temp_hp, actor.temp_from) == (0, "")


def test_heroism_leaves_other_temporary_hit_points_alone():
    turn = wizard("heroism", class_name="bard")
    turn.actor.abilities["cha"] = 16
    turn.cast("heroism", 1, "c1")
    turn.actor.gain_temp_hp(15)
    turn.start_turn(turn.actor)
    turn.stop_concentrating()
    assert turn.actor.temp_hp == 15


def test_resistance_helps_one_save():
    turn = wizard("resistance")
    turn.cast("resistance", 0, "c1")
    turn.rng = ScriptedRng(10, 3)
    assert "+ 3 resistance" in turn.check(turn.actor, "dex", save=True).breakdown
    assert active(turn) == []
    again(turn).cast("resistance", 0, "c1")
    turn.log.clear()
    turn.rng = ScriptedRng(1, 1)  # it is spent on the very save for concentration
    turn.test_concentration(turn.actor, 5)
    assert "failure" in log(turn) and active(turn) == [] and "Resistance ends" not in log(turn)


def test_beacon_of_hope_makes_the_most_of_healing():
    turn = wizard("beacon_of_hope", "cure_wounds", class_name="cleric", allies=1)
    turn.cast("beacon_of_hope", 3, None)
    assert turn.state.spells[0].targets == ["c1", "c2"]
    turn.actor.max_hp, turn.actor.hp = 90, 1
    again(turn, fallback=1).cast("cure_wounds", 1, "c1")
    assert turn.actor.hp == 1 + 16 + turn.actor.modifier("wis")
    turn.actor.hp = 0
    turn.rng = ScriptedRng(3, 15)  # with advantage the better die counts
    turn.record_death_save(turn.actor)
    assert turn.actor.death_successes == 1
    turn.rng = ScriptedRng(3, 15)
    assert "15" in turn.check(turn.actor, "wis", save=True).breakdown


def test_true_strike_helps_one_attack():
    turn = wizard("true_strike")
    turn.cast("true_strike", 0, None)
    turn.count_round("c1")
    assert active(turn) == ["true_strike"]
    again(turn, 2, 17, 1)
    turn.attack("goblin-1", "dagger")
    assert "hit" in log(turn) and active(turn) == []
    turn.state.encounter.enemies[0].hp = 7
    again(turn).cast("true_strike", 0, None)
    turn.count_round("c1")
    turn.count_round("c1")
    assert active(turn) == []


# --- the enemies -----------------------------------------------------------------

def test_slow_lowers_defences_and_leaves_one_attack():
    turn = wizard("slow", enemies=("brown-bear",))
    bear = turn.enemy("brown-bear-1")
    assert len(MONSTERS["brown-bear"].attacks) == 2
    turn.rng = ScriptedRng(1)
    turn.cast("slow", 3, bear.id)
    assert turn.enemy_armor_class(bear) == bear.armor_class - 2
    dex, wis = (turn.enemy_save(bear, a, 10) for a in ("dex", "wis"))
    assert "slow -2" in dex[2] and wis[2] == ""
    struck(turn, enemy=bear.id)
    assert len(turn.log) == 1
    again(turn, bear.armor_class - 2 - turn.actor.modifier("dex") - 3)
    turn.attack(bear.id, "dagger")
    assert f"vs AC {bear.armor_class - 2}, hit" in log(turn)


def test_fear_costs_turns_until_a_save():
    turn = wizard("fear", enemies=("goblin", "goblin", "skeleton"))
    turn.rng = ScriptedRng(fallback=1)
    turn.cast("fear", 3, None)
    turn.enemy_turn("goblin-1", "c1")
    assert "frightened and does nothing" in log(turn)
    turn.rng = ScriptedRng(20)
    turn.end_enemy_turn("goblin-1")
    assert "goblin-1" not in turn.state.spells[0].targets
    assert "breaks free of Fear" in log(turn)


def test_a_web_holds_like_vines():
    turn = wizard("web")
    turn.rng = ScriptedRng(1)
    turn.cast("web", 2, None)
    goblin = turn.enemy("goblin-1")
    assert turn.attack_mode(goblin.id) == "advantage"
    assert turn.enemy_attack_mode(goblin, "c1") == "disadvantage"


def test_enfeeblement_halves_melee_but_not_ranged_damage():
    turn = wizard("ray_of_enfeeblement", enemies=("ogre",))
    turn.rng = ScriptedRng(1)
    turn.cast("ray_of_enfeeblement", 2, "ogre-1")
    assert active(turn) == [] and "Nobody is affected" in log(turn)
    again(turn, 19).cast("ray_of_enfeeblement", 2, "ogre-1")
    turn.actor.hp = turn.actor.max_hp = 50
    struck(turn, 19, 5, 5, enemy="ogre-1")  # 14, halved
    assert turn.actor.hp == 43
    thrown = replace(MONSTERS["ogre"].attacks[0], melee=False)
    turn.rng = ScriptedRng(19, 5, 5)
    turn.strike(turn.enemy("ogre-1"), thrown, turn.actor, "none")
    assert turn.actor.hp == 43 - 14


def test_the_data_tells_melee_from_ranged_attacks():
    def attack(kind):
        return monsters._turn_attacks({"actions": [{
            "name": "Blow", "attack_bonus": 4, "desc": f"{kind} Weapon Attack: +4 to hit",
            "damage": [{"damage_dice": "1d6", "damage_type": {"index": "piercing"}}],
        }]})[0]

    assert attack("Melee").melee and attack("Melee or Ranged").melee
    assert not attack("Ranged").melee and MONSTERS["goblin"].attacks[0].melee


def test_laughter_fells_and_blows_may_end_it():
    turn = wizard("hideous_laughter", enemies=("ogre", "wolf"))
    with pytest.raises(RuleError, match="immune"):
        turn.cast("hideous_laughter", 1, "wolf-2")
    turn.rng = ScriptedRng(1)
    turn.cast("hideous_laughter", 1, "ogre-1")
    ogre = turn.enemy("ogre-1")
    turn.enemy_turn("ogre-1", "c1")
    assert ogre.prone and "does nothing" in log(turn)
    turn.rng = ScriptedRng(1, 2)
    assert "is still helpless with laughter" in turn._hurt_enemy(ogre, 1)
    turn.rng = ScriptedRng(1, 20)  # with advantage
    assert "is no longer helpless with laughter" in turn._hurt_enemy(ogre, 1)
    assert active(turn) == []


def test_a_stinking_cloud_asks_for_a_save_every_turn():
    turn = wizard("stinking_cloud", enemies=("goblin", "zombie"))
    turn.actor.reactions = {"opportunity": "off"}
    turn.cast("stinking_cloud", 3, None)
    assert turn.state.spells[0].targets == ["goblin-1"]  # the undead do not breathe
    turn.rng = ScriptedRng(1)
    turn.enemy_turn("goblin-1", "c1")
    assert "retches and does nothing" in log(turn)
    turn.log.clear()
    turn._enemies_acted.clear()
    turn.rng = ScriptedRng(20, 2)
    turn.enemy_turn("goblin-1", "c1")
    assert "attacks" in log(turn) and active(turn) == ["stinking_cloud"]


def test_color_spray_blinds_the_weakest_for_a_round():
    turn = wizard("color_spray", enemies=("goblin", "ogre"))
    turn.cast("color_spray", 1, None)  # 60 at most, 36 at 6 each
    turn.state.spells = []
    again(turn, *[2] * 6).cast("color_spray", 1, None)
    assert turn.state.spells[0].targets == ["goblin-1"]
    assert turn.enemy_attack_mode(turn.enemy("goblin-1"), "c1") == "disadvantage"
    again(turn, *[2] * 6)
    turn.actor.spell_slots["1"].used = 0
    turn.cast("color_spray", 1, None)
    assert "Nobody is affected" in log(turn)  # it cannot be seen by the blind
    turn.count_round("c1")
    assert active(turn) == []


def test_grease_trips_again_and_again():
    turn = wizard("grease")
    turn.rng = ScriptedRng(20)
    turn.cast("grease", 1, None)
    goblin = turn.enemy("goblin-1")
    assert not goblin.prone and active(turn) == ["grease"]
    turn.rng = ScriptedRng(1)
    turn.end_enemy_turn("goblin-1")
    assert goblin.prone and "slips and falls" in log(turn)


# --- saving, telling and the switch ----------------------------------------------

def test_a_game_saved_before_these_spells_still_loads():
    old = {"spell": "bless", "caster_id": "c1", "targets": ["c1"], "dc": 13,
           "rounds": 9, "actions": 3}
    assert ActiveSpell.model_validate(old).power == 0
    turn = wizard()
    turn.actor.temp_hp = 7  # from who knows where: it stays
    state = GameState(characters=turn.state.characters)
    magic.tidy(state)
    assert state.characters["c1"].temp_hp == 7


def test_the_story_carries_no_numbers():
    turn = shielded()
    struck(turn, turn.armor_class(turn.actor) - 4)
    told = prose.tell(turn.log)
    assert "casts Shield" in told and "AC" not in told and "d20" not in told
    turn = wizard("mirror_image")
    turn.cast("mirror_image", 2, None)
    struck(turn, 6, 19)
    told = prose.tell(turn.log)
    assert "attacks an image of Ada and lands a hit. The image bursts." in told
    assert "left" not in told and "d20" not in told


def test_the_shield_switch_is_the_players_own(client):  # noqa: F811
    joined = client.post("/api/session/new", json={"title": "Crypt", "player_name": "Host"})
    seat = Seat(client, joined.json())
    spells = auto_choices("wizard")["spells"]
    if "shield" not in spells:
        spells = [*spells[:-1], "shield"]
    own = seat.make_character("wizard", spells=spells)
    assert [r["mode"] for r in own["reactions"] if r["key"] == "shield"] == ["ask"]
    wanted = {"reaction": "shield", "mode": "auto"}
    response = seat.call("PATCH", "/api/character/reactions", json=wanted)
    assert response.status_code == 200
    assert seat.setting("shield") == "auto"
    assert client.patch("/api/character/reactions", json=wanted).status_code == 401
    bad = seat.call("PATCH", "/api/character/reactions", json={**wanted, "mode": "maybe"})
    assert bad.status_code == 422
    guest = Seat(client, client.post("/api/session/join", json={
        "join_code": seat.join_code, "player_name": "Guest"}).json())
    guest.make_character()
    refused = guest.call("PATCH", "/api/character/reactions", json=wanted)
    assert refused.status_code == 422 and "no such reaction" in refused.text
