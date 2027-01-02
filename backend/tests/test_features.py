"""Class features: what is offered, what may be chosen, and what heroes from before get."""

import pytest

from app.game import repository
from app.game.prompt_state import state_json
from app.rules import features
from app.rules.character import Character, RuleError
from app.rules.choosing import choose, given, pending, settle, swap, swaps
from app.rules.creation import Choices, create_character
from app.rules.data import CLASSES, SUBCLASSES
from app.rules.features import CHOICES, FEATURES, LAND_SPELLS
from app.rules.sheet import sheet_figures
from app.rules.spells import SPELLS
from tests.conftest import Step, auto_choices
from tests.test_game import Seat, client, fake, host_game, join, spawn  # noqa: F401 (fixtures)
from tests.test_rules import context, item


def made(class_name, subclass=None, level=1, **features_chosen) -> Character:
    """A hero as the creator makes them, with these features chosen."""
    character = create_character(
        character_id="c1", player_id="p1", name="Ada", rolled=[15, 14, 13, 12, 10, 16],
        choices=Choices(**auto_choices(class_name, level, subclass=subclass)),
    )
    for key, picks in features_chosen.items():
        choose(character, key, picks)
    return character


def waiting(character):
    return [(c["key"], c["count"]) for c in pending(character)]


@pytest.mark.parametrize(("class_name", "subclass", "level", "expected"), [
    ("fighter", "champion", 1, [("style", 1)]),
    ("fighter", "champion", 5, [("style", 1)]),
    ("paladin", "devotion", 1, []), ("paladin", "devotion", 2, [("style", 1)]),
    ("ranger", "hunter", 1, [("favored_enemy", 1), ("favored_terrain", 1)]),
    ("ranger", "hunter", 2, [("style", 1), ("favored_enemy", 1), ("favored_terrain", 1)]),
    ("ranger", "hunter", 3,
     [("style", 1), ("favored_enemy", 1), ("favored_terrain", 1), ("prey", 1)]),
    ("rogue", "thief", 1, [("expertise", 2)]),
    ("bard", "lore", 2, []), ("bard", "lore", 3, [("expertise", 2)]),
    ("druid", "land", 1, []), ("druid", "land", 2, [("land_cantrip", 1)]),
    ("druid", "land", 3, [("land_cantrip", 1), ("land", 1)]),
    ("sorcerer", "draconic", 1, [("ancestor", 1)]),
    ("sorcerer", "draconic", 3, [("ancestor", 1), ("metamagic", 2)]),
    ("warlock", "fiend", 1, []), ("warlock", "fiend", 2, [("invocations", 2)]),
    ("warlock", "fiend", 3, [("boon", 1)]),  # it decides what the invocations offer
    ("barbarian", "berserker", 5, []), ("monk", "open_hand", 5, []),
    ("cleric", "life", 5, []), ("wizard", "evoker", 5, []),
])
def test_what_is_left_to_choose(class_name, subclass, level, expected):
    assert waiting(made(class_name, subclass, level)) == expected


def test_home_made_subclasses_choose_nothing_of_the_official_ones():
    for subclass in SUBCLASSES.values():
        keys = {k for k, _ in waiting(made(subclass.class_name, subclass.key, 5))}
        for choice in CHOICES.values():
            owners = {k for k in choice.gained}
            if choice.key in keys:
                assert {subclass.class_name, f"{subclass.class_name}/{subclass.key}"} & owners


def test_every_option_is_told_and_every_feature_has_an_owner():
    for choice in CHOICES.values():
        assert len({o.key for o in choice.options}) == len(choice.options)
    for feature in FEATURES.values():
        assert feature.class_name in CLASSES and 1 <= feature.level <= 5
        assert not feature.subclass or SUBCLASSES[feature.subclass].class_name == feature.class_name


def test_a_feature_comes_at_its_level_and_not_before():
    for feature in FEATURES.values():
        now = made(feature.class_name, feature.subclass or None, feature.level)
        assert now.has(feature.key), feature.key
        if feature.level > 1:
            before = made(feature.class_name, feature.subclass or None, feature.level - 1)
            assert not before.has(feature.key), feature.key


