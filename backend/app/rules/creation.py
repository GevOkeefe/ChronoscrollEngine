"""Character creation. Every choice a player makes is validated here."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.rules.character import (
    Character, Item, RuleError, SlotPool, calculate_modifier,
)
from app.rules.data import (
    ABILITIES, CLASSES, MAX_LEVEL, SKILLS, SUBCLASSES, ClassRules, Subclass,
    max_spell_level, spell_slots,
)
from app.rules.choosing import settle
from app.rules.dice import RandomSource, roll_dice
from app.rules.progression import XP_THRESHOLDS
from app.rules.equipment import SHOP, STARTING_BUDGET_CP
from app.rules.light import has_light
from app.rules.origins import (
    ALIGNMENTS, BACKGROUNDS, FEAT_ABILITIES, FEATS, LANGUAGES, RACES, SECRET_LANGUAGES, Feat,
)
from app.rules.spells import SPELLS

MAX_ROLL_SETS = 3
MAX_STARTING_SCORE = 20
TORCHES = 5  # for whoever chose nothing that shines


class Purchase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item: str = Field(max_length=60)
    quantity: int = Field(default=1, ge=1, le=999)


class Choices(BaseModel):
    """Everything the player picks. Ability scores are not among them: only which
    of the server's rolled numbers goes to which ability."""

    model_config = ConfigDict(extra="forbid")

    class_name: str = Field(max_length=30)
    subclass: str = Field(max_length=30)
    level: int = Field(default=1, ge=1, le=MAX_LEVEL)
    race: str = Field(max_length=30)
    subrace: str = Field(max_length=30)
    background: str = Field(max_length=30)
    alignment: str = Field(max_length=30)
    gender: Literal["", "female", "male", "nonbinary"] = ""
    roll_set: int = Field(ge=0, lt=MAX_ROLL_SETS)
    assignment: dict[str, int] = Field(max_length=6)  # ability -> index in the set
    skills: list[str] = Field(max_length=10)
    languages: list[str] = Field(default_factory=list, max_length=10)
    masteries: list[str] = Field(default_factory=list, max_length=10)
    spells: list[str] = Field(default_factory=list, max_length=30)
    # Choices belonging to the background's feat.
    feat_skills: list[str] = Field(default_factory=list, max_length=10)
    feat_spells: list[str] = Field(default_factory=list, max_length=10)
    feat_ability: str = Field(default="", max_length=3)
    purchases: list[Purchase] = Field(default_factory=list, max_length=30)


def roll_ability_set(rng: RandomSource | None = None) -> list[int]:
    """Six scores, each 4d6 with the lowest die dropped."""
    scores = []
    for _ in range(6):
        dice = roll_dice("4d6", rng).terms[0].rolls
        scores.append(sum(dice) - min(dice))
    return scores


def _lookup(table: dict, key: str, label: str):
    if key not in table:
        raise RuleError(f"Unknown {label}: {key}")
    return table[key]


def _pick(chosen: list[str], allowed, count: int, label: str) -> list[str]:
    """Require exactly `count` distinct picks (or every option if there are fewer)."""
    allowed = list(allowed)
    needed = min(count, len(allowed))
    if len(set(chosen)) != len(chosen) or len(chosen) != needed:
        raise RuleError(f"Choose exactly {needed} different {label}")
    bad = [c for c in chosen if c not in allowed]
    if bad:
        raise RuleError(f"Not available as {label}: {', '.join(bad)}")
    return list(chosen)


def spell_options(
    rules: ClassRules, level: int, subclass: Subclass | None = None
) -> tuple[list[str], list[str]]:
    """The cantrips and levelled spells a class may pick from at this level: none of those
    that the subclass teaches anyway."""
    highest = max_spell_level(rules.caster, level)
    taught = subclass.known_spells(level, highest) if subclass else []
    mine = [s for s in SPELLS.values() if rules.key in s.classes and s.key not in taught]
    return (
        [s.key for s in mine if s.level == 0],
        [s.key for s in mine if 0 < s.level <= highest],
    )


def _feat_magic(feat: Feat, choices: Choices, known: list[str]) -> tuple[list[str], str]:
    """Spells from Magic Initiate. They must be new to the character."""
    available = [
        s for s in SPELLS.values()
        if feat.spell_list in s.classes and s.key not in known
    ]
    cantrips = [s.key for s in available if s.level == 0]
    chosen_cantrips = [k for k in choices.feat_spells if k in SPELLS and SPELLS[k].level == 0]
    picked = [
        *_pick(chosen_cantrips, cantrips, feat.cantrips, "feat cantrips"),
        *_pick(
            [k for k in choices.feat_spells if k not in chosen_cantrips],
            [s.key for s in available if s.level == 1], feat.level_one_spells,
            "feat level 1 spells",
        ),
    ]
    if not feat.spell_list:
        if choices.feat_ability:
            raise RuleError(f"{feat.label} has no spellcasting ability")
        return picked, ""
    if choices.feat_ability not in FEAT_ABILITIES:
        raise RuleError("Choose Intelligence, Wisdom or Charisma for the feat's spells")
    return picked, choices.feat_ability


