"""Which spells the creatures bring, read from the SRD data."""

from app.rules import srd
from app.rules.casting import castable
from app.rules.monsters import ALL_MONSTERS, MONSTERS

SMALL = 6  # the strongest challenge a party of level 5 can meet

# Deliberate gaps: what stays with the Dungeon Master's story.
STORY = {
    "animal_messenger", "barkskin", "calm_emotions", "charm_person", "command",
    "cone_of_cold", "counterspell", "create_food_and_water", "dancing_lights", "darkness",
    "detect_evil_and_good", "detect_magic", "detect_thoughts", "disguise_self",
    "dispel_evil_and_good", "dispel_magic", "dream", "druidcraft", "fly", "fog_cloud", "geas",
    "goodberry", "greater_invisibility", "greater_restoration", "ice_storm",
    "lesser_restoration", "light", "longstrider", "mage_armor", "mage_hand", "major_image",
    "minor_illusion", "misty_step", "nondetection", "pass_without_trace", "plane_shift",
    "prestidigitation", "protection_from_poison", "sanctuary", "scrying", "shillelagh",
    "speak_with_animals", "suggestion", "thaumaturgy",
}


def spells_of(key):
    return {k.spell: k.a_day for k in ALL_MONSTERS[key].casting.spells}


def test_a_priest_has_slots_and_a_hag_has_daily_uses():
    priest = MONSTERS["priest"].casting
    assert (priest.dc, priest.to_hit, priest.modifier, priest.level) == (13, 5, 3, 5)
    assert priest.slots == ((1, 4), (2, 3), (3, 2))
    assert spells_of("priest") == {
        "sacred_flame": 0, "cure_wounds": None, "guiding_bolt": None,
        "spiritual_weapon": None, "spirit_guardians": None,
    }
    hag = MONSTERS["night-hag"].casting
    assert hag.slots == () and hag.to_hit == 6
    assert spells_of("night-hag") == {"magic_missile": 0, "ray_of_enfeeblement": 2, "sleep": 2}


def test_a_missing_attack_bonus_follows_from_the_save_dc():
    assert MONSTERS["deep-gnome-svirfneblin"].casting.to_hit == 3


def test_creatures_without_a_usable_spell_simply_fight():
    for key in ("ice-mephit", "goblin"):
        assert MONSTERS[key].casting is None


def test_every_small_caster_is_covered_and_the_gaps_are_known():
    casters, left_out = set(), set()
    for record in srd.load("Monsters"):
        for trait in record.get("special_abilities", []):
            if "spellcasting" not in trait or record["challenge_rating"] > SMALL:
                continue
            if ALL_MONSTERS[record["index"]].casting:
                casters.add(record["index"])
            left_out |= {
                srd.key_for(s["name"]) for s in trait["spellcasting"]["spells"]
                if not castable(srd.key_for(s["name"]))
            }
    assert casters == {
        "acolyte", "couatl", "cult-fanatic", "deep-gnome-svirfneblin", "drider", "drow", "druid",
        "dryad", "dust-mephit", "green-hag", "lamia", "mage", "magma-mephit", "night-hag",
        "priest", "steam-mephit", "unicorn",
    }
    assert left_out == STORY
