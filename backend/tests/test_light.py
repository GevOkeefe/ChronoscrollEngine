"""Light and dark: who carries a light, who sees without, whom the sun hurts, and what a light
in the dark gives away. Also ambushers who are still out of sight as the fight begins."""

import pytest

from app.game import combat, light, prose
from app.game.engine import GameState, Intent
from app.game.hiding import TRIED
from app.game.place import LIGHTS, Place, settle
from app.game.prompt_state import state_json
from app.game.travel import resolve_travel
from app.llm.base import Step
from app.rules import srd
from app.rules.creation import TORCHES
from app.rules.data import MONSTERS
from app.rules.light import SEE_IN_DARK, has_light, sees_in_dark
from app.rules.origins import RACES
from app.rules.presets import PRESETS
from tests.test_ambush import fight as encounter
from tests.test_ambush import party, sneak, told
from tests.test_features import made
from tests.test_game import client, fake, host_game, join, spawn  # noqa: F401  (fixtures)
from tests.test_hiding import acts, dice, fight
from tests.test_journal import play, until
from tests.test_rules import hero
from tests.test_talents import foe


def among(turn, kind="dark", torch=False, sighted=()):
    """The party in this light; humans, except for the `sighted`."""
    turn.state.encounter.light = kind
    for character in turn.state.characters.values():
        character.race = "dwarf" if character.id in sighted else "human"
        character.spells = []
        character.items = [i for i in character.items if i.item_type == "weapon"]
    if torch:
        turn.actor.add_item("Torch", 2, "gear", {})
    return turn


# --- the data ---------------------------------------------------------------------

def test_the_races_that_see_in_the_dark():
    record = next(t for t in srd.load("Traits") if t["index"] == "darkvision")
    assert {r["index"].replace("-", "_") for r in record["races"]} == SEE_IN_DARK
    assert SEE_IN_DARK <= set(RACES)


def test_creatures_that_see_in_the_dark_or_shun_the_sun():
    assert MONSTERS["goblin"].sees_in_dark and MONSTERS["gray-ooze"].sees_in_dark
    assert not MONSTERS["bandit"].sees_in_dark and not MONSTERS["wolf"].sees_in_dark
    assert {k for k, m in MONSTERS.items() if m.shuns_sun} >= {
        "kobold", "drow", "duergar", "specter", "shadow", "wight", "wraith"}
    assert not MONSTERS["goblin"].shuns_sun
    assert [k for k, m in MONSTERS.items() if m.hiding.shade] == ["shadow"]


@pytest.mark.parametrize(("name", "shines"), [
    ("Torch", True), ("Torches", True), ("Lantern", True), ("Lantern, hooded", True),
    ("Explorer's Pack", True), ("Lamp", True), ("Rope", False), ("Lamp oil", False),
    ("Torchlit Map", False),
])
def test_what_gives_light(name, shines):
    one = hero(items=[])
    one.spells = []
    one.add_item(name, 1, "gear", {})
    assert has_light(one) is shines


def test_everybody_starts_with_a_light():
    for key in PRESETS:
        torches = [i.quantity for i in made(key).items if i.name == "Torch"]
        assert has_light(made(key)) and torches in ([], [TORCHES]), key


def test_cantrips_give_light_too():
    one = hero(items=[])
    one.spells = ["light"]
    assert has_light(one)


def test_goggles_and_invocations_open_the_dark():
    one = hero()
    one.race = "human"
    assert not sees_in_dark(one)
    one.add_item("Goggles of Night", 1, "gear", {})
    one.find_item("Goggles of Night").worn = True
    assert sees_in_dark(one)
    other = hero()
    other.race, other.class_name = "human", "warlock"
    other.features = {"invocations": ["devils_sight"]}
    assert sees_in_dark(other)


# --- attacks ----------------------------------------------------------------------

def modes(turn):
    goblin = foe(turn)
    return turn.attack_mode(goblin.id, turn.actor), turn.enemy_attack_mode(goblin, "c1")


def test_while_nobody_knows_nothing_changes():
    assert modes(among(fight("goblin"), "")) == ("none", "none")
    assert modes(among(fight("kobold"), "lit")) == ("none", "none")


def test_without_light_people_grope():
    assert modes(among(fight("goblin"))) == ("disadvantage", "advantage")
    assert modes(among(fight("goblin"), torch=True)) == ("none", "none")
    assert modes(among(fight("goblin"), sighted=("c1",))) == ("none", "none")


