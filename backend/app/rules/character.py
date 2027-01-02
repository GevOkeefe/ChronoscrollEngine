"""Character state and the rules that change it.

These models are pure: no database, network or model calls. The turn manager
mutates copies of them and persists the result.
"""

import re
from collections.abc import Callable
from dataclasses import replace
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.rules import features, gear
from app.rules.data import (
    ABILITIES, CLASSES, CONDITIONS, SKILLS, SUBCLASSES, max_spell_level,
)
from app.rules.dice import Advantage, D20Result, RandomSource, roll_d20, roll_dice
from app.rules.origins import BACKGROUNDS
from app.rules.spells import SPELLS, SUMMONING_SPELLS

MIN_SCORE = 1
MAX_SCORE = 30
MAX_ITEM_QUANTITY = 999
MAX_ITEMS = 60


class RuleError(ValueError):
    """The requested action is not allowed by the rules."""


def calculate_modifier(stat_name: str, score: int) -> int:
    """Ability modifier for a score: floor((score - 10) / 2)."""
    if stat_name not in ABILITIES:
        raise RuleError(f"Unknown ability: {stat_name}")
    if not MIN_SCORE <= score <= MAX_SCORE:
        raise RuleError(f"{stat_name} must be between {MIN_SCORE} and {MAX_SCORE}")
    return (score - 10) // 2


