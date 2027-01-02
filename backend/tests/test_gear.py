"""What magic items are, where things are worn, and the limits on wearing them."""

import importlib.util
from pathlib import Path

import pytest

from app.rules import gear, items, srd
from app.rules.character import RuleError
from app.rules.data import CLASSES
from app.rules.equipment import SHOP
from app.rules.items import MAGIC_ITEMS
from app.rules.progression import level_up
from app.rules.sheet import sheet_figures
from app.rules.spells import SPELLS
from tests.conftest import ScriptedRng
from tests.test_rules import hero, item


def owner(*names, class_name="fighter", level=5, **scores):
    """A character who carries these things and wears none of them."""
    character = hero(class_name, level=level, **scores)
    character.items = []
    for name in names:
        carry(character, name)
    character.armor_class = character.unarmored_class()
    return character


def carry(character, name):
    stock = items.stock(name) or items.magic_item(name)
    return character.add_item(
        name, 1, stock.item_type if stock else "gear", dict(stock.properties) if stock else {}
    )


def wearing(*names, **kwargs):
    character = owner(*names, **kwargs)
    for name in names:
        character.put_on(name)
    return character


# --- the tables --------------------------------------------------------------

def test_every_entry_is_a_real_item_and_a_known_spell():
    assert set(gear.POWERS) <= set(MAGIC_ITEMS) and set(gear.CHARGED) <= set(MAGIC_ITEMS)
    for charges in gear.CHARGED.values():
        for cast in charges.casts:
            assert SPELLS[cast.spell].level <= 3, cast


def test_the_numbers_agree_with_the_text_of_each_item():
    for name, power in gear.POWERS.items():
        text = " ".join(srd.text(MAGIC_ITEMS[name]).lower().split())
        for _, score in power.scores:
            assert str(score) in text or "giant strength" in name, name
        for bonus in (power.ac, power.bare_ac, power.saves, power.checks, power.bonus):
            assert not bonus or f"+{bonus}" in text or f"by {bonus}" in text or (
                name.endswith(f"+{bonus}") or "bonus" in text), name
        for dice in (power.extra[:1] or ("",))[0], power.on_critical:
            # The Vicious Weapon says 2d6 or 7, the Sword of Sharpness 4d6.
            assert not dice or dice in text, name
        for kind in {*power.resists, *power.immune} - gear.PHYSICAL:
            assert kind in text or "resistance" in name or "dragon scale" in name, (name, kind)
    for name, charges in gear.CHARGED.items():
        text = " ".join(srd.text(MAGIC_ITEMS[name]).lower().split())
        if charges.most > 1:
            assert f"{charges.most} charges" in text or (
                name in ("robe of stars", "efreeti bottle")) or (
                "once three fuzzy objects" in text), name
        if charges.dc:
            assert f"dc {charges.dc}" in text or f"dc of {charges.dc}" in text, name
        if charges.regains not in ("", "all"):
            assert charges.regains.replace("+", " + ") in text, name


def test_attunement_and_who_may_attune_come_from_the_data():
    for name, record in MAGIC_ITEMS.items():
        known = gear.look_up(record["name"])
        said = "requires attunement" in srd.text(record).split("\n")[0].lower()
        if known.place:
            assert known.attunes == said, name
    assert gear.look_up("Staff of Healing").by == ("bard", "cleric", "druid")
    assert gear.look_up("Dwarven Thrower").by == ("dwarf",)
    assert gear.look_up("Wand of Fireballs").by == ("spellcaster",)


def test_every_item_says_what_it_does_here():
    counts = {"works": 0, "charges": 0, "story": 0}
    for record in MAGIC_ITEMS.values():
        if record["equipment_category"]["index"] in ("potion", "scroll", "ammunition"):
            continue
        told = gear.works(record["name"])
        assert told, record["name"]
        kind = "story" if "plays out in the story" in told else (
            "charges" if "charges are counted" in told else "works")
        counts[kind] += 1
    # A change in these numbers should be a decision, not an accident.
    assert counts["works"] >= 100 and counts["charges"] >= 20, counts


@pytest.mark.parametrize("name, place", [
    ("silver mask", "head"), ("a pair of leather boots", "feet"), ("Clothes, fine", "clothes"),
    ("Signet ring", "ring"), ("Cloak of Whispers", "cloak"), ("Belt pouch", ""), ("Torch", ""),
    ("Ring Mail", "armor"), ("Helm of Brilliance", "head"), ("Wand of Web", "held"),
    ("Bell of Rings", ""), ("Earring box", ""), ("Bracers of Archery", "wrists"),
])
def test_places_come_from_the_data_or_the_name(name, place):
    stock = items.stock(name)
    assert gear.look_up(name, stock.item_type if stock else "gear").place == place


