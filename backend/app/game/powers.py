"""Creatures' powers that frighten, blind, sicken or stun, and a duergar's growth.

What a power does to a character is an `Affliction`, like the effect of a hit. Some end with
a saving throw, others after a few of the creature's turns have begun or ended (`beats`).
"""

import re

from app.game.state import FAILED, PASSED, Affliction, Companion, Enemy
from app.rules.character import Character
from app.rules.data import MONSTERS
from app.rules.powers import Power

_DICE = re.compile(r"(\d+)d")
MISSED_BY = 5  # so far below the DC a save fails badly


class PowersMixin:
    """The part of TurnContext that plays the creatures' powers."""

    # --- growing ----------------------------------------------------------

    def grow(self, enemy: Enemy) -> bool:
        """A duergar spends its first turn on growing to twice its size."""
        if not MONSTERS[enemy.monster].grows or enemy.large:
            return False
        enemy.large = True
        self.record(f"{enemy.name} grows to twice its size")
        return True

    @staticmethod
    def grown(enemy: Enemy, dice: str) -> str:
        """Its weapon dice, twice as many once it has grown."""
        if not enemy.large:
            return dice
        return _DICE.sub(lambda found: f"{2 * int(found[1])}d", dice)

    # --- frightening ------------------------------------------------------

    def use_power(self, enemy: Enemy, target: Character | Companion) -> list[str]:
        """Everything it says and does with its power; nothing if there is no use for it."""
        power = MONSTERS[enemy.monster].power
        if power is None:
            return []
        around = self.state.characters.values() if power.crowd else [target]
        reached = [c for c in around if self._open_to_power(enemy, power, c)]
        if not reached or not self.ready(enemy, power.name, power.recharge):
            return []
        if power.once or power.recharge:
            enemy.spent = [*enemy.spent, power.name]
        lines = [self.record(f"{enemy.name} uses {power.name}")]
        for character in reached:
            lines += self._daunt(enemy, power, character)
        return lines

    def _open_to_power(
        self, enemy: Enemy, power: Power, target: Character | Companion
    ) -> bool:
        """Companions have no conditions; some characters are safe or suffer already."""
        return (
            not isinstance(target, Companion) and target.hp > 0 and not self.is_stone(target)
            and power.condition not in target.conditions
            and f"{target.id}:{enemy.monster}" not in self.state.encounter.braved
            and not (power.seen and "blinded" in target.conditions)
            and not (power.condition == "frightened" and self.under(target.id, "fearless"))
            and not (power.condition == "poisoned" and target.worn.unpoisoned)
        )

    def _daunt(self, enemy: Enemy, power: Power, target: Character) -> list[str]:
        """The saving throw against a power, and what it does to those who fail."""
        hardy = power.condition == "poisoned" and self.hardy(target)
        roll = self.check(
            target, power.ability, "advantage" if hardy else "none", save=True,
            spell=power.magic, foe=enemy,
        )
        saved = roll.total >= power.dc
        lines = [self.record(
            f"{target.name} {power.ability} save vs DC {power.dc}: {roll.breakdown}, "
            f"{'success' if saved else 'failure'}", PASSED if saved else FAILED,
        )]
        if saved:
            if power.immunity:
                encounter = self.state.encounter
                encounter.braved = [*encounter.braved, f"{target.id}:{enemy.monster}"]
            return lines
        conditions = [power.condition]
        if power.worse and roll.total <= power.dc - MISSED_BY and not (
            power.worse == "paralyzed" and target.worn.free
        ):
            conditions.append(power.worse)
        fresh = [c for c in conditions if c not in target.conditions]
        for condition in conditions:
            target.set_condition(condition, True)
        self._keep(Affliction(
            target_id=target.id, source_id=enemy.id, source=enemy.name, conditions=conditions,
            ability=power.ability if power.saves_again else "",
            dc=power.dc if power.saves_again else 0, beats=power.beats, hard=power.hard,
        ))
        lines.append(self.record(f"{target.name} is {' and '.join(fresh)}", FAILED))
        return [*lines, *self.test_concentration(target)]

    # --- wearing off ------------------------------------------------------

    def pass_beat(self, enemy_id: str) -> None:
        """One of its turns begins or ends: what it did for a while draws to a close."""
        for affliction in list(self.state.encounter.afflictions):
            if affliction.source_id == enemy_id and affliction.beats:
                affliction.beats -= 1
                if not affliction.beats:
                    self._wear_off(affliction)

    def _wear_off(self, affliction: Affliction) -> None:
        self._free(affliction)
        target = self.state.characters.get(affliction.target_id)
        over = [c for c in affliction.conditions if target and c not in target.conditions]
        if over and target.hp:
            self.record(f"{target.name} is no longer {' or '.join(over)}", PASSED)