@pytest.mark.parametrize(("key", "picks", "why"), [
    ("style", ["archery", "defense"], "exactly 1"),
    ("style", ["blind_fighting"], "not on offer"),
    ("metamagic", ["empowered", "twinned"], "nothing to choose"),
    ("nonsense", ["archery"], "nothing to choose"),
])
def test_a_wrong_choice_is_refused(key, picks, why):
    fighter = made("fighter")
    with pytest.raises(RuleError, match=why):
        choose(fighter, key, picks)
    assert fighter.features == {} and waiting(fighter) == [("style", 1)]


def test_the_same_pick_cannot_fill_two_places():
    rogue = made("rogue")
    skill = rogue.skills[0]
    with pytest.raises(RuleError, match="exactly 2"):
        choose(rogue, "expertise", [skill, skill])


def test_a_choice_is_final():
    fighter = made("fighter", style=["defense"])
    with pytest.raises(RuleError, match="nothing to choose"):
        choose(fighter, "style", ["archery"])
    assert fighter.features == {"style": ["defense"]}


def test_a_paladin_has_fewer_styles():
    paladin = made("paladin", level=2)
    offered = {o["key"] for o in pending(paladin)[0]["options"]}
    assert offered == {"defense", "dueling", "great_weapon", "protection"}
    with pytest.raises(RuleError, match="not on offer"):
        choose(paladin, "style", ["archery"])


def test_expertise_counts_the_proficiency_bonus_twice():
    rogue = made("rogue", level=5)
    skill, other = rogue.skills[:2]
    before = rogue.skill_modifier(skill)
    untrained = next(s for s in ("arcana", "history", "religion", "nature", "medicine")
                     if s not in rogue.skills)
    with pytest.raises(RuleError, match="not on offer"):
        choose(rogue, "expertise", [skill, untrained])
    choose(rogue, "expertise", [skill, other])
    assert rogue.skill_modifier(skill) == before + rogue.proficiency_bonus


def test_jack_of_all_trades_helps_with_everything_else():
    novice, bard = made("bard", level=1), made("bard", level=2)
    untrained = next(s for s in ("arcana", "nature", "medicine", "stealth")
                     if s not in bard.skills)
    assert bard.skill_modifier(untrained) == novice.skill_modifier(untrained) + 1
    trained = bard.skills[0]
    assert bard.skill_modifier(trained) == novice.skill_modifier(trained)
    assert bard.initiative == novice.initiative + 1


def test_warlock_choices_open_one_another():
    warlock = made("warlock", "fiend", 2)
    assert "beguiling_influence" not in {  # both skills are known already
        o["key"] for o in pending(warlock)[0]["options"]} or "persuasion" not in warlock.skills
    warlock.skills = ["arcana"]
    choose(warlock, "invocations", ["agonizing_blast", "beguiling_influence"])
    assert {"deception", "persuasion"} <= set(warlock.skills) and not pending(warlock)
    blade = made("warlock", "fiend", 5, boon=["blade"])
    offer = pending(blade)[0]
    assert offer["key"] == "invocations" and offer["count"] == 3
    assert "thirsting_blade" in {o["key"] for o in offer["options"]}
    tome = made("warlock", "fiend", 5, boon=["tome"])
    assert waiting(tome) == [("tome_cantrips", 3), ("invocations", 3)]
    offers = pending(tome)
    assert "thirsting_blade" not in {o["key"] for o in offers[1]["options"]}
    picks = [o["key"] for o in offers[0]["options"]][:3]
    choose(tome, "tome_cantrips", picks)
    assert set(picks) <= set(tome.spells)


def test_an_invocation_more_at_level_five():
    warlock = made("warlock", "fiend", 2, invocations=["agonizing_blast", "devils_sight"])
    warlock.level = 5
    warlock.features = {**warlock.features, "boon": ["blade"]}
    assert waiting(warlock) == [("invocations", 1)]
    offered = {o["key"] for o in pending(warlock)[0]["options"]}
    assert "agonizing_blast" not in offered and "thirsting_blade" in offered


def test_the_chain_teaches_find_familiar():
    warlock = made("warlock", "fiend", 3, boon=["chain"])
    assert "find_familiar" in warlock.spells


def test_a_land_teaches_its_spells_as_the_druid_grows():
    druid = made("druid", "land", 3, land=["forest"])
    here = [s for s in LAND_SPELLS["forest"][3] if s in SPELLS]
    later = [s for s in LAND_SPELLS["forest"][5] if s in SPELLS and s not in druid.spells]
    assert set(here) <= set(druid.spells) and here
    druid.level = 5
    settle(druid)
    assert later and set(later) <= set(druid.spells)


