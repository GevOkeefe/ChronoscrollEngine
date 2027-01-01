"""Choosing class features: what a character still has to choose, and making the choice.

A choice is made once. Characters made before a choice existed are asked for it like new
ones. Only a spell and an invocation can be swapped for another, once at each level.
"""

from app.rules.character import Character, RuleError
from app.rules.data import SKILLS, max_spell_level
from app.rules.features import BEGUILING, CHOICES, LAND_SPELLS, STYLES_OF, Choice, Option
from app.rules.spells import SPELLS

FROM_LEVEL_5 = {"thirsting_blade", "mire_the_mind", "sign_of_ill_omen"}
SWAPS_FROM = {"spell": 2, "invocations": 3}  # the level of the first swap
# Kept among the chosen features: the levels at which a swap was made, and the skills that
# Beguiling Influence brought.
_SWAPPED, _BEGUILED = "swapped_{}", "beguiled"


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
        blocked = set(FROM_LEVEL_5) if character.level < 5 else set()
        if not character.chose("boon", "blade"):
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
    _beguile(character, picks)
    settle(character)
    character.armor_class = character.unarmored_class()  # Defense
    return f"{character.name} chooses {choice['label']}: {', '.join(labels[p] for p in picks)}"


def _beguile(character: Character, picks: list[str]) -> None:
    if "beguiling_influence" in picks:
        new = [s for s in BEGUILING if s not in character.skills]
        character.features = {**character.features, _BEGUILED: new}
        character.skills = sorted([*character.skills, *new])


def swaps(character: Character) -> list[dict]:
    """What may be given up for something else at this level. Spells come as bare keys."""
    offers = []
    for kind, (out, into) in (("spell", _spell_swap(character)),
                              ("invocations", _invocation_swap(character))):
        used = str(character.level) in character.picked(_SWAPPED.format(kind))
        if out and into and not used and character.level >= SWAPS_FROM[kind]:
            offers.append({"key": kind, "out": out, "into": into})
    return offers


def _spell_swap(character: Character) -> tuple[list[dict], list[dict]]:
    rules, fixed = character.rules, given(character)
    highest = max_spell_level(rules.caster, character.level)
    known = {*character.spells, *character.feat_spells}
    out = [s for s in character.spells if SPELLS[s].level and s not in fixed]
    into = [s.key for s in SPELLS.values()
            if rules.key in s.classes and 0 < s.level <= highest and s.key not in known]
    return [{"key": s} for s in out], [{"key": s} for s in into]


def _invocation_swap(character: Character) -> tuple[list[dict], list[dict]]:
    choice = CHOICES["invocations"]
    made = character.picked("invocations")
    # Of the older ones nobody knows which skills this invocation brought.
    lasting = set() if _BEGUILED in character.features else {"beguiling_influence"}
    out = [o for o in choice.options if o.key in made and o.key not in lasting]
    into = _options(character, choice) if made else []
    return tuple([{"key": o.key, "label": o.label, "text": o.text} for o in options]
                 for options in (out, into))


def swap(character: Character, kind: str, out: str, into: str) -> str:
    """Give up a spell or an invocation for another. Returns a line that says so."""
    if character.status == "dead":
        raise RuleError(f"{character.name} is dead")
    offer = next((o for o in swaps(character) if o["key"] == kind), None)
    if offer is None:
        raise RuleError(f"{character.name} has nothing to swap there at this level")
    for key, side, why in ((out, "out", "cannot be given up"), (into, "into", "is not on offer")):
        if key not in {o["key"] for o in offer[side]}:
            raise RuleError(f"{key.replace('_', ' ').capitalize()} {why}")
    mark = _SWAPPED.format(kind)
    character.features = {
        **character.features, mark: [*character.picked(mark), str(character.level)]}
    if kind == "spell":
        character.spells = [into if s == out else s for s in character.spells]
        if out == "shield":
            character.auto_shield = False
        if out == "counterspell":
            character.auto_counterspell = False
        return f"{character.name} learns {SPELLS[into].name} in place of {SPELLS[out].name}"
    character.features = {**character.features, kind: [
        into if i == out else i for i in character.picked(kind)]}
    if out == "beguiling_influence":
        brought = character.picked(_BEGUILED)
        character.skills = [s for s in character.skills if s not in brought]
        character.features = {k: v for k, v in character.features.items() if k != _BEGUILED}
    _beguile(character, [into])
    labels = {o.key: o.label for o in CHOICES[kind].options}
    return f"{character.name} takes up {labels[into]} in place of {labels[out]}"


def given(character: Character) -> list[str]:
    """Spells that come from the subclass, the land or the pact, not from a pick."""
    found = list(character.subclass_spells())
    for land in character.picked("land"):
        found += [s for level, spells in LAND_SPELLS[land].items()
                  if character.level >= level for s in spells]
    if character.chose("boon", "chain"):
        found.append("find_familiar")
    return [s for s in dict.fromkeys(found) if s in SPELLS]


def settle(character: Character) -> None:
    """Give the character what their subclass and choices bring by now, and take nothing away.

    Done whenever a character is made, advances, chooses or is loaded, so that characters
    from before a feature existed catch up. Doing it twice changes nothing.
    """
    new = [s for s in given(character) if s not in character.spells]
    if new:
        character.spells = [*character.spells, *new]
    if character.has("draconic_resilience"):
        if "draconic" not in character.languages:
            character.languages = [*character.languages, "draconic"]
        character.armor_class = character.unarmored_class()
