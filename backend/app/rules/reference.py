"""The in-game rulebook: every data file in a readable form.

Text uses a little Markdown (headings, bold, lists, tables), which the browser draws.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import cache, partial

from app.rules import gear, srd
from app.rules.data import CLASSES, MAX_LEVEL, SUBCLASSES
from app.rules.items import equipment_records, item_facts
from app.rules.origins import ALIGNMENTS, LANGUAGES, RACES
from app.rules.spells import spell_facts
from app.rules.srd import key_for

_ABILITIES = (
    "strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma",
)
# The app's names where they differ from the data's.
_SUBRACES = {
    "hill_dwarf": "hill-dwarf", "high_elf": "high-elf",
    "lightfoot": "lightfoot-halfling", "rock_gnome": "rock-gnome",
}
_SUBCLASSES = {"evoker": "evocation"}


# --- turning data into words ------------------------------------------------

def _label(key: str) -> str:
    return key.replace("_", " ").capitalize()


def phrase(value) -> str:
    """Any piece of the data as one line."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return "; ".join(filter(None, map(phrase, value)))
    if not isinstance(value, dict):
        return str(value)
    if "option_type" in value:
        return _option(value)
    if "choose" in value and "from" in value:
        return _choice(value)
    if "name" in value and set(value) <= {"index", "name"}:
        return value["name"]
    return ", ".join(
        f"{_label(k).lower()} {phrase(v)}"
        for k, v in value.items()
        if k != "index" and v not in ([], {}, "", None)
    )


def _option(option: dict) -> str:
    kind = option["option_type"]
    if kind == "reference":
        return phrase(option["item"])
    if kind == "counted_reference":
        needs = option.get("prerequisites")
        extra = f" (needs {phrase(needs)})" if needs else ""
        return f"{option['count']} × {phrase(option['of'])}{extra}"
    if kind == "choice":
        return phrase(option["choice"])
    if kind == "multiple":
        return " and ".join(map(phrase, option["items"]))
    if kind == "action":
        return f"{option['count']} × {option['action_name']}"
    if kind == "string":
        return option["string"]
    if kind == "ideal":
        return option["desc"]
    return phrase({k: v for k, v in option.items() if k != "option_type"})


def _choice(choice: dict) -> str:
    source, count = choice["from"], choice["choose"]
    if source["option_set_type"] == "options_array":
        return f"choose {count} of: {' / '.join(map(phrase, source['options']))}"
    if source["option_set_type"] == "equipment_category":
        return f"choose {count} from {source['equipment_category']['name']}"
    return f"choose {count} {choice.get('type', '')}".strip()


def _fields(record: dict, skip: Iterable[str] = ()) -> list[str]:
    """Every remaining field of a record as a labelled line."""
    hidden = {"index", "name", "desc", "description", *skip}
    return [
        f"**{_label(key)}:** {phrase(value)}"
        for key, value in record.items()
        if key not in hidden and value not in ([], {}, "", None)
    ]


def _plain(record: dict, skip: Iterable[str] = ()) -> str:
    return "\n".join(filter(None, [*_fields(record, skip), srd.text(record)]))


def _usage(usage: dict) -> str:
    """How often a monster may do something, as stat blocks put it."""
    kind = usage["type"]
    if kind == "recharge on roll":
        low, high = usage["min_value"], int(usage["dice"].split("d")[1])
        return f"Recharge {low}" if low == high else f"Recharge {low}-{high}"
    if kind == "per day":
        return f"{usage['times']}/day"
    if kind == "recharge after rest":
        return f"Recharges after a {' or '.join(usage['rest_types'])} rest"
    return phrase(usage)


def _named(entries: list[dict]) -> list[str]:
    """Monster traits and actions: a name, any limit on its use, and what it does."""
    lines = []
    for entry in entries:
        usage = f" ({_usage(entry['usage'])})" if "usage" in entry else ""
        lines.append(f"**{entry['name']}{usage}.** {entry.get('desc', '')}")
    return lines