def test_the_life_domain_brings_armor_and_spells():
    cleric = made("cleric", "life", 5)
    assert "heavy" in cleric.armor_training
    assert {"bless", "cure_wounds", "revivify"} <= set(cleric.spells)
    assert "heavy" not in made("cleric", "tides", 5).armor_training
    with pytest.raises(RuleError):  # what the domain teaches is not picked again
        create_character(
            character_id="c1", player_id="p1", name="Ada", rolled=[15, 14, 13, 12, 10, 8],
            choices=Choices(**{
                **(options := auto_choices("cleric", 1, subclass="life")),
                "spells": [*options["spells"][:-1], "bless"],
            }),
        )


def test_the_old_bonus_holds_until_the_real_features():
    for key, level in (("berserker", 3), ("hunter", 3), ("open_hand", 3)):
        class_name = SUBCLASSES[key].class_name
        assert made(class_name, key, level - 1).subclass_bonus("damage_bonus") == 2
        assert made(class_name, key, level).subclass_bonus("damage_bonus") == 0
    assert made("wizard", "evoker", 5).subclass_bonus("spell_damage_bonus") == 2
    assert made("paladin", "devotion", 2).subclass_bonus("healing_bonus") == 2
    assert made("paladin", "devotion", 3).subclass_bonus("healing_bonus") == 0


def test_a_draconic_sorcerer_has_scales():
    sorcerer = made("sorcerer", "draconic")
    sorcerer.items = []
    sorcerer.refit(sorcerer.lent_hp)
    assert sorcerer.armor_class == 13 + sorcerer.modifier("dex")
    assert "draconic" in sorcerer.languages


def test_defense_needs_armor():
    fighter = made("fighter", "champion", style=["defense"])
    fighter.items = [item("chain_mail")]
    fighter.dress()
    fighter.refit(fighter.lent_hp)
    assert fighter.armor_class == 17
    fighter.items = []
    fighter.refit(fighter.lent_hp)
    assert fighter.armor_class == 10 + fighter.modifier("dex")


def test_heroes_from_before_catch_up_once():
    old = made("cleric", "life", 5)
    old.spells = ["sacred_flame", "sleep"]  # one the class never had: it stays
    state = context(old).state
    old = state.characters["c1"]
    repository.tidy(state)
    first = list(old.spells)
    assert first[:2] == ["sacred_flame", "sleep"] and "spiritual_weapon" in first
    repository.tidy(state)
    assert old.spells == first and len(set(first)) == len(first)


def test_the_sheet_tells_the_features():
    ranger = made("ranger", "hunter", 3, style=["archery"], prey=["colossus_slayer"],
                  favored_enemy=["undead"], favored_terrain=["forest"])
    view = repository.character_view(ranger)
    told = "\n".join(view["traits"])
    assert "Fighting Style, Archery: +2" in told and "Hunter's Prey, Colossus Slayer" in told
    assert "Favored enemy, Undead" in told and view["choices"] == []
    monk = repository.character_view(made("monk", "open_hand", 5))
    assert monk["talents"] == ["stunning_strike"]
    assert repository.character_view(made("fighter"))["choices"][0]["key"] == "style"


def test_the_story_hears_only_what_it_needs():
    ranger = made("ranger", "hunter", 3, favored_enemy=["undead"], favored_terrain=["forest"])
    text = state_json(context(ranger))
    assert "favored enemy: undead" in text and "favored terrain: forest" in text
    assert "Hunter" in text and "Colossus" not in text
    assert "features" not in state_json(context(made("fighter", style=["archery"])))


def test_exhaustion_shows_in_speed():
    fighter = made("fighter")
    speed = sheet_figures(fighter)["speed"]
    fighter.tire(2)
    assert sheet_figures(fighter)["speed"] == speed // 2
    fighter.long_rest()
    assert fighter.exhaustion == 1 and sheet_figures(fighter)["speed"] == speed


def test_speed_of_a_barbarian():
    assert sheet_figures(made("barbarian", level=5))["speed"] == (
        sheet_figures(made("barbarian", level=4))["speed"] + 10)


# --- over the network -------------------------------------------------------------