def _buy(
    rules: ClassRules, training: tuple[str, ...], purchases: list[Purchase]
) -> tuple[list[Item], int]:
    """Spend the starting budget; whatever is left over is kept as coin."""
    spent = 0
    items: dict[str, Item] = {}
    for purchase in purchases:
        stock = _lookup(SHOP, purchase.item, "item")
        armor = stock.properties.get("armor")
        if armor and armor not in training:
            raise RuleError(f"A {rules.label} is not trained to use {stock.name}")
        spent += stock.cost_cp * purchase.quantity
        if stock.key in items:
            items[stock.key].quantity += purchase.quantity
        else:
            items[stock.key] = Item(
                name=stock.name, quantity=purchase.quantity, item_type=stock.item_type,
                properties=dict(stock.properties),
            )
    if spent > STARTING_BUDGET_CP:
        raise RuleError(
            f"Equipment costs {spent / 100:g} gp; the limit is {STARTING_BUDGET_CP // 100} gp"
        )
    return list(items.values()), STARTING_BUDGET_CP - spent


def create_character(
    *, character_id: str, player_id: str, name: str, choices: Choices, rolled: list[int]
) -> Character:
    rules = _lookup(CLASSES, choices.class_name, "class")
    subclass = _lookup(SUBCLASSES, choices.subclass, "subclass")
    if subclass.class_name != rules.key:
        raise RuleError(f"{subclass.label} is not a {rules.label} subclass")
    race = _lookup(RACES, choices.race, "race")
    subrace = _lookup(race.subraces, choices.subrace, f"{race.label} subrace")
    background = _lookup(BACKGROUNDS, choices.background, "background")
    _lookup(ALIGNMENTS, choices.alignment, "alignment")
    level = choices.level

    if set(choices.assignment) != set(ABILITIES) or sorted(
        choices.assignment.values()
    ) != list(range(6)):
        raise RuleError("Assign each of the six rolled scores to exactly one ability")
    abilities = {
        a: min(MAX_STARTING_SCORE, rolled[choices.assignment[a]]
               + race.bonuses.get(a, 0) + subrace.bonuses.get(a, 0))
        for a in ABILITIES
    }

    granted = {*race.skills, *subrace.skills, *background.skills, *subclass.skills}
    class_picks = _pick(
        choices.skills, [s for s in rules.skill_options if s not in granted],
        rules.skill_count, "class skills",
    )

    automatic = [*race.languages, *subrace.languages, *rules.languages]
    extra = race.extra_languages + subrace.extra_languages + background.extra_languages
    picked_languages = _pick(
        choices.languages,
        [k for k in LANGUAGES if k not in automatic and k not in SECRET_LANGUAGES],
        extra, "extra languages",
    )

    proficient_weapons = [
        item.key for item in SHOP.values()
        if item.item_type == "weapon" and rules.is_proficient(item.properties)
    ]
    masteries = _pick(choices.masteries, proficient_weapons, rules.mastery_count,
                      "weapon masteries")

    cantrips, levelled = spell_options(rules, level, subclass)
    cantrip_count = rules.cantrips[level - 1] if rules.caster else 0
    spell_count = rules.prepared[level - 1] if rules.caster else 0
    chosen_cantrips = [s for s in choices.spells if s in SPELLS and SPELLS[s].level == 0]
    chosen_levelled = [s for s in choices.spells if s not in chosen_cantrips]
    spells = [
        *_pick(chosen_cantrips, cantrips, cantrip_count, "cantrips"),
        *_pick(chosen_levelled, levelled, spell_count, "spells"),
    ]
    highest = max_spell_level(rules.caster, level)
    spells += subclass.known_spells(level, highest)

    feat = FEATS[background.feat]
    feat_skills = _pick(
        choices.feat_skills,
        [s for s in SKILLS if s not in granted and s not in class_picks],
        feat.skill_picks, "feat skills",
    )
    feat_spells, feat_ability = _feat_magic(feat, choices, known=spells)

    items, copper = _buy(rules, (*rules.armor, *subclass.armor), choices.purchases)
    con = calculate_modifier("con", abilities["con"])
    per_level = subrace.hp_per_level + subclass.hp_per_level
    hp = max(1, rules.hit_die + con) + (level - 1) * max(1, rules.hit_die // 2 + 1 + con)
    hp += per_level * level

    character = Character(
        id=character_id,
        player_id=player_id,
        name=name,
        class_name=rules.key,
        subclass=subclass.key,
        level=level,
        race=race.key,
        subrace=subrace.key,
        background=background.key,
        alignment=choices.alignment,
        gender=choices.gender,
        abilities=abilities,
        skills=sorted({*granted, *class_picks, *feat_skills}),
        feat_spells=feat_spells,
        feat_ability=feat_ability,
        languages=list(dict.fromkeys([*automatic, *picked_languages])),
        masteries=masteries,
        spells=spells,
        gold_cp=copper,
        xp=XP_THRESHOLDS[level],
        hp=hp,
        max_hp=hp,
        armor_class=10,
        hit_dice_remaining=level,
        spell_slots={
            str(lvl): SlotPool(max=count)
            for lvl, count in spell_slots(rules.caster, level).items()
        },
        items=items,
    )
    settle(character)
    # By the rules every class starts with a pack, and nearly all of those hold a light.
    if not has_light(character):
        character.add_item("Torch", TORCHES, "gear", {})
    character.dress()
    character.refit(0)
    return character