def test_creatures_that_need_light_have_their_own():
    assert modes(among(fight("bandit"))) == ("none", "none")
    assert modes(among(fight("goblin", "bandit"))) == ("none", "none")


def test_a_light_that_is_out_helps_nobody():
    turn = among(fight("goblin"), torch=True)
    turn.turn_light(False)
    assert modes(turn) == ("disadvantage", "advantage")
    assert turn.log[-2:] == ["Ada puts out the light", "Ada and Ally 1 cannot see in the dark"]
    turn.turn_light(True)
    assert modes(turn) == ("none", "none") and turn.log[-1] == "Ada lights the way again"


def test_the_dead_carry_no_light():
    turn = among(fight("goblin", allies=1), torch=True)
    turn.actor.hp, turn.actor.death_failures = 0, 3
    assert light.bearer(turn.state) is None


def test_the_sun_hurts_some():
    assert modes(among(fight("kobold"), "sun")) == ("none", "disadvantage")
    assert modes(among(fight("goblin"), "sun")) == ("none", "none")


def test_a_spell_aimed_in_the_dark():
    turn = among(fight("goblin", class_name="wizard"))
    turn.actor.spells = ["fire_bolt"]
    dice(turn, 19, 2, fallback=1)  # the lower one counts
    turn.cast("fire_bolt", 0, foe(turn).id)
    assert "misses" in turn.log[-1]


def test_shadows_do_not_hide_in_the_sun():
    turn = among(fight("shadow", allies=1), "sun")
    assert not acts(turn, 2, 2, 19).hidden
    turn = among(fight("shadow", allies=1), "lit")
    assert acts(turn, 2, 19).hidden


# --- noticing ---------------------------------------------------------------------

def test_the_dark_dulls_the_watch():
    turn = among(party(), sighted=("c1",))
    lit = among(party(), "lit")._watch()[0]
    assert turn._watch()[0] == lit - 5
    assert light.groping(turn.state) == []


def test_a_search_in_the_dark_is_harder():
    turn = among(party())
    dice(turn, 15, 3)
    turn.resolve_intent(Intent(type="check", skill="perception"))
    assert "15" in turn.log[-1] and "3" in turn.log[-1] and "disadvantage" in turn.log[-1]


def test_a_light_gives_the_party_away():
    turn = among(party(20), torch=True)
    sneak(turn)
    assert told(turn, "can be seen from afar")
    line = turn.bring_in("goblin")
    assert "noticed the party coming" in line and "a light in the dark" in line
    combat.sync(turn)
    assert not encounter(turn).surprised and "hidden" not in turn.actor.effects
    assert "light in the dark" not in prose.tell(turn.log)


def test_in_the_dark_they_come_unseen():
    turn = among(party(20), torch=True)
    turn.turn_light(False)
    sneak(turn)
    assert "taken by surprise" in turn.bring_in("goblin")


# --- ambushers out of sight -------------------------------------------------------