def _challenge(value: float) -> str:
    return {0.125: "1/8", 0.25: "1/4", 0.5: "1/2"}.get(value, f"{value:g}")


def _monster(m: dict) -> str:
    kind = f"{m['size']} {m['type']}"
    if m.get("subtype"):
        kind += f" ({m['subtype']})"
    armor = "; ".join(
        f"{a['value']} ({a['type']}"
        + (f": {phrase(a['armor'])}" if "armor" in a else "")
        + (f": {phrase(a['spell'])}" if "spell" in a else "")
        + (f": {phrase(a['condition'])}" if "condition" in a else "")
        + ")" + (f" {a['desc']}" if a.get("desc") else "")
        for a in m["armor_class"]
    )
    lines = [
        f"*{kind}, {m['alignment']}*",
        f"**Armor Class:** {armor}",
        f"**Hit Points:** {m['hit_points']} ({m['hit_points_roll']}; "
        f"hit dice {m['hit_dice']})",
        f"**Speed:** {phrase(m['speed'])}",
        " · ".join(f"{a[:3].upper()} {m[a]}" for a in _ABILITIES),
    ]
    proficiencies = [
        f"{p['proficiency']['name'].split(': ', 1)[-1]} {p['value']:+d}"
        + (" (save)" if "saving-throw" in p["proficiency"]["index"] else "")
        for p in m["proficiencies"]
    ]
    if proficiencies:
        lines.append(f"**Proficiencies:** {', '.join(proficiencies)}")
    for key in (
        "damage_vulnerabilities", "damage_resistances", "damage_immunities",
        "condition_immunities", "senses", "languages",
    ):
        if m.get(key):
            lines.append(f"**{_label(key)}:** {phrase(m[key])}")
    lines.append(
        f"**Challenge:** {_challenge(m['challenge_rating'])} ({m['xp']} XP), "
        f"proficiency bonus +{m['proficiency_bonus']}"
    )
    if m.get("forms"):
        lines.append(f"**Other forms:** {phrase(m['forms'])}")
    for key, title in (
        ("special_abilities", "Traits"), ("actions", "Actions"),
        ("reactions", "Reactions"), ("legendary_actions", "Legendary actions"),
    ):
        if m.get(key):
            lines += [f"### {title}", *_named(m[key])]
    if m.get("desc"):
        lines += ["### About", srd.text(m)]
    return "\n".join(lines)


def _spell(record: dict) -> str:
    lines = [
        *spell_facts(record),
        f"**Classes:** {phrase(record['classes'])}",
    ]
    if record.get("subclasses"):
        lines.append(f"**Subclasses:** {phrase(record['subclasses'])}")
    lines.append(srd.text(record))
    if record.get("higher_level"):
        lines += ["**At higher levels.**", *record["higher_level"]]
    lines += _fields(record, (
        "level", "school", "casting_time", "range", "components", "material", "duration",
        "concentration", "ritual", "classes", "subclasses", "higher_level",
    ))
    return "\n".join(lines)


def _equipment(record: dict) -> str:
    return "\n".join(filter(None, [*item_facts(record), srd.text(record)]))


@cache
def _traits() -> dict[str, dict]:
    return {t["index"]: t for t in srd.load("Traits")}


def _trait_lines(refs: list[dict]) -> list[str]:
    lines = []
    for ref in refs:
        trait = _traits()[ref["index"]]
        lines += [f"### {trait['name']}", srd.text(trait), *_fields(
            trait, ("races", "subraces")
        )]
    return lines


def _race(race: dict) -> str:
    lines = [*_fields(race, ("traits", "subraces")), *_trait_lines(race["traits"])]
    for subrace in srd.load("Subraces"):
        if subrace["race"]["index"] == race["index"]:
            lines += [
                f"## {subrace['name']}", srd.text(subrace),
                *_fields(subrace, ("race", "racial_traits")),
                *_trait_lines(subrace["racial_traits"]),
            ]
    return "\n".join(filter(None, lines))