class Item(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    name: str
    quantity: int = 1
    item_type: str = "gear"
    properties: dict = Field(default_factory=dict)
    worn: bool = False  # for some things that means held, see `gear.HELD`
    charges_used: int = 0

    @property
    def power(self) -> gear.Power | None:
        """The magic of its name; one kind of armor is settled only when it is found."""
        known = self.gear
        if known.curse and known.curse.exposes:
            return gear.exposed_armor(str(self.properties.get("resists", "")))
        return known.power

    @property
    def gear(self) -> gear.Gear:
        return gear.look_up(self.name, self.item_type)

    @property
    def curse_known(self) -> bool:
        return bool(self.gear.curse and self.properties.get("curse_known"))

    @property
    def place(self) -> str:
        """Where it is worn, or "" if it cannot be."""
        if self.item_type == "potion":
            return ""
        # Armor nobody has statistics for is only dress.
        if self.gear.place == "armor" and "armor" not in self.properties:
            return "clothes"
        return "shield" if self.properties.get("armor") == "shield" else self.gear.place

    def stacks_with(self, other: "Item") -> bool:
        return (
            self.name.lower() == other.name.lower() and self.item_type == other.item_type
            and not (self.worn or other.worn or self.charges_used or other.charges_used)
            and all(self.properties.get(k) == other.properties.get(k)
                    for k in ("charges", "resists", "curse_known"))
        )

    @property
    def charges_max(self) -> int:
        return gear.charges_of(self.name, self.item_type, self.properties)

    @property
    def charges_left(self) -> int:
        return max(0, self.charges_max - self.charges_used)


# The effects that only the afflictions behind them may change; see `Character.suffer`.
HARM = ("drained", "weakened", "unhealing")
# The effects that rests and the end of a fight do not simply wipe away.
LASTING = (*HARM, "exhausted")


class SlotPool(BaseModel):
    max: int
    used: int = 0

    @property
    def remaining(self) -> int:
        return self.max - self.used


class Character(BaseModel):
    id: str
    player_id: str
    name: str
    class_name: str
    level: int
    abilities: dict[str, int]
    hp: int
    max_hp: int
    temp_hp: int = 0
    temp_from: str = ""  # the spell that lends the temporary hit points, if they end with it
    reactions: dict[str, str] = Field(default_factory=dict)  # see `reactions.py`
    heroic_inspiration: bool = False  # may be spent to roll a d20 again
    armor_class: int
    hit_dice_remaining: int
    spell_slots: dict[str, SlotPool] = Field(default_factory=dict)
    conditions: list[str] = Field(default_factory=list)
    death_successes: int = 0
    death_failures: int = 0
    items: list[Item] = Field(default_factory=list)
    race: str = "human"
    subrace: str = "heartlander"
    subclass: str = ""
    background: str = "soldier"
    alignment: str = "neutral"
    gender: str = ""  # "", "female", "male" or "nonbinary"; the DM uses it for pronouns
    skills: list[str] = Field(default_factory=list)  # proficiencies
    languages: list[str] = Field(default_factory=lambda: ["common"])
    masteries: list[str] = Field(default_factory=list)  # weapon keys
    spells: list[str] = Field(default_factory=list)
    gold_cp: int = 0
    xp: int = 0
    feat_spells: list[str] = Field(default_factory=list)
    feat_ability: str = ""
    feat_cast_used: bool = False  # Magic Initiate's free casting, back on a long rest
    resources_used: dict[str, int] = Field(default_factory=dict)  # rage, ki and so on
    features: dict[str, list[str]] = Field(default_factory=dict)  # what was chosen, by choice
    # Lasting effects: raging, guarded, inspired (the value is the die), aided (the hit
    # points the Aid spell lends), strength (the score a potion gives, see `magic.settle`);
    # spells and potions otherwise live on the game state. From class features: reckless and
    # hidden (until the next turn), sacred (a bonus to hit), frenzied, and exhausted (levels).
    # Harm that lasts leaves three numbers here, always worked out from the afflictions
    # (`game/ailments.py`): drained (maximum hit points), weakened (Strength) and unhealing.
    effects: dict[str, str] = Field(default_factory=dict)

    def take_inspiration(self, rng: RandomSource | None = None) -> int:
        """Roll and use up an inspiration die, if the character holds one."""
        die = self.effects.get("inspired")
        if not die:
            return 0
        self.effects = {k: v for k, v in self.effects.items() if k != "inspired"}
        return roll_dice(die, rng).total

    # --- derived values -------------------------------------------------

    @property
    def rules(self):
        return CLASSES[self.class_name]

    @property
    def subclass_rules(self):
        return SUBCLASSES.get(self.subclass)

    def has(self, feature: str) -> bool:
        """Whether class, subclass and level have brought this feature."""
        return features.has(self, feature)

    def picked(self, choice: str) -> list[str]:
        return features.chosen(self, choice)

    def chose(self, choice: str, option: str) -> bool:
        return option in self.picked(choice)

    def subclass_bonus(self, name: str) -> int:
        """A subclass's plain bonus, until its real features take over."""
        subclass = self.subclass_rules
        return getattr(subclass, name) if subclass and self.level < subclass.until else 0

    def subclass_spells(self) -> list[str]:
        subclass = self.subclass_rules
        highest = max_spell_level(self.rules.caster, self.level)
        return subclass.known_spells(self.level, highest) if subclass else []

    @property
    def armor_training(self) -> tuple[str, ...]:
        subclass = self.subclass_rules
        return (*self.rules.armor, *(subclass.armor if subclass else ()))

    @property
    def at_will(self) -> list[str]:
        """Spells an invocation lets the character cast without a slot, on themselves."""
        return [s for key, s in features.AT_WILL.items() if self.chose("invocations", key)]

    @property
    def exhaustion(self) -> int:
        return int(self.effects.get("exhausted", 0))

    def tire(self, levels: int) -> None:
        """More exhaustion, or with a negative number less."""
        self._set_harm("exhausted", str(max(0, self.exhaustion + levels) or ""))

    @property
    def feat(self) -> str:
        return BACKGROUNDS[self.background].feat

    @property
    def proficiency_bonus(self) -> int:
        return 2 + (self.level - 1) // 4 + self.worn.proficiency

    @property
    def status(self) -> str:
        if self.death_failures >= 3:
            return "dead"
        if self.hp > 0:
            return "ok"
        return "stable" if self.death_successes >= 3 else "dying"

    @property
    def resists_poison(self) -> bool:
        """Dwarves and stout halflings: advantage on the saves, and half the damage."""
        return self.race == "dwarf" or self.subrace == "stout" or self.worn.hardy

    @property
    def worn(self) -> gear.Power:
        """What everything worn gives. A second copy of an item adds nothing."""
        found = {i.name.lower(): i.power for i in self.items if i.worn and i.gear.power}
        return gear.together(list(found.values())) if found else gear.NOTHING

    def score(self, ability: str) -> int:
        """An ability score with what is worn."""
        natural = self.abilities[ability]
        if ability == "str":
            natural = max(1, natural - int(self.effects.get("weakened", 0)))
        score = natural
        for name, amount in self.worn.raises:
            if name == ability and natural < 20:
                score = min(20, score + amount)
        if ability == "str":  # a potion of giant strength
            score = max(score, int(self.effects.get("strength", 0)))
        return max([score, *(value for name, value in self.worn.scores if name == ability)])

    def modifier(self, ability: str) -> int:
        return calculate_modifier(ability, self.score(ability))

    def skill_modifier(self, skill: str) -> int:
        if skill not in SKILLS:
            raise RuleError(f"Unknown skill: {skill}")
        if skill in self.skills:
            bonus = self.proficiency_bonus * (2 if self.chose("expertise", skill) else 1)
        else:
            bonus = self.knack
        return self.modifier(SKILLS[skill]) + bonus + self.worn.checks

    @property
    def knack(self) -> int:
        """A bard's Jack of All Trades, for any check without proficiency."""
        return self.proficiency_bonus // 2 if self.has("jack") else 0

    def save_modifier(self, ability: str) -> int:
        bonus = self.proficiency_bonus if ability in self.rules.saving_throws else 0
        return self.modifier(ability) + bonus + self.worn.saves

    def bent(self, skill: str) -> Advantage:
        """How what is worn sways a skill check: noisy armor, sharp lenses."""
        worn = self.worn
        noisy = skill == "stealth" and not worn.quiet and any(
            i.worn and i.gear.hinders_stealth for i in self.items
        )
        keen = skill in worn.keen
        return "none" if noisy == keen else "advantage" if keen else "disadvantage"

    def check(
        self, name: str, advantage: Advantage = "none", rng: RandomSource | None = None,
        save: bool = False, bonus: int = 0,
    ) -> D20Result:
        """Roll an ability check, skill check or saving throw."""
        if save:
            if name not in ABILITIES:
                raise RuleError("Saving throws use an ability")
            modifier = self.save_modifier(name)
        elif name in ABILITIES:
            modifier = self.modifier(name) + self.knack + self.worn.checks
        else:
            modifier = self.skill_modifier(name)
            swayed = self.bent(name)
            if advantage == "none":
                advantage = swayed
            elif swayed not in ("none", advantage):
                advantage = "none"
        result = roll_d20(modifier + bonus, advantage, rng)
        if "inspired" not in self.effects:
            return result
        extra = self.take_inspiration(rng)
        return replace(
            result, total=result.total + extra,
            breakdown=f"{result.breakdown} + {extra} inspiration = {result.total + extra}",
        )

    # --- hit points -----------------------------------------------------

    def heal_character(
        self, hp_amount: int, by: Literal["magic", "natural", "luck"] = "magic"
    ) -> int:
        """Restore hit points and return how many were actually regained.

        Some harm shuts out natural healing, or all of it, but never the "luck" that
        brings someone at 0 HP round.

        Healing never exceeds max HP, cannot revive the dead, and wakes a
        character who was at 0 HP (clearing death saving throws).
        """
        if hp_amount < 0:
            raise RuleError("Healing amount cannot be negative")
        if self.status == "dead":
            raise RuleError(f"{self.name} is dead; ordinary healing has no effect")
        if by != "luck" and self.unhealing in ("all", by):
            return 0
        before = self.hp
        self.hp = min(self.max_hp, self.hp + hp_amount)
        if before == 0 and self.hp > 0:
            self.death_successes = self.death_failures = 0
            self.set_condition("unconscious", False)
        return self.hp - before

    def take_damage(self, amount: int, critical: bool = False) -> str:
        if amount < 0:
            raise RuleError("Damage cannot be negative")
        if self.status == "dead":
            raise RuleError(f"{self.name} is already dead")
        absorbed = min(self.temp_hp, amount)
        self.temp_hp -= absorbed
        if not self.temp_hp:
            self.temp_from = ""
        remaining = amount - absorbed
        # Drained life makes nobody easier to kill outright.
        outright = self.max_hp + self.drained
        if remaining == 0:
            return f"{self.name}'s temporary HP absorbs {absorbed} damage"
        if self.hp == 0:
            self.death_successes = 0
            self.death_failures = 3 if remaining >= outright else min(
                3, self.death_failures + (2 if critical else 1)
            )
            return f"{self.name} takes {remaining} damage while down ({self.status})"
        overflow = remaining - self.hp
        self.hp = max(0, self.hp - remaining)
        if self.hp > 0:
            return f"{self.name} takes {remaining} damage ({self.hp}/{self.max_hp} HP)"
        self.set_condition("unconscious", True)
        if overflow >= outright:
            self.death_failures = 3
            return f"{self.name} takes {remaining} damage and is killed outright"
        return f"{self.name} takes {remaining} damage and falls unconscious"

    def gain_temp_hp(self, amount: int, source: str = "") -> bool:
        """Temporary hit points do not add up: the larger number counts."""
        if amount <= self.temp_hp:
            return False
        self.temp_hp, self.temp_from = amount, source
        return True

    def gain_aid(self, amount: int) -> int:
        """The Aid spell: a higher maximum, and as many hit points. Wakes the fallen."""
        self.end_aid()
        self.shift_max_hp(amount)
        self.effects = {**self.effects, "aided": str(amount)}
        return self.heal_character(amount)

    def end_aid(self) -> None:
        if lent := int(self.effects.get("aided", 0)):
            self.shift_max_hp(-lent)
            self.effects = {k: v for k, v in self.effects.items() if k != "aided"}

    # --- harm that lasts --------------------------------------------------

    @property
    def unhealing(self) -> str:
        """What cannot heal this character: "all", "natural" or "" (nothing)."""
        return self.effects.get("unhealing", "")

    @property
    def drained(self) -> int:
        """How much harm has lowered the maximum hit points; `max_hp` has it taken off."""
        return int(self.effects.get("drained", 0))

    def _set_max_hp(self, full: int, drained: int) -> None:
        """The maximum stays above 0, whatever is drained: at 0 the engine lets them die."""
        lowered = max(0, min(drained, full - 1))
        self.max_hp = full - lowered
        self.hp = min(self.hp, self.max_hp)
        self._set_harm("drained", str(lowered) if lowered else "")

    def _set_harm(self, key: str, value: str) -> None:
        self.effects = {k: v for k, v in {**self.effects, key: value}.items() if v}

    def shift_max_hp(self, change: int) -> None:
        self._set_max_hp(self.max_hp + self.drained + change, self.drained)

    def suffer(self, drained: int, weakened: int, unhealing: str) -> None:
        """What harm that lasts takes from this character now, all of it together."""
        self._set_max_hp(self.max_hp + self.drained, drained)
        self._set_harm("weakened", str(weakened) if weakened else "")
        self._set_harm("unhealing", unhealing)

    def die(self) -> None:
        self.hp, self.death_successes, self.death_failures = 0, 0, 3
        self.set_condition("unconscious", True)

    def death_save(
        self, rng: RandomSource | None = None, bonus: int = 0, advantage: Advantage = "none",
        again: Callable[[D20Result], D20Result] | None = None,
    ) -> str:
        """`again`: what may still be done about a failed one."""
        if self.status != "dying":
            raise RuleError("Death saving throws are only made while dying")
        roll = roll_d20(0, advantage, rng)
        if again and (roll.natural == 1 or roll.natural + bonus < 10):
            roll = again(roll)
        if roll.natural == 20:
            self.heal_character(1, "luck")
            return f"Death save {roll.natural}: {self.name} regains 1 HP"
        if roll.natural + bonus >= 10 and roll.natural > 1:
            self.death_successes += 1
        else:
            self.death_failures = min(3, self.death_failures + (2 if roll.natural == 1 else 1))
        return (
            f"Death save {roll.natural}{f' {bonus:+d}' if bonus else ''}: "
            f"{self.death_successes} successes, "
            f"{self.death_failures} failures ({self.status})"
        )

    def stabilize(self) -> None:
        self.death_successes = 3
        self.death_failures = min(self.death_failures, 2)

    def revive(self) -> None:
        """Bring a dead character back with 1 HP (Revivify)."""
        self.death_successes = self.death_failures = 0
        self.hp = 1
        self.set_condition("unconscious", False)

    @property
    def wears_armor(self) -> bool:
        return any(i.worn and i.place == "armor" for i in self.items)

    def unarmored_class(self, base: int = 0) -> int:
        """Armor Class from what is worn. A spell can set the base without armor (Mage Armor)."""
        dex, worn = self.modifier("dex"), self.worn
        armor = next((i.properties for i in self.items if i.worn and i.place == "armor"), None)
        shield = next((i.properties for i in self.items if i.worn and i.place == "shield"), None)
        if armor:
            cap = armor.get("dex_cap")
            # Heavy armor ignores Dexterity, good or bad.
            added = 0 if cap == 0 else dex if cap is None else min(dex, cap)
            total = armor["base"] + added + self.chose("style", "defense")
        else:
            total = 10 + dex
            if self.rules.unarmored_ability:
                total += max(0, self.modifier(self.rules.unarmored_ability))
            if self.has("draconic_resilience"):
                base = max(base, 13)
            total = max(total, base + dex, worn.bare_base + dex)
            total += 0 if shield else worn.bare_ac
        subclass = self.subclass_rules
        return (
            total + (shield["bonus"] if shield else 0) + worn.ac
            + (subclass.ac_bonus if subclass else 0)
        )

    # --- wearing things ---------------------------------------------------

    @property
    def lent_hp(self) -> int:
        """Maximum hit points that come from what is worn (an Amulet of Health)."""
        natural = calculate_modifier("con", self.abilities["con"])
        return (self.modifier("con") - natural + self.worn.hp_per_level) * self.level

    def refit(self, lent_before: int) -> None:
        """Bring Armor Class and maximum hit points in line with what is worn now.

        `lent_before` is `lent_hp` from before the change. Current hit points never rise,
        or taking an amulet off and on would heal.
        """
        self.shift_max_hp(self.lent_hp - lent_before)
        self.armor_class = self.unarmored_class()

    def spell_dc(self, ability: str | None) -> int:
        """Without a spellcasting ability only proficiency counts (for magic items)."""
        modifier = self.modifier(ability) if ability else 0
        return 8 + self.proficiency_bonus + modifier + self.worn.spell_dc

    def spell_attack(self, ability: str | None) -> int:
        modifier = self.modifier(ability) if ability else 0
        return self.proficiency_bonus + modifier + self.worn.spell_attack

    @property
    def initiative(self) -> int:
        """An ability check, so a Luckstone helps."""
        alert = self.proficiency_bonus if self.feat == "alert" else self.knack
        return self.modifier("dex") + alert + self.worn.checks

    def weapon_power(self, weapon: Item) -> gear.Power:
        """The magic of a weapon in this character's hands."""
        known = weapon.gear
        if not known.power or known.attunes and not weapon.worn:
            power = gear.NOTHING
        else:
            power = known.power
        if self.worn.archer and weapon.properties.get("weapon") in ("longbow", "shortbow"):
            power = replace(power, archer=True)
        return power

    def scroll_blocker(self, scroll: Item) -> str:
        """Why this character cannot read a spell scroll, or "" if they can."""
        spell = SPELLS[scroll.gear.scroll]
        if spell.reaction:
            return f"{spell.name} is a reaction, which cannot be read from a scroll here"
        if spell.key in SUMMONING_SPELLS:
            return f"{spell.name} calls a companion, which works only from the Companions panel"
        if self.class_name not in spell.classes:
            return f"{spell.name} is not on the {self.rules.label.lower()} spell list"
        return ""

    def cursed_by(self, trait: str = "about") -> Item | None:
        """The worn item whose curse has this trait (any curse has an "about")."""
        return next((
            i for i in self.items if i.worn and i.gear.curse and getattr(i.gear.curse, trait)
        ), None)

    def copy_blocker(self, scroll: Item) -> str:
        """Why this character cannot copy a scroll into a spellbook, or ""."""
        spell = SPELLS.get(scroll.gear.scroll)
        if self.class_name != "wizard":
            return "Only a wizard keeps a spellbook"
        if spell is None or not spell.level or "wizard" not in spell.classes:
            return f"{scroll.name} holds nothing for a wizard's spellbook"
        if spell.key in [*self.spells, *self.feat_spells]:
            return f"{self.name} already knows {spell.name}"
        if spell.level > max((int(k) for k, p in self.spell_slots.items() if p.max), default=0):
            return f"{spell.name} is still too difficult for {self.name}"
        return ""

    def is_proficient(self, weapon: Item, power: gear.Power) -> bool:
        if weapon.gear.magic == "sun blade":  # as if it were a shortsword too
            return self.rules.is_proficient(weapon.properties) or self.rules.is_proficient(
                {**weapon.properties, "ability": "finesse"})
        pact = self.chose("boon", "blade") and weapon.properties.get("ability") != "dex"
        return power.archer or pact or self.rules.is_proficient(weapon.properties)

    def attuned(self) -> list[Item]:
        return [i for i in self.items if i.worn and i.gear.attunes]

    def _fits(self, needs: tuple[str, ...]) -> bool:
        caster = bool(self.rules.caster or self.feat_spells)
        return not needs or bool({self.class_name, self.race} & set(needs)) or (
            caster and "spellcaster" in needs
        )

    def wear_blocker(self, item: Item) -> str:
        """Why the character could never wear this, or ""."""
        known, place = item.gear, item.place
        if not place:
            return f"{item.name} is not something to wear"
        kind = item.properties.get("armor")
        if place in ("armor", "shield") and kind not in self.armor_training:
            if not known.any_training:
                return f"A {self.rules.label.lower()} is not trained to use {item.name}"
        if not self._fits(known.by):
            who = ", ".join(known.by[:-1]) + (" or " if len(known.by) > 1 else "") + known.by[-1]
            return f"{item.name} works only for a {who}"
        return ""

    def put_on(self, ref: str) -> tuple[Item, Item | None]:
        """Wear something from the pack. Returns it, and what it took the place of."""
        item = self.find_item(ref, worn=False)
        if item.worn:
            raise RuleError(f"{self.name} already wears {item.name}")
        if blocker := self.wear_blocker(item):
            raise RuleError(blocker)
        here = [i for i in self.items if i.worn and i.place == item.place]
        old = None
        if item.place == "ring":
            if len(here) >= gear.MAX_RINGS:
                raise RuleError(
                    f"{self.name} already wears {gear.MAX_RINGS} rings; take one off first"
                )
        elif item.place != gear.HELD and here:
            old = here[0]
        if item.gear.attunes:
            attuned = [i for i in self.attuned() if i is not old]
            if any(i.name.lower() == item.name.lower() for i in attuned):
                raise RuleError(f"{self.name} is already attuned to a {item.name}")
            if len(attuned) >= gear.MAX_ATTUNED:
                names = ", ".join(i.name for i in attuned)
                raise RuleError(
                    f"{self.name} is attuned to {gear.MAX_ATTUNED} items already ({names}); "
                    "take one off first"
                )
        lent = self.lent_hp
        item = self.single_out(item)
        if old:
            self._stow(old)
        item.worn = True
        self.refit(lent)
        return item, old

    def single_out(self, item: Item) -> Item:
        """One of several alike, apart from the others: to wear it, or to spend its charges."""
        if item.quantity == 1:
            return item
        if len(self.items) >= MAX_ITEMS:
            raise RuleError("Inventory is full")
        item.quantity -= 1
        item = item.model_copy(update={"id": str(uuid4()), "quantity": 1}, deep=True)
        self.items = [*self.items, item]
        return item

    def take_off(self, ref: str) -> Item:
        item = self.find_item(ref, worn=True)
        if not item.worn:
            raise RuleError(f"{self.name} is not wearing {item.name}")
        lent = self.lent_hp
        self._stow(item)
        self.refit(lent)
        return item

    def _stow(self, item: Item) -> None:
        """Back into the pack, with others of its kind."""
        item.worn = False
        same = next((i for i in self.items if i is not item and i.stacks_with(item)), None)
        if same and same.quantity + item.quantity <= MAX_ITEM_QUANTITY:
            same.quantity += item.quantity
            self.items = [i for i in self.items if i is not item]

    def dress(self) -> None:
        """Put on the best armor and shield in the pack (a new character's)."""
        for place in ("armor", "shield"):
            best = None
            for item in self.items:
                if item.place != place or self.wear_blocker(item):
                    continue
                trial = self.model_copy(deep=True)
                trial.put_on(item.id)
                if best is None or trial.armor_class > best[0]:
                    best = trial.armor_class, item.id
            if best:
                self.put_on(best[1])

    # --- rests and resources --------------------------------------------

    def spend_hit_die(self, rng: RandomSource | None = None) -> str:
        if self.hp == 0:
            raise RuleError("A character at 0 HP cannot spend hit dice")
        if self.hit_dice_remaining < 1:
            raise RuleError("No hit dice remaining")
        roll = roll_dice(f"1d{self.rules.hit_die}", rng)
        self.hit_dice_remaining -= 1
        healed = self.heal_character(max(0, roll.total + self.modifier("con")), "natural")
        return f"Hit die {roll.total}: {self.name} regains {healed} HP"

    def short_rest(
        self, hit_dice: int = 0, rng: RandomSource | None = None, song: bool = False
    ) -> list[str]:
        """`song`: a bard plays, which helps those who spend hit dice."""
        if self.hp == 0:
            raise RuleError("A character needs at least 1 HP to rest")
        if not 0 <= hit_dice <= self.hit_dice_remaining:
            raise RuleError(f"Only {self.hit_dice_remaining} hit dice remaining")
        log = [f"{self.name} takes a short rest"]
        self._recover(("ki", "second_wind", "action_surge", "channel", "oath", "wild_shape")
                      + (("inspiration",) if self.level >= 5 else ()))
        if self.rules.caster == "pact":
            for pool in self.spell_slots.values():
                pool.used = 0
            log.append(f"{self.name}'s pact magic returns")
        for _ in range(hit_dice):
            if self.hp == self.max_hp or self.unhealing:
                break
            log.append(self.spend_hit_die(rng))
            if song:
                song = False
                healed = self.heal_character(roll_dice("1d6", rng).total, "natural")
                log.append(f"Song of Rest: {self.name} regains {healed} HP")
        if hit_dice == 0 and self.hp < self.max_hp:
            log.append(
                f"{self.name} spends no hit dice and stays at {self.hp}/{self.max_hp} HP"
            )
        return log

    def long_rest(self) -> list[str]:
        if self.hp == 0:
            raise RuleError("A character needs at least 1 HP to rest")
        self.end_aid()
        if not self.unhealing:
            self.hp = self.max_hp
        self.temp_hp, self.temp_from = 0, ""
        for pool in self.spell_slots.values():
            pool.used = 0
        self.feat_cast_used = False
        self.resources_used = {}
        self.effects = {k: v for k, v in self.effects.items() if k in LASTING}
        self.tire(-1)
        self.hit_dice_remaining = self.level  # all spent hit dice return
        self.death_successes = self.death_failures = 0
        if self.unhealing:
            return [f"{self.name} completes a long rest: hit dice and spell slots restored, "
                    f"but the wounds do not close ({self.hp}/{self.max_hp} HP)"]
        return [f"{self.name} completes a long rest: HP, hit dice and spell slots restored"]

    def _recover(self, keys: tuple[str, ...]) -> None:
        self.resources_used = {
            k: v for k, v in self.resources_used.items() if k not in keys
        }
        self.effects = {k: v for k, v in self.effects.items() if k in ("aided", *LASTING)}

    def change_gold(self, copper: int) -> None:
        if self.gold_cp + copper < 0:
            raise RuleError(f"{self.name} cannot afford that")
        self.gold_cp += copper

    def lowest_slot(self, level: int) -> int:
        """The lowest unused slot that can hold a spell of this level, or 0."""
        return min((
            int(key) for key, pool in self.spell_slots.items()
            if int(key) >= level and pool.remaining > 0
        ), default=0)

    def spend_slot(self, slot_level: int) -> None:
        pool = self.spell_slots.get(str(slot_level))
        if pool is None or pool.remaining < 1:
            raise RuleError(f"No level {slot_level} spell slot available")
        pool.used += 1

    def set_condition(self, condition: str, active: bool) -> None:
        if condition not in CONDITIONS:
            raise RuleError(f"Unknown condition: {condition}")
        others = [c for c in self.conditions if c != condition]
        self.conditions = [*others, condition] if active else others

    # --- inventory ------------------------------------------------------

    def find_item(self, ref: str, worn: bool = True) -> Item:
        """An item by id or name. Of several with one name, `worn` says which comes first."""
        wanted = ref.strip().lower()
        for item in sorted(self.items, key=lambda i: i.worn != worn):
            if item.id == ref or item.name.lower() == wanted:
                return item
        # "healing potion" for "Potion of Healing": the one item with all those words.
        words = set(re.findall(r"[a-z0-9]+", wanted)) - {"of", "the", "a", "my"}
        close = [
            i for i in self.items
            if words and words <= set(re.findall(r"[a-z0-9]+", i.name.lower()))
        ]
        if len(close) == 1:
            return close[0]
        raise RuleError(f"{self.name} has no item called {ref!r}")

    def add_item(
        self, name: str, quantity: int = 1, item_type: str = "gear", properties: dict | None = None
    ) -> Item:
        if not 1 <= quantity <= MAX_ITEM_QUANTITY:
            raise RuleError("Invalid item quantity")
        new = Item(name=name, quantity=quantity, item_type=item_type, properties=properties or {})
        for item in self.items:
            if item.stacks_with(new):
                item.quantity = min(MAX_ITEM_QUANTITY, item.quantity + quantity)
                return item
        if len(self.items) >= MAX_ITEMS:
            raise RuleError("Inventory is full")
        self.items = [*self.items, new]
        return new

    def remove_item(self, ref: str, quantity: int = 1) -> Item:
        item = self.find_item(ref, worn=False)
        if not 1 <= quantity <= item.quantity:
            raise RuleError(f"{self.name} only has {item.quantity} x {item.name}")
        lent = self.lent_hp
        item.quantity -= quantity
        if item.quantity == 0:
            self.items = [i for i in self.items if i.id != item.id]
            if item.worn:
                self.refit(lent)
        return item
