"""Everything the browser needs to offer character choices."""

from dataclasses import asdict

from app.game.companions import SUMMONS, ally_creatures
from app.rules import srd
from app.rules.monsters import ALL_MONSTERS
from app.rules.creation import MAX_ROLL_SETS
from app.rules.data import (
    ABILITIES, CLASSES, CONDITIONS, MAX_LEVEL, MONSTERS, SKILLS, SUBCLASSES, max_spell_level,
)
from app.rules.equipment import MASTERIES, SHOP, STARTING_BUDGET_CP
from app.rules.origins import (
    ALIGNMENTS, BACKGROUNDS, FEAT_ABILITIES, FEATS, LANGUAGES, RACES, SECRET_LANGUAGES,
)
from app.rules.presets import PRESETS
from app.rules.reference import character_notes
from app.rules.spells import SPELLS
from app.rules.srd import key_for


def _table(entries: dict) -> dict:
    return {key: asdict(value) for key, value in entries.items()}


def _descriptions(data_file: str, keys) -> dict[str, str]:
    found = {key_for(r["name"]): srd.text(r) for r in srd.load(data_file)}
    return {key: found[key] for key in keys if key in found}


def _creature(key: str) -> dict:
    return {"key": key, "name": ALL_MONSTERS[key].name}


def rules_catalog() -> dict:
    classes = _table(CLASSES)
    for key, rules in CLASSES.items():
        classes[key]["weapons"] = [
            item.key for item in SHOP.values()
            if item.item_type == "weapon" and rules.is_proficient(item.properties)
        ]
        classes[key]["preset"] = asdict(PRESETS[key])
        classes[key]["max_spell_level"] = [
            max_spell_level(rules.caster, level) for level in range(1, MAX_LEVEL + 1)
        ]
    subclasses = _table(SUBCLASSES)
    for key, subclass in SUBCLASSES.items():
        caster = CLASSES[subclass.class_name].caster
        subclasses[key]["taught"] = [  # the spells it brings by each level
            subclass.known_spells(level, max_spell_level(caster, level))
            for level in range(1, MAX_LEVEL + 1)
        ]
    return {
        **character_notes(),
        "abilities": ABILITIES,
        "skills": SKILLS,
        "conditions": CONDITIONS,
        "skill_descriptions": _descriptions("Skills", SKILLS),
        "condition_descriptions": _descriptions("Conditions", CONDITIONS),
        "max_level": MAX_LEVEL,
        "max_roll_sets": MAX_ROLL_SETS,
        "classes": classes,
        "subclasses": subclasses,
        "races": _table(RACES),
        "backgrounds": _table(BACKGROUNDS),
        "feats": _table(FEATS),
        "feat_abilities": FEAT_ABILITIES,
        "languages": LANGUAGES,
        "secret_languages": sorted(SECRET_LANGUAGES),
        "alignments": ALIGNMENTS,
        "masteries": MASTERIES,
        "shop": _table(SHOP),
        "budget_cp": STARTING_BUDGET_CP,
        "spells": _table(SPELLS),
        "monsters": {key: m.name for key, m in MONSTERS.items()},
        # For the human Dungeon Master's monster picker.
        "monster_stats": {
            key: {"cr": m.challenge, "hp": m.hp, "ac": m.armor_class}
            | ({"slots": dict(m.casting.slots)} if m.casting and m.casting.slots else {})
            for key, m in MONSTERS.items()
        },
        "summons": {
            key: {
                "note": summon.note,
                "in_combat": summon.in_combat,
                "forms": [_creature(form) for form in summon.forms],
                "pact_forms": [_creature(form) for form in summon.pact_forms],
            }
            for key, summon in SUMMONS.items()
        },
        "allies": [_creature(key) for key in ally_creatures()],
    }