def _features(owner: str, key: str) -> list[dict]:
    """Features of a class (without its subclasses') or of one subclass."""
    found = [
        f for f in srd.load("Features")
        if (
            f.get("subclass", {}).get("index") == key if owner == "subclass"
            else f["class"]["index"] == key and "subclass" not in f
        )
    ]
    return sorted(found, key=lambda f: f["level"])


def _levels(owner: str, key: str) -> list[str]:
    lines = []
    for row in srd.load("Levels"):
        if owner == "subclass":
            mine = row.get("subclass", {}).get("index") == key
        else:
            mine = row["class"]["index"] == key and "subclass" not in row
        if mine:
            details = _fields(row, ("level", "class", "subclass"))
            lines.append(f"- **Level {row['level']}** " + "; ".join(
                d.replace("**", "") for d in details
            ))
    return lines


def _feature_lines(features: list[dict]) -> list[str]:
    lines = []
    for feature in features:
        lines += [
            f"### Level {feature['level']}: {feature['name']}", srd.text(feature),
            *_fields(feature, ("level", "class", "subclass")),
        ]
    return lines


def _class(record: dict) -> str:
    lines = _fields(record, ("spellcasting", "subclasses"))
    lines.append(f"**Subclasses:** {phrase(record['subclasses'])}")
    casting = record.get("spellcasting")
    if casting:
        lines += ["## Spellcasting", *_fields(casting, ("info",))]
        for part in casting.get("info", []):
            lines += [f"### {part['name']}", srd.text(part)]
    index = record["index"]
    lines += ["## Levels", *_levels("class", index)]
    lines += ["## Features", *_feature_lines(_features("class", index))]
    return "\n".join(filter(None, lines))


def _subclass(record: dict) -> str:
    index = record["index"]
    lines = [*_fields(record), srd.text(record), "## Levels", *_levels("subclass", index)]
    lines += ["## Features", *_feature_lines(_features("subclass", index))]
    return "\n".join(filter(None, lines))


def _rule(record: dict) -> str:
    sections = {s["index"]: s for s in srd.load("Rule-Sections")}
    parts = [srd.text(record)]
    parts += [srd.text(sections[ref["index"]]) for ref in record["subsections"]]
    return "\n".join(parts)


# --- the sections -----------------------------------------------------------

@dataclass(frozen=True)
class Entry:
    name: str
    summary: str
    text: Callable[[], str]


def _magic_item(record: dict) -> str:
    works = gear.works(record["name"])
    return f"{_plain(record)}\n\n**In this game:** {works}" if works else _plain(record)


def _entries(
    records: Iterable[dict], render: Callable[[dict], str],
    summary: Callable[[dict], str] = lambda record: "",
) -> dict[str, Entry]:
    found: dict[str, Entry] = {}
    for record in records:
        key = record["index"]
        while key in found:
            key += "-again"
        found[key] = Entry(record["name"], summary(record), partial(render, record))
    return found


def _spell_summary(record: dict) -> str:
    level = f"level {record['level']}" if record["level"] else "cantrip"
    return f"{level} {record['school']['name'].lower()}"