def test_half_of_the_ambushers_are_not_seen_at_first():
    turn = party(20, size=3)
    turn.spawn_enemy("goblin")
    encounter(turn).enemies = []
    assert "taken by surprise" in turn.bring_in("goblin", None, 4)
    away = turn.lost_from_sight()
    assert 1 <= len(away) <= max(1, len(turn.living_enemies()) // 2)
    assert all(TRIED in e.spent for e in away)
    assert turn.enemy_attack_mode(away[0], "c1") == "advantage"
    acts_first = away[0]
    dice(turn, 2)
    turn.enemy_turn(acts_first.id, "c1")
    assert not acts_first.hidden


def test_who_surprises_nobody_is_in_plain_sight():
    turn = party(1, size=3)
    assert "nobody taken by surprise" in turn.bring_in("goblin", None, 2)
    assert turn.lost_from_sight() == []


def test_one_against_one_the_ambusher_comes_out():
    turn = party(20)
    assert "taken by surprise" in turn.bring_in("goblin")
    assert turn.lost_from_sight() == []


def test_statues_stood_in_plain_sight():
    turn = party(20, size=4)
    for c in turn.state.characters.values():
        c.level = 5
    assert "taken for" in turn.bring_in("gargoyle")
    assert turn.lost_from_sight() == []


# --- the place --------------------------------------------------------------------

def test_underground_it_is_dark_unless_people_say_otherwise():
    inn = Place(kind="settlement", name="the inn", light="lit")
    mine = {"place": "the mine", "kind": "underground", "light": "sun"}
    now = settle(inn, mine, 4)
    assert now.light == "dark"
    corrected = Place(kind="underground", name="the mine", light="lit")
    assert settle(corrected, mine, 5).light == "lit"
    assert settle(now, {"place": "a road", "kind": "road", "light": "sun"}, 6).light == "sun"


@pytest.mark.parametrize("odd", ["moon", None, 7, ["sun"]])
def test_an_odd_light_is_no_light(odd):
    data = {"place": "a road", "kind": "road", "light": odd}
    assert settle(Place(), data, 1).light == ""
    assert settle(Place(), {"place": "a road", "kind": "road"}, 1).light == ""


def test_places_from_older_games():
    old = Place.model_validate({"kind": "road", "name": "", "through": 3})
    assert old.light == "" and "light" not in old.view()
    state = party().state.model_dump()
    del state["encounter"]["light"], state["encounter"]["doused"]
    assert GameState.model_validate(state).encounter.light == ""


def test_a_trip_brings_its_own_light():
    turn = party(size=2)
    inn, mine = Place(kind="settlement", name="the inn"), Place(kind="underground", name="a mine")
    resolve_travel(turn, inn, mine, "never")
    assert turn.state.encounter.light == "dark"


@pytest.mark.parametrize(("kind", "torch", "words"), [
    ("", False, None), ("sun", False, "daylight"), ("lit", False, "lamps, fires or moonlight"),
    ("dark", True, "dark, but Ada has a light"),
    ("dark", False, "dark and without any light: Ada, Ally 1 cannot see"),
])
def test_what_the_model_is_told(kind, torch, words):
    told_ = state_json(among(fight("goblin"), kind, torch))
    assert (f'"light":"{words}"' in told_) if words else '"light"' not in told_


# --- the game ---------------------------------------------------------------------

def light_of(seat, lit):
    return seat.call("PUT", f"/api/session/{seat.session_id}/light", json={"lit": lit})


def test_putting_the_light_out_and_on(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    assert host.state()["light"] is None and light_of(host, False).status_code == 409
    fake.place = {"place": "the old mine", "kind": "underground", "light": "dark"}
    play(host, 1, fake)
    until(lambda: host.state()["place"])
    shown = host.state()["light"]
    assert shown["bearer"] and not shown["doused"] and shown["blind"] == []
    assert light_of(host, True).status_code == 409
    after = light_of(guest, False).json()
    assert after["light"]["doused"] and "puts out the light" in after["turns"][-1]["narrative"]
    # Somewhere else it burns again by itself.
    path = f"/api/session/{host.session_id}/place"
    moved = host.call("PATCH", path, json={"kind": "road", "light": "sun"}).json()
    assert moved["place"]["light"] == "sun" and moved["light"] is None
    back = host.call("PATCH", path, json={"kind": "underground"}).json()
    assert back["place"]["light"] == "dark"
    assert host.call("PATCH", path, json={"kind": "road", "light": "moon"}).status_code == 422


def test_nobody_puts_out_what_nobody_has(client, fake, monkeypatch):  # noqa: F811
    from app.game import place_keeper
    host = host_game(client)
    fake.place = {"place": "the old mine", "kind": "underground", "light": "dark"}
    play(host, 1, fake)
    until(lambda: host.state()["place"])
    monkeypatch.setattr(place_keeper, "bearer", lambda state: None)
    refused = light_of(host, False)
    assert refused.status_code == 409 and "Nobody has a light" in refused.text


def test_in_a_fight_only_on_ones_own_turn(client, fake):  # noqa: F811
    host = host_game(client)
    guest = join(client, host)
    fake.place = {"place": "the old mine", "kind": "underground", "light": "dark"}
    play(host, 1, fake)
    until(lambda: host.state()["place"])
    fake.script = [spawn("goblin"), Step(text="A goblin appears.")]
    host.act("I walk on")
    encounter_ = host.state()["encounter"]
    up = encounter_["order"][encounter_["current"]]["id"]
    seats = {host.character()["id"]: host, guest.character()["id"]: guest}
    waiting = next(seat for key, seat in seats.items() if key != up)
    assert light_of(waiting, False).status_code == 409
    assert light_of(seats[up], False).status_code == 200


def test_the_same_lights_are_known_everywhere():
    from typing import get_args

    from app.schemas import PlaceSelection
    assert set(get_args(PlaceSelection.model_fields["light"].annotation)) == {"", *LIGHTS}
