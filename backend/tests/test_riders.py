"""What the wording of the SRD data is read as."""

import pytest

from app.rules.monsters import ALL_MONSTERS, MONSTERS, _turn_attacks
from app.rules.riders import Rider, read_rider
from app.rules import srd


def rider(monster, attack=None):
    attacks = {a.name: a.rider for a in MONSTERS[monster].attacks}
    return attacks[attack] if attack else next(iter(attacks.values()))


@pytest.mark.parametrize("monster, expected", [
    ("wolf", Rider("str", 11, conditions=("prone",))),
    ("ghoul", Rider("con", 10, conditions=("paralyzed",), saves_again=True,
                    spares=("elf", "undead"))),
    ("ghast", Rider("con", 10, conditions=("paralyzed",), saves_again=True, spares=("undead",))),
    ("giant-spider", Rider("con", 11, ("2d8", "poison"), half_on_save=True, stable=True)),
    ("giant-centipede", Rider("con", 11, ("3d6", "poison"), stable=True)),
    ("imp", Rider("con", 11, ("3d6", "poison"), half_on_save=True)),
    ("spider", Rider("con", 9, ("1d4", "poison"))),
    ("quasit", Rider("con", 10, ("2d4", "poison"), conditions=("poisoned",), saves_again=True)),
    ("homunculus", Rider("con", 10, conditions=("poisoned",))),
    ("couatl", Rider("con", 13, conditions=("poisoned",), lasts="day")),
    ("crocodile", Rider(escape_dc=12, conditions=("grappled", "restrained"))),
    ("constrictor-snake", Rider(escape_dc=14, conditions=("grappled", "restrained"))),
    ("giant-crab", Rider(escape_dc=11, conditions=("grappled",))),
    ("goblin", None),
])
def test_known_creatures(monster, expected):
    assert rider(monster) == expected


def test_a_multiattack_keeps_each_attacks_own_effect():
    assert rider("giant-crocodile", "Bite").escape_dc == 16
    assert rider("giant-crocodile", "Tail").conditions == ("prone",)
    assert rider("bearded-devil", "Beard").saves_again


def test_what_is_left_to_the_story_is_known():
    """Attacks the game plays whose saving throw or grip it does not: a deliberate list."""
    left = set()
    for record in srd.load("Monsters"):
        if record["index"] not in MONSTERS or record["challenge_rating"] > 6:
            continue
        texts = {a["name"]: a["desc"] for a in record["actions"]}
        for attack in MONSTERS[record["index"]].attacks:
            hit = next(t for n, t in texts.items() if n.split(" (")[0] == attack.name.split(" (")[0]
                       ).partition("Hit:")[2]
            if attack.rider is None and ("saving throw" in hit or "escape DC" in hit):
                left.add(record["index"])
    assert left == set()


def test_the_creatures_whose_harm_lasts():
    """Kept as a list, so that a change in the wording or the reading shows."""
    found = {}
    for key, monster in MONSTERS.items():
        breath = monster.breath.rider if monster.breath else None
        for harm in [*(a.rider for a in monster.attacks), monster.gaze, breath]:
            if harm and harm.harm:
                found.setdefault(harm.harm, set()).add(key)
    lycanthropes = {
        "wereboar-boar", "wereboar-hybrid", "wererat-hybrid", "wererat-rat", "weretiger-tiger",
        "werewolf-hybrid", "werewolf-wolf",
    }
    assert found == {
        "drain": {"specter", "wight", "wraith", "clay-golem", "vampire-bat"},
        "weaken": {"shadow"},
        "stone": {"basilisk", "cockatrice", "medusa", "gorgon"},
        "wound": {"bearded-devil", "horned-devil"},
        "disease": {"death-dog", "giant-rat-diseased", "otyugh"},
        "curse": {"mummy", "mummy-lord", "lamia"} | lycanthropes,
    }


def test_harm_that_lasts_is_read_whole():
    assert rider("mummy") == Rider(
        "con", 12, harm="curse", name="mummy rot", dice="3d6", unhealing="all", lasts="cured")
    wound = rider("bearded-devil", "Glaive")
    assert (wound.dc, wound.dice, wound.stanch) == (12, "1d10", 12)
    assert MONSTERS["medusa"].gaze.at_once and not MONSTERS["basilisk"].gaze.at_once
    assert rider("giant-rat-diseased").unhealing == "natural"
    assert MONSTERS["lamia"].attacks[1].instead.name == "Dagger"
    assert [a.name for a in MONSTERS["wight"].attacks] == ["Life Drain", "Longsword"]


def test_every_effect_that_was_read_can_be_played():
    for monster in ALL_MONSTERS.values():
        for attack in monster.attacks:
            found = attack.rider
            if found is None or found.harm in ("weaken", "curse") or found.feeds:
                continue
            assert found.escape_dc or found.dc and found.ability in monster.save_modifiers
            assert found.damage or found.conditions or found.harm
            assert set(found.conditions) <= {
                "grappled", "restrained", "prone", "poisoned", "paralyzed"}


@pytest.mark.parametrize("text", [
    "", "Melee Weapon Attack: +4 to hit. Hit: 5 (1d6 + 2) slashing damage.",
    "Hit: 5 damage, and it must succeed on a DC 12 Constitution saving throw or be cursed.",
    "Hit: 5 damage. DC 12 Constitution saving throw against disease or be poisoned for 1 hour.",
])
def test_wording_that_is_not_understood_gives_nothing(text):
    assert read_rider(text) is None


def test_a_single_attack_with_an_effect_is_preferred_only_in_melee():
    assert MONSTERS["ghoul"].attacks[0].name == "Claws"
    assert MONSTERS["drow"].attacks[0].name == "Shortsword"  # not its hand crossbow
    assert _turn_attacks({"actions": []}) == ()


def test_traits():
    assert MONSTERS["wolf"].traits.pack_tactics and not MONSTERS["goblin"].traits.pack_tactics
    assert MONSTERS["hobgoblin"].traits.martial_advantage == "2d6"
    assert MONSTERS["zombie"].traits.undead_fortitude
    assert (MONSTERS["boar"].traits.relentless, MONSTERS["giant-boar"].traits.relentless) == (7, 10)
    troll = MONSTERS["troll"].traits
    assert (troll.regeneration, troll.regeneration_stopped_by) == (10, {"acid", "fire"})
    assert MONSTERS["dryad"].traits.magic_resistance