@pytest.mark.parametrize("name, magic, base", [
    ("Chain Mail, +1", "armor, +1", "Chain Mail"), ("+2 longsword", "weapon, +2", "Longsword"),
    ("Longsword +1", "weapon, +1", "Longsword"), ("Shield +3", "armor, +3", "Shield"),
    ("Flame Tongue (Greatsword)", "flame tongue", "Greatsword"),
    ("Armor of Fire Resistance (Plate Armor)", "armor of resistance", "Plate Armor"),
])
def test_magic_weapons_and_armor_are_understood_by_name(name, magic, base):
    found, thing = items.magic_parts(name)
    assert (found, thing.name) == (magic, base)
    assert items.stock(name).properties == thing.properties


def test_nonsense_is_not_magic():
    for name in ("Longsword +4", "Flame Tongue (Dagger)", "Excalibur +1", "Armor of Doom"):
        assert items.magic_parts(name) == ("", None), name


def test_a_find_is_settled_by_dice():
    for name, record in MAGIC_ITEMS.items():
        found = items.stock(record["name"]) or items.magic_item(record["name"])
        settled = gear.concrete(found, lambda sides: sides, lambda dice: 4)
        assert len(settled.name) <= items.MAX_NAME + 20, name
        if items.bases(name):
            assert settled.item_type in ("weapon", "armor") and settled.properties, name
            assert items.magic_parts(settled.name)[1], settled.name
    # The first of each: "Armor, +1" becomes a real suit of armor.
    one = gear.concrete(items.magic_item("Armor, +1"), lambda sides: 1, lambda dice: 1)
    assert one.name.endswith(", +1") and "armor" in one.properties
    beads = gear.concrete(items.magic_item("Necklace of Fireballs"), lambda s: 1, lambda d: 6)
    assert beads.properties["charges"] == 6


# --- putting on and taking off -------------------------------------------------

def test_a_new_character_wears_the_armor_they_start_with():
    from app.rules.creation import create_character, Choices
    from tests.conftest import auto_choices
    made = create_character(
        character_id="c", player_id="p", name="Ada", choices=Choices(**auto_choices(
            "fighter", purchases=[{"item": "leather_armor"}, {"item": "shield"}])),
        rolled=[15, 14, 13, 12, 10, 8],
    )
    assert made.wears_armor and all(i.worn for i in made.items if i.item_type == "armor")
    assert made.armor_class == made.unarmored_class()


def test_armor_counts_only_while_it_is_worn():
    character = owner("Chain Mail", "Shield", dex=14)
    bare = character.armor_class
    character.put_on("Chain Mail")
    character.put_on("Shield")
    assert character.armor_class == bare - 12 + 16 + 2
    character.take_off("Shield")
    character.take_off("Chain Mail")
    assert character.armor_class == bare


def test_a_second_suit_takes_the_place_of_the_first():
    character = owner("Chain Mail", "Plate Armor")
    character.put_on("Chain Mail")
    _, old = character.put_on("Plate Armor")
    assert old.name == "Chain Mail" and not old.worn
    assert [i.name for i in character.items if i.worn] == ["Plate Armor"]


def test_five_rings_but_not_six():
    names = ["Gold ring", "Silver ring", "Copper ring", "Ring of Protection", "Ring of Warmth"]
    character = wearing(*names)
    carry(character, "Iron ring")
    with pytest.raises(RuleError, match="5 rings"):
        character.put_on("Iron ring")
    character.take_off("Gold ring")
    character.put_on("Iron ring")


def test_three_attuned_items_and_no_more():
    character = wearing("Ring of Protection", "Cloak of Protection", "Amulet of Health")
    carry(character, "Ring of Warmth")
    with pytest.raises(RuleError, match="Ring of Protection, Cloak of Protection, Amulet"):
        character.put_on("Ring of Warmth")
    # Swapping one attuned thing for another in the same place is no fourth.
    carry(character, "Cloak of Displacement")
    character.put_on("Cloak of Displacement")
    assert len(character.attuned()) == 3


def test_copies_neither_attune_nor_add_up():
    character = owner("Ring of Protection")
    character.items[0].quantity = 2
    character.put_on("Ring of Protection")
    assert [(i.quantity, i.worn) for i in character.items] == [(1, False), (1, True)]
    with pytest.raises(RuleError, match="already attuned"):
        character.put_on(character.items[0].id)
    character.take_off("Ring of Protection")
    assert [(i.quantity, i.worn) for i in character.items] == [(2, False)]


def test_who_may_wear_what():
    with pytest.raises(RuleError, match="not trained"):
        owner("Chain Mail", class_name="wizard").put_on("Chain Mail")
    assert wearing("Elven Chain", class_name="wizard").wears_armor
    with pytest.raises(RuleError, match="bard, cleric or druid"):
        owner("Staff of Healing").put_on("Staff of Healing")
    with pytest.raises(RuleError, match="only for a spellcaster"):
        owner("Wand of Web").put_on("Wand of Web")
    wearing("Wand of Web", class_name="wizard")
    with pytest.raises(RuleError, match="not something to wear"):
        owner("Torch").put_on("Torch")


