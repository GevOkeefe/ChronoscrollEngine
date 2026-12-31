"""Character state and the rules that change it.

These models are pure: no database, network or model calls. The turn manager
mutates copies of them and persists the result.
"""

import re
from dataclasses import replace
from uuid import uuid4

from pydantic import BaseModel, Field

from app.rules.data import ABILITIES, CLASSES, CONDITIONS, SKILLS, SUBCLASSES
from app.rules.dice import Advantage, D20Result, RandomSource, roll_d20, roll_dice
from app.rules.origins import BACKGROUNDS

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
    auto_shield: bool = False  # the server may cast Shield when it stops a hit
    auto_counterspell: bool = False  # and Counterspell when a creature casts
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
    # Lasting effects: raging, guarded, inspired (the value is the die), aided (the hit
    # points the Aid spell lends; spells otherwise live on the game state).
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

    @property
    def feat(self) -> str:
        return BACKGROUNDS[self.background].feat

    @property
    def proficiency_bonus(self) -> int:
        return 2 + (self.level - 1) // 4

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
        return self.race == "dwarf" or self.subrace == "stout"

    def modifier(self, ability: str) -> int:
        return calculate_modifier(ability, self.abilities[ability])

    def skill_modifier(self, skill: str) -> int:
        if skill not in SKILLS:
            raise RuleError(f"Unknown skill: {skill}")
        bonus = self.proficiency_bonus if skill in self.skills else 0
        return self.modifier(SKILLS[skill]) + bonus

    def save_modifier(self, ability: str) -> int:
        bonus = self.proficiency_bonus if ability in self.rules.saving_throws else 0
        return self.modifier(ability) + bonus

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
            modifier = self.modifier(name)
        else:
            modifier = self.skill_modifier(name)
        result = roll_d20(modifier + bonus, advantage, rng)
        if "inspired" not in self.effects:
            return result
        extra = self.take_inspiration(rng)
        return replace(
            result, total=result.total + extra,
            breakdown=f"{result.breakdown} + {extra} inspiration = {result.total + extra}",
        )

    # --- hit points -----------------------------------------------------

    def heal_character(self, hp_amount: int) -> int:
        """Restore hit points and return how many were actually regained.

        Healing never exceeds max HP, cannot revive the dead, and wakes a
        character who was at 0 HP (clearing death saving throws).
        """
        if hp_amount < 0:
            raise RuleError("Healing amount cannot be negative")
        if self.status == "dead":
            raise RuleError(f"{self.name} is dead; ordinary healing has no effect")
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
        if remaining == 0:
            return f"{self.name}'s temporary HP absorbs {absorbed} damage"
        if self.hp == 0:
            self.death_successes = 0
            self.death_failures = 3 if remaining >= self.max_hp else min(
                3, self.death_failures + (2 if critical else 1)
            )
            return f"{self.name} takes {remaining} damage while down ({self.status})"
        overflow = remaining - self.hp
        self.hp = max(0, self.hp - remaining)
        if self.hp > 0:
            return f"{self.name} takes {remaining} damage ({self.hp}/{self.max_hp} HP)"
        self.set_condition("unconscious", True)
        if overflow >= self.max_hp:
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
        self.max_hp += amount
        self.effects = {**self.effects, "aided": str(amount)}
        return self.heal_character(amount)

    def end_aid(self) -> None:
        if lent := int(self.effects.get("aided", 0)):
            self.max_hp -= lent
            self.hp = min(self.hp, self.max_hp)
            self.effects = {k: v for k, v in self.effects.items() if k != "aided"}

    def death_save(
        self, rng: RandomSource | None = None, bonus: int = 0, advantage: Advantage = "none",
    ) -> str:
        if self.status != "dying":
            raise RuleError("Death saving throws are only made while dying")
        roll = roll_d20(0, advantage, rng)
        if roll.natural == 20:
            self.heal_character(1)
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
        """Whether the character carries armor their class can use (it counts as worn)."""
        return any(
            i.properties.get("armor") in self.rules.armor
            and i.properties["armor"] != "shield" for i in self.items
        )

    def unarmored_class(self, base: int) -> int:
        """Armor class without armor when a spell sets its base (Mage Armor)."""
        subclass = self.subclass_rules
        return armor_class_for(
            self.rules, self.abilities, self.items, subclass.ac_bonus if subclass else 0, base
        )

    def refit_armor(self) -> None:
        """Recompute Armor Class after armor is gained or lost."""
        subclass = self.subclass_rules
        self.armor_class = armor_class_for(
            self.rules, self.abilities, self.items, subclass.ac_bonus if subclass else 0
        )

    # --- rests and resources --------------------------------------------

    def spend_hit_die(self, rng: RandomSource | None = None) -> str:
        if self.hp == 0:
            raise RuleError("A character at 0 HP cannot spend hit dice")
        if self.hit_dice_remaining < 1:
            raise RuleError("No hit dice remaining")
        roll = roll_dice(f"1d{self.rules.hit_die}", rng)
        self.hit_dice_remaining -= 1
        healed = self.heal_character(max(0, roll.total + self.modifier("con")))
        return f"Hit die {roll.total}: {self.name} regains {healed} HP"

    def short_rest(self, hit_dice: int = 0, rng: RandomSource | None = None) -> list[str]:
        if self.hp == 0:
            raise RuleError("A character needs at least 1 HP to rest")
        if not 0 <= hit_dice <= self.hit_dice_remaining:
            raise RuleError(f"Only {self.hit_dice_remaining} hit dice remaining")
        log = [f"{self.name} takes a short rest"]
        self._recover(("ki", "second_wind", "action_surge", "channel", "wild_shape")
                      + (("inspiration",) if self.level >= 5 else ()))
        if self.rules.caster == "pact":
            for pool in self.spell_slots.values():
                pool.used = 0
            log.append(f"{self.name}'s pact magic returns")
        for _ in range(hit_dice):
            if self.hp == self.max_hp:
                break
            log.append(self.spend_hit_die(rng))
        if hit_dice == 0 and self.hp < self.max_hp:
            log.append(
                f"{self.name} spends no hit dice and stays at {self.hp}/{self.max_hp} HP"
            )
        return log

    def long_rest(self) -> list[str]:
        if self.hp == 0:
            raise RuleError("A character needs at least 1 HP to rest")
        self.end_aid()
        self.hp = self.max_hp
        self.temp_hp, self.temp_from = 0, ""
        for pool in self.spell_slots.values():
            pool.used = 0
        self.feat_cast_used = False
        self.resources_used = {}
        self.effects = {}
        self.hit_dice_remaining = self.level  # all spent hit dice return
        self.death_successes = self.death_failures = 0
        return [f"{self.name} completes a long rest: HP, hit dice and spell slots restored"]

    def _recover(self, keys: tuple[str, ...]) -> None:
        self.resources_used = {
            k: v for k, v in self.resources_used.items() if k not in keys
        }
        self.effects = {k: v for k, v in self.effects.items() if k == "aided"}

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

    def find_item(self, ref: str) -> Item:
        wanted = ref.strip().lower()
        for item in self.items:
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
        for item in self.items:
            if item.name.lower() == name.lower() and item.item_type == item_type:
                item.quantity = min(MAX_ITEM_QUANTITY, item.quantity + quantity)
                return item
        if len(self.items) >= MAX_ITEMS:
            raise RuleError("Inventory is full")
        item = Item(name=name, quantity=quantity, item_type=item_type, properties=properties or {})
        self.items = [*self.items, item]
        if "armor" in item.properties:
            self.refit_armor()
        return item

    def remove_item(self, ref: str, quantity: int = 1) -> Item:
        item = self.find_item(ref)
        if not 1 <= quantity <= item.quantity:
            raise RuleError(f"{self.name} only has {item.quantity} x {item.name}")
        item.quantity -= quantity
        if item.quantity == 0:
            self.items = [i for i in self.items if i.id != item.id]
            if "armor" in item.properties:
                self.refit_armor()
        return item


def armor_class_for(
    rules, abilities: dict[str, int], items: list[Item], bonus: int, unarmored_base: int = 0
) -> int:
    """Best armor the class can use (or unarmored defense), plus shield and bonus."""
    dex = calculate_modifier("dex", abilities["dex"])
    worn = []
    shield = 0
    for item in items:
        kind = item.properties.get("armor")
        if kind not in rules.armor:
            continue
        if kind == "shield":
            shield = item.properties["bonus"]
            continue
        cap = item.properties.get("dex_cap")
        if cap == 0:  # heavy armor ignores Dexterity, good or bad
            added = 0
        else:
            added = dex if cap is None else min(dex, cap)
        worn.append(item.properties["base"] + added)
    if worn:
        base = max(worn)
    else:
        base = 10 + dex
        if rules.unarmored_ability:
            extra = calculate_modifier(
                rules.unarmored_ability, abilities[rules.unarmored_ability]
            )
            base += max(0, extra)
        base = max(base, unarmored_base + dex)
    return base + shield + bonus

