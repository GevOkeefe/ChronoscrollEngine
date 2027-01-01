"""Choosing class features: what a character still has to choose, and making the choice.

A choice is made once and never changed. Characters made before a choice existed are asked
for it like new ones.
"""

from app.rules.character import Character, RuleError
from app.rules.data import SKILLS
from app.rules.features import BEGUILING, CHOICES, LAND_SPELLS, STYLES_OF, Choice, Option
from app.rules.spells import SPELLS


def _owed(character: Character, choice: Choice) -> int:
    """How many picks the character's class and level give for this choice, in all."""
    steps = [
        *choice.gained.get(character.class_name, ()),
        *choice.gained.get(f"{character.class_name}/{character.subclass}", ()),
    ]
    return max((count for level, count in steps if character.level >= level), default=0)


def _cantrips(character: Character, class_name: str = "") -> list[Option]:
    known = {*character.spells, *character.feat_spells}
    return [
        Option(s.key, s.name) for s in SPELLS.values()
        if s.level == 0 and s.key not in known and (not class_name or class_name in s.classes)
    ]


def _options(character: Character, choice: Choice) -> list[Option]:
    """What may be picked now, without what has been picked before."""
    made = character.picked(choice.key)
    if choice.key == "expertise":
        found = [
            Option(s, s.replace("_", " ").capitalize()) for s in SKILLS if s in character.skills
        ]
    elif choice.key == "tome_cantrips":
        found = _cantrips(character)
    elif choice.key == "land_cantrip":
        found = _cantrips(character, "druid")
    else:
        found = list(choice.options)
    if choice.key == "style":
        found = [o for o in found if o.key in STYLES_OF[character.class_name]]
    if choice.key == "invocations":
        blocked = set()
        if character.level < 5 or not character.chose("boon", "blade"):
            blocked.add("thirsting_blade")
        if set(BEGUILING) <= set(character.skills):
            blocked.add("beguiling_influence")
        found = [o for o in found if o.key not in blocked]
    return [o for o in found if o.key not in made]


def pending(character: Character) -> list[dict]:
    """The choices still to be made, in order, each with its options."""
    waiting = []
    for choice in CHOICES.values():
        if choice.key == "tome_cantrips" and not character.chose("boon", "tome"):
            continue
        owed = _owed(character, choice) - len(character.picked(choice.key))
        if owed <= 0:
            continue
        options = _options(character, choice)
        count = min(owed, len(options))
        if not count:
            continue
        if choice.key == "invocations" and any(w["key"] == "boon" for w in waiting):
            continue  # the boon decides what is offered
        waiting.append({
            "key": choice.key, "label": choice.label, "about": choice.about, "count": count,
            "options": [{"key": o.key, "label": o.label, "text": o.text} for o in options],
        })
    return waiting


def choose(character: Character, key: str, picks: list[str]) -> str:
    """Make one of the waiting choices. Returns a line that says what was chosen."""
    if character.status == "dead":
        raise RuleError(f"{character.name} is dead")
    choice = next((c for c in pending(character) if c["key"] == key), None)
    if choice is None:
        raise RuleError(f"{character.name} has nothing to choose there")
    labels = {o["key"]: o["label"] for o in choice["options"]}
    if len(picks) != choice["count"] or len(set(picks)) != len(picks):
        raise RuleError(f"{choice['label']}: choose exactly {choice['count']}")
    if unknown := [p for p in picks if p not in labels]:
        raise RuleError(f"{choice['label']}: {', '.join(unknown)} is not on offer")
    character.features = {**character.features, key: [*character.picked(key), *picks]}
    if key in ("tome_cantrips", "land_cantrip"):
        character.spells = [*character.spells, *picks]
    if "beguiling_influence" in picks:
        character.skills = sorted({*character.skills, *BEGUILING})
    settle(character)
    character.armor_class = character.unarmored_class()  # Defense
    return f"{character.name} chooses {choice['label']}: {', '.join(labels[p] for p in picks)}"


def settle(character: Character) -> None:
    """Give the character what their subclass and choices bring by now, and take nothing away.

    Done whenever a character is made, advances, chooses or is loaded, so that characters
    from before a feature existed catch up. Doing it twice changes nothing.
    """
    due = list(character.subclass_spells())
    for land in character.picked("land"):
        due += [s for level, spells in LAND_SPELLS[land].items()
                if character.level >= level for s in spells]
    if character.chose("boon", "chain"):
        due.append("find_familiar")
    new = [s for s in dict.fromkeys(due) if s in SPELLS and s not in character.spells]
    if new:
        character.spells = [*character.spells, *new]
    if character.has("draconic_resilience"):
        if "draconic" not in character.languages:
            character.languages = [*character.languages, "draconic"]
        character.armor_class = character.unarmored_class()