def test_wearing_needs_room_to_split_a_stack():
    character = owner("Signet ring")
    character.items[0].quantity = 2
    while len(character.items) < 100:
        try:
            character.add_item(f"Pebble {len(character.items)}")
        except RuleError:
            break
    with pytest.raises(RuleError, match="full"):
        character.put_on("Signet ring")
    assert character.items[0].quantity == 2


# --- constant effects on the character -------------------------------------------

def test_armor_class_and_saves():
    character = owner("Ring of Protection", "Cloak of Protection", "Bracers of Defense", "Shield")
    bare, save = character.armor_class, character.save_modifier("wis")
    character.put_on("Ring of Protection")
    character.put_on("Cloak of Protection")
    character.put_on("Bracers of Defense")
    assert character.armor_class == bare + 4 and character.save_modifier("wis") == save + 2
    character.put_on("Shield")  # the bracers do not work with it
    assert character.armor_class == bare + 4


def test_scores_are_set_or_raised():
    character = wearing("Gauntlets of Ogre Power", str=10)
    assert character.score("str") == 19 and character.modifier("str") == 4
    assert character.abilities["str"] == 10
    assert wearing("Gauntlets of Ogre Power", str=20).score("str") == 20
    assert wearing("Ioun Stone of Agility", dex=19).score("dex") == 20


def test_an_amulet_of_health_lends_hit_points_without_drift():
    character = owner("Amulet of Health", level=3, con=12)
    most = character.max_hp
    character.put_on("Amulet of Health")
    assert character.max_hp == most + 3 * 3 and character.hp == most
    character.xp = 10**6
    choices = character.model_copy(deep=True)
    choices.take_off("Amulet of Health")
    for one in (character, choices):
        level_up(one, [], {"str": 2})
    character.take_off("Amulet of Health")
    assert character.max_hp == choices.max_hp and character.level == 4
    assert character.hp <= character.max_hp


def test_taking_it_off_at_zero_hit_points_kills_nobody():
    character = wearing("Amulet of Health", con=10)
    character.hp = 0
    character.remove_item("Amulet of Health")
    assert character.hp == 0 and character.max_hp > 0


def test_drawbacks_of_armor():
    character = owner("Plate Armor", str=10)
    fast = sheet_figures(character)["speed"]
    character.put_on("Plate Armor")
    assert character.bent("stealth") == "disadvantage"
    assert sheet_figures(character)["speed"] == fast - 10
    light = wearing("Mithral Armor (Plate Armor)", str=10)
    assert light.bent("stealth") == "none" and sheet_figures(light)["speed"] == fast
    quiet = wearing("Plate Armor", "Cloak of Elvenkind")
    assert quiet.bent("stealth") == "none"
    assert wearing("Boots of Elvenkind").bent("stealth") == "advantage"


def test_skill_advantage_reaches_the_dice():
    character = wearing("Eyes of the Eagle")
    roll = character.check("perception", "none", ScriptedRng(3, 17))
    assert roll.natural == 17
    assert sheet_figures(character)["passive_perception"] == (
        15 + character.skill_modifier("perception"))


def test_monks_and_barbarians_go_by_what_is_worn():
    monk = owner("Shield", "Leather Armor", class_name="monk", dex=16, wis=16)
    assert monk.armor_class == 16 and sheet_figures(monk)["speed"] == 40
    barbarian = owner("Hide Armor", class_name="barbarian", dex=16, con=16)
    assert barbarian.armor_class == 16
    barbarian.put_on("Hide Armor")
    assert barbarian.armor_class == 14


# --- old saved games ----------------------------------------------------------

@pytest.mark.parametrize("class_name", list(CLASSES))
def test_the_migration_puts_on_what_counted(class_name):
    path = Path(__file__).parents[1] / "alembic/versions/0022_worn_items.py"
    spec = importlib.util.spec_from_file_location("migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    suits = [k for k, s in SHOP.items() if "armor" in s.properties]
    for dex in (8, 12, 18):
        pack = [item(key) for key in suits]
        ids = migration.counted(class_name, dex, [(i.id, i.properties) for i in pack])
        character = hero(class_name, dex=dex)
        character.items = pack
        for i in pack:
            i.worn = i.id in ids
        character.refit(0)
        kinds = {i.properties["armor"] for i in pack if i.worn}
        assert ("shield" in kinds) == ("shield" in CLASSES[class_name].armor)
        trained = [i.properties for i in pack if i.properties["armor"] in CLASSES[class_name].armor
                   and i.properties["armor"] != "shield"]
        assert len(kinds - {"shield"}) == bool(trained)
        if trained:
            mod = (dex - 10) // 2
            best = max(p["base"] + (0 if p["dex_cap"] == 0 else mod if p["dex_cap"] is None
                                    else min(mod, p["dex_cap"])) for p in trained)
            bonus = character.subclass_rules.ac_bonus if character.subclass_rules else 0
            shield = 2 if "shield" in kinds else 0
            assert character.armor_class == best + bonus + shield