def test_choosing_over_the_network(client):  # noqa: F811
    host = host_game(client)
    assert [c["key"] for c in host.character()["choices"]] == ["style"]
    path, body = "/api/character/features", {"feature": "style", "picks": ["archery"]}
    assert client.post(path, json=body).status_code == 401
    assert host.call("POST", path, json={**body, "picks": []}).status_code == 422
    assert host.call("POST", path, json={**body, "picks": ["luck"]}).status_code == 422
    assert host.call("POST", path, json={**body, "extra": 1}).status_code == 422
    guest = join(client, host)
    assert guest.call("POST", path, json=body).status_code == 422  # a wizard, for themselves
    assert host.character()["features"] == {}
    assert host.call("POST", path, json=body).status_code == 200
    mine = host.character()
    assert mine["features"] == {"style": ["archery"]} and mine["choices"] == []
    assert host.call("POST", path, json=body).status_code == 422


def test_no_choosing_in_a_fight(client, fake):  # noqa: F811
    host = host_game(client)
    fake.script = [spawn("goblin"), Step(text="A goblin appears.")]
    host.act()
    refused = host.call("POST", "/api/character/features",
                        json={"feature": "style", "picks": ["archery"]})
    assert refused.status_code == 409 and "Finish the fight" in refused.text


def test_the_cutting_words_switch_is_for_bards_who_know_them(client):  # noqa: F811
    host = host_game(client)
    path = "/api/character/reactions"
    refused = host.call("PATCH", path, json={"reaction": "cutting_words", "mode": "auto"})
    assert refused.status_code == 422 and "no such reaction" in refused.text
    guest = Seat(client, client.post("/api/session/join", json={
        "join_code": host.join_code, "player_name": "Bard"}).json())
    guest.make_character("bard", level=3, subclass="lore")
    assert guest.setting("cutting_words") == "ask"  # it costs a die
    wanted = {"reaction": "cutting_words", "mode": "auto"}
    assert guest.call("PATCH", path, json=wanted).status_code == 200
    assert guest.setting("cutting_words") == "auto"


def test_the_switch_for_throwing_missiles_back_is_for_monks(client):  # noqa: F811
    host = host_game(client)
    path = "/api/character/reactions"
    refused = host.call("PATCH", path, json={"reaction": "throw_back", "mode": "auto"})
    assert refused.status_code == 422 and "no such reaction" in refused.text
    guest = Seat(client, client.post("/api/session/join", json={
        "join_code": host.join_code, "player_name": "Monk"}).json())
    guest.make_character("monk", level=3, subclass="open_hand")
    assert guest.setting("throw_back") == "ask"
    assert guest.setting("deflect_missiles") == "auto"  # it costs nothing
    wanted = {"reaction": "throw_back", "mode": "off"}
    assert guest.call("PATCH", path, json=wanted).status_code == 200
    assert guest.setting("throw_back") == "off"


def test_told_matches_the_choices():
    for key in ("favored_enemy", "favored_terrain", "ancestor", "boon"):
        assert key in CHOICES
    assert features.told(made("fighter")) == []


# --- swapping --------------------------------------------------------------------------

def offer(character, kind):
    found = next((s for s in swaps(character) if s["key"] == kind), None)
    return found and tuple({o["key"] for o in found[side]} for side in ("out", "into"))


CASTERS = [(c.key, s.key) for c in CLASSES.values() if c.caster
           for s in SUBCLASSES.values() if s.class_name == c.key]


@pytest.mark.parametrize(("class_name", "subclass"), CASTERS)
@pytest.mark.parametrize("level", [2, 5])
def test_every_caster_swaps_one_spell_a_level(class_name, subclass, level):
    character = made(class_name, subclass, level)
    out, into = offer(character, "spell")
    assert not out & set(given(character)) and not into & set(character.spells)
    assert all(SPELLS[s].level for s in out | into)
    old, new, count = min(out), max(into), len(character.spells)
    assert SPELLS[new].name in swap(character, "spell", old, new)
    assert new in character.spells and old not in character.spells
    assert len(character.spells) == count
    with pytest.raises(RuleError, match="nothing to swap"):
        swap(character, "spell", new, old)
    settle(character)
    assert old not in character.spells
    if level == 2:
        character.level = 3
        assert offer(character, "spell")


def test_who_has_no_spell_to_swap():
    assert swaps(made("fighter", level=5)) == []
    assert swaps(made("wizard", level=1)) == []


