"""The character creator: previewing a sheet and the suggested picks."""

import pytest

from app.rules.creation import Choices, create_character, spell_options
from app.rules.data import ABILITIES, CLASSES, SKILLS, SUBCLASSES
from app.rules.equipment import SHOP, STARTING_BUDGET_CP
from app.rules.presets import PRESETS
from app.rules.spells import SPELLS
from tests.conftest import auto_choices
from tests.test_game import client, fake, host_game  # noqa: F401  (pytest fixtures)
from tests.test_game import Seat


def test_a_preview_is_the_sheet_you_get_and_saves_nothing(client, fake):  # noqa: F811
    joined = client.post("/api/session/new", json={"title": "Crypt", "player_name": "Host"})
    seat = Seat(client, joined.json())
    body = {"name": "Ada", **auto_choices("wizard", 3)}
    early = seat.call("POST", "/api/character/preview", json=body)
    assert early.status_code == 422 and "Roll" in early.json()["detail"]
    assert seat.call("POST", "/api/character/rolls").status_code == 201
    before = seat.state()

    preview = seat.call("POST", "/api/character/preview", json=body)
    assert preview.status_code == 200, preview.text
    after = seat.state()
    assert after["characters"] == [] and after["version"] == before["version"]

    made = seat.call("POST", "/api/character", json=body)
    assert made.status_code == 201, made.text

    def comparable(sheet):  # ids are made anew for every build
        return {**sheet, "id": "", "items": [{**i, "id": ""} for i in sheet["items"]]}

    assert comparable(preview.json()) == comparable(made.json())

    wrong = seat.call("POST", "/api/character/preview", json={**body, "skills": []})
    assert wrong.status_code == 422


def _filled(wanted, options, count):
    """As the creator does it: the suggestions that are allowed, then whatever is left."""
    allowed = [k for k in wanted if k in options]
    return [*allowed, *(o for o in options if o not in allowed)][:count]


def test_every_class_has_a_suggestion():
    assert set(PRESETS) == set(CLASSES)


@pytest.mark.parametrize("level", [1, 2, 3, 4, 5])
@pytest.mark.parametrize("key", CLASSES)
def test_every_suggestion_builds_a_character(key, level):
    preset, rules = PRESETS[key], CLASSES[key]
    assert sorted(preset.abilities) == sorted(ABILITIES)
    assert set(preset.skills) <= set(rules.skill_options) <= set(SKILLS)
    assert sum(SHOP[k].cost_cp * n for k, n in preset.gear.items()) <= STARTING_BUDGET_CP
    for item in (SHOP[k] for k in (*preset.gear, *preset.masteries)):
        if item.item_type == "weapon":
            assert rules.is_proficient(item.properties), item.key
        if item.item_type == "armor":
            assert item.properties["armor"] in rules.armor, item.key
    for spell in (*preset.cantrips, *preset.spells):
        assert key in SPELLS[spell].classes, spell

    choices = auto_choices(key, level)
    cantrips, levelled = spell_options(rules, level, SUBCLASSES[choices["subclass"]])
    picked = []
    if rules.caster:
        picked = [
            *_filled(preset.cantrips, cantrips, rules.cantrips[level - 1]),
            *_filled(preset.spells, levelled, rules.prepared[level - 1]),
        ]
    built = create_character(
        character_id="c", player_id="p", name="Ada", rolled=[15, 14, 13, 12, 10, 8],
        choices=Choices(**{
            **choices,
            "assignment": {a: i for i, a in enumerate(preset.abilities)},
            "masteries": list(preset.masteries), "spells": picked,
            "purchases": [{"item": k, "quantity": n} for k, n in preset.gear.items()],
        }),
    )
    assert built.level == level and set(picked) <= set(built.spells)
    assert len(preset.masteries) == rules.mastery_count
