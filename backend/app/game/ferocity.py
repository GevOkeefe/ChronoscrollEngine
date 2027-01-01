"""Creatures that charge, rampage, burn whoever strikes them, or burst when they die.

There are no positions. A creature charges in the turn in which it closes in, so once a fight,
and not at all if somebody struck it hand to hand first. Flames and bursts reach whoever fights
it hand to hand, unless with a weapon of long reach.
"""

from dataclasses import replace

from app.game.state import Companion, Enemy
from app.rules.character import Character, Item
from app.rules.data import MONSTERS
from app.rules.dice import Advantage
from app.rules.equipment import weapon_traits
from app.rules.monsters import Attack
from app.rules.riders import Rider


class FerocityMixin:
    """The part of TurnContext for what makes some creatures fierce."""

    # --- on their turn ----------------------------------------------------

    def charge(self, enemy: Enemy, attacks: tuple[Attack, ...]) -> tuple[Attack, ...]:
        """Its attacks as it closes in: the one it charges with comes first, with more force."""
        rush = MONSTERS[enemy.monster].rush
        if rush is None or self.prey_of(enemy) or self.under(enemy.id, "snared"):
            return attacks
        # In place of one of its blows, rather the same than another.
        given = next((i for i, a in enumerate(attacks) if a.name == rush.attack.name), 0)
        charge, attack = rush.charge, rush.attack
        if charge.extra:
            dice, kind = charge.extra
            attack = replace(attack, damage=(
                *attack.damage, (dice, kind or attack.damage[0][1])))
        if charge.dc:
            attack = replace(attack, also=Rider("str", charge.dc, conditions=("prone",)))
        return (replace(attack, rushing=charge.name),
                *(a for i, a in enumerate(attacks) if i != given))

    def press_on(
        self, enemy: Enemy, target: Character | Companion, charged: bool, stood: bool,
        advantage: Advantage,
    ) -> list[str]:
        """A bonus action after its attacks: on someone it knocked down, or, when its victim
        has fallen, on somebody else."""
        monster = MONSTERS[enemy.monster]
        if enemy.hp == 0 or self.under(enemy.id, "one_attack"):
            return []
        if target.hp and charged and monster.rush.follow and not isinstance(target, Companion) \
                and "prone" in target.conditions:
            attack = monster.rush.follow
            return self.strike(enemy, attack, target, advantage, f" again ({attack.name})")
        others = [i for i in self.prey() if i != target.id]
        if monster.rampage and stood and target.hp == 0 and others:
            around = [*self.state.characters.values(), *self.state.companions]
            chosen = others[self.die(len(others)) - 1]
            self.record(f"{enemy.name} goes on a rampage")
            return self.strike(
                enemy, monster.rampage, next(c for c in around if c.id == chosen),
                "none", f" ({monster.rampage.name})",
            )
        return []

    # --- for whoever comes close -------------------------------------------

    def contact(
        self, enemy: Enemy, fighter: Character | Companion, weapon: Item | None = None,
        hit: bool = True,
    ) -> list[str]:
        """What a blow struck hand to hand brings upon the one who struck it."""
        kind = str(weapon.properties.get("weapon", "")) if weapon else ""
        if "reach" in weapon_traits(kind):
            return []
        searing, lines = MONSTERS[enemy.monster].traits.searing, []
        if hit and searing and fighter.hp:
            dice, burn = searing
            amount = self._roll(dice).total
            if isinstance(fighter, Companion):
                outcome, amount = self.hurt_companion(fighter, [(amount, burn)]), 0
            else:
                outcome, amount = self.harm(fighter, [(amount, burn)])
            lines.append(self.record(f"{enemy.name} burns whoever touches it: {outcome}"))
            if amount:
                lines += self.aftermath(fighter, amount)
        return lines + self.burst(enemy, fighter)

    def burst(self, enemy: Enemy, near: Character | Companion) -> list[str]:
        """A mephit's end, for the one who stands next to it."""
        burst = MONSTERS[enemy.monster].burst
        if burst is None or enemy.hp:
            return []
        lines = [self.record(f"{enemy.name} bursts")]
        caught = [near] if not burst.wide else [
            *self.state.characters.values(), *self.state.companions]
        caught = [c for c in caught if c.hp > 0]
        if burst.power:
            for target in caught:
                if self._open_to_power(enemy, burst.power, target):
                    lines += self._daunt(enemy, burst.power, target)
            return lines
        rolled = self._roll(burst.dice).total
        return lines + self.blast(
            caught, burst.ability, burst.dc, rolled, burst.kind, burst.half, foe=enemy)