@cache
def _sections() -> dict[str, tuple[str, dict[str, Entry]]]:
    simple = {
        "conditions": ("Conditions", "Conditions"),
        "skills": ("Skills", "Skills"),
        "abilities": ("Ability scores", "Ability-Scores"),
        "damage-types": ("Damage types", "Damage-Types"),
        "languages": ("Languages", "Languages"),
        "alignments": ("Alignments", "Alignments"),
        "magic-schools": ("Schools of magic", "Magic-Schools"),
        "weapon-properties": ("Weapon properties", "Weapon-Properties"),
    }
    sections = {
        "rules": ("Rules", _entries(srd.load("Rules"), _rule)),
        "monsters": ("Monsters", _entries(
            srd.load("Monsters"), _monster,
            lambda m: f"CR {_challenge(m['challenge_rating'])} {m['type']}",
        )),
        "spells": ("Spells", _entries(srd.load("Spells"), _spell, _spell_summary)),
        "equipment": ("Equipment", _entries(equipment_records(), _equipment)),
        "magic-items": ("Magic items", _entries(
            srd.load("Magic-Items"), _magic_item, lambda i: i["rarity"]["name"].lower(),
        )),
        "classes": ("Classes", _entries(srd.load("Classes"), _class)),
        "subclasses": ("Subclasses", _entries(
            srd.load("Subclasses"), _subclass, lambda s: s["class"]["name"],
        )),
        "races": ("Races", _entries(srd.load("Races"), _race)),
        "traits": ("Racial traits", _entries(srd.load("Traits"), _plain)),
        "backgrounds": ("Backgrounds", _entries(srd.load("Backgrounds"), _plain)),
        "feats": ("Feats", _entries(srd.load("Feats"), _plain)),
        "weapon-masteries": ("Weapon masteries", _entries(
            srd.load("Weapon-Mastery-Properties", "2024"), _plain,
        )),
    }
    for key, (title, data_file) in simple.items():
        sections[key] = (title, _entries(srd.load(data_file), _plain))
    return sections


@cache
def reference_index() -> list[dict]:
    result = []
    for key, (title, entries) in _sections().items():
        listed = [
            {"key": k, "name": e.name, "summary": e.summary} for k, e in entries.items()
        ]
        if key != "rules":  # the rules read in their own order
            listed.sort(key=lambda e: e["name"].lower())
        result.append({"key": key, "label": title, "entries": listed})
    return result


def reference_entry(section: str, key: str) -> dict | None:
    _, entries = _sections().get(section, ("", {}))
    entry = entries.get(key)
    return {"name": entry.name, "text": entry.text()} if entry else None


# --- extracts shown beside a character --------------------------------------

def _note(record: dict) -> dict:
    return {"name": record["name"], "text": srd.text(record)}


def character_notes() -> dict:
    """Rulebook text keyed by the app's own names, for the sheet and the creator."""
    races = {r["index"]: r for r in srd.load("Races")}
    subraces = {r["index"]: r for r in srd.load("Subraces")}
    notes: dict = {
        "race_notes": {}, "race_traits": {}, "subrace_traits": {},
        "class_features": {}, "subclass_features": {},
    }
    for key, race in RACES.items():
        record = races.get(key.replace("_", "-"))
        if record:
            notes["race_notes"][key] = "\n".join(
                record[f] for f in
                ("age", "alignment", "size_description", "language_desc")
            )
            notes["race_traits"][key] = [
                _note(_traits()[t["index"]]) for t in record["traits"]
            ]
        for sub in race.subraces:
            if sub in _SUBRACES:
                notes["subrace_traits"][sub] = [
                    _note(_traits()[t["index"]])
                    for t in subraces[_SUBRACES[sub]]["racial_traits"]
                ]

    def features(owner: str, key: str) -> list[dict]:
        return [
            {"level": f["level"], **_note(f)}
            for f in _features(owner, key) if f["level"] <= MAX_LEVEL
        ]

    notes["class_features"] = {key: features("class", key) for key in CLASSES}
    for key in SUBCLASSES:
        found = features("subclass", _SUBCLASSES.get(key, key.replace("_", "-")))
        if found:
            notes["subclass_features"][key] = found
    notes["ability_descriptions"] = {
        r["index"]: f"{r['full_name']}\n{srd.text(r)}"
        for r in srd.load("Ability-Scores")
    }
    notes["alignment_descriptions"] = {
        key_for(r["name"]): srd.text(r)
        for r in srd.load("Alignments") if key_for(r["name"]) in ALIGNMENTS
    }
    notes["language_descriptions"] = {
        key_for(r["name"]): _plain(r).replace("**", "")
        for r in srd.load("Languages") if key_for(r["name"]) in LANGUAGES
    }
    return notes