@pytest.mark.parametrize(("out", "into", "why"), [
    ("cure_wounds", "guiding_bolt", "Cure wounds cannot be given up"),  # of the life domain
    ("CANTRIP", "guiding_bolt", "cannot be given up"),
    ("fireball", "guiding_bolt", "cannot be given up"),  # not known
    ("OWN", "fireball", "not on offer"),  # of another class
    ("OWN", "spirit_guardians", "not on offer"),  # too high a level
    ("OWN", "KNOWN", "not on offer"), ("OWN", "sacred_flame", "not on offer"),
])
def test_a_swap_that_is_refused(out, into, why):
    cleric = made("cleric", "life", 2)
    own = [s for s in cleric.spells if SPELLS[s].level and s not in given(cleric)]
    cantrip = next(s for s in cleric.spells if not SPELLS[s].level)
    names = {"OWN": own[0], "KNOWN": own[1], "CANTRIP": cantrip}
    before = cleric.model_dump()
    with pytest.raises(RuleError, match=why):
        swap(cleric, "spell", names.get(out, out), names.get(into, into))
    assert cleric.model_dump() == before


def test_giving_up_shield_switches_it_off():
    wizard = made("wizard", level=2)
    wizard.spells = [*[s for s in wizard.spells if s != "shield"], "shield"]
    wizard.reactions = {**wizard.reactions, "shield": "auto"}
    swap(wizard, "spell", "shield", min(offer(wizard, "spell")[1]))
    assert "shield" not in wizard.reactions


def test_a_warlock_swaps_an_invocation():
    warlock = made("warlock", "fiend", 2, invocations=["agonizing_blast", "devils_sight"])
    assert offer(warlock, "invocations") is None  # from the next level on
    warlock.level = 3
    assert "thirsting_blade" not in offer(warlock, "invocations")[1]
    assert "mire_the_mind" not in offer(warlock, "invocations")[1]
    told = swap(warlock, "invocations", "devils_sight", "thief_of_five_fates")
    assert told == "Ada takes up Thief of Five Fates in place of Devil's Sight"
    assert warlock.picked("invocations") == ["agonizing_blast", "thief_of_five_fates"]
    assert offer(warlock, "invocations") is None and offer(warlock, "spell")
    warlock.level = 5
    assert {"mire_the_mind", "sign_of_ill_omen"} <= offer(warlock, "invocations")[1]
    assert "thirsting_blade" not in offer(warlock, "invocations")[1]
    choose(warlock, "boon", ["blade"])
    assert "thirsting_blade" in offer(warlock, "invocations")[1]


def test_beguiling_influence_takes_back_only_what_it_brought():
    warlock = made("warlock", "fiend", 2)
    warlock.skills = ["arcana", "deception"]
    choose(warlock, "invocations", ["beguiling_influence", "devils_sight"])
    assert warlock.skills == ["arcana", "deception", "persuasion"]
    warlock.level = 3
    swap(warlock, "invocations", "beguiling_influence", "agonizing_blast")
    assert warlock.skills == ["arcana", "deception"]
    warlock.level = 4
    swap(warlock, "invocations", "devils_sight", "beguiling_influence")
    assert "persuasion" in warlock.skills


def test_an_older_warlock_keeps_beguiling_influence():
    warlock = made("warlock", "fiend", 5)
    warlock.features = {"boon": ["blade"],
                        "invocations": ["beguiling_influence", "devils_sight", "misty_visions"]}
    assert offer(warlock, "invocations")[0] == {"devils_sight", "misty_visions"}


def test_swapping_over_the_network(client, fake):  # noqa: F811
    host = host_game(client, "warlock")
    path, body = "/api/character/swap", {"kind": "spell", "out": "hex", "into": "bane"}
    assert host.character()["swaps"] == []  # not at the first level
    assert client.post(path, json=body).status_code == 401
    assert host.call("POST", path, json={**body, "kind": "style"}).status_code == 422
    assert host.call("POST", path, json={**body, "extra": 1}).status_code == 422
    refused = host.call("POST", path, json=body)
    assert refused.status_code == 422 and "nothing to swap" in refused.text
    fake.script = [spawn("goblin"), Step(text="A goblin appears.")]
    host.act()
    refused = host.call("POST", path, json=body)
    assert refused.status_code == 409 and "Finish the fight" in refused.text
