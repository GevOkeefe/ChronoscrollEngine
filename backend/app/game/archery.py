"""Creatures that shoot, throw and spin webs.

There are no positions. Every creature that can does so once, while the sides close in.
After that up to half of those standing stay back with their bows, until somebody attacks
them hand to hand; the others, and all who throw, fight up close.
"""

from app.game.state import Companion, Enemy, GameState, _combine
from app.rules.character import Character
from app.rules.data import MONSTERS
from app.rules.dice import Advantage
from app.rules.monsters import Attack


def _has_bow(enemy: Enemy) -> bool:
    shots = MONSTERS[enemy.monster].shots
    return bool(shots) and not shots[0].thrown


def stays_back(state: GameState, enemy: Enemy) -> bool:
    """Whether it is one of those who keep shooting."""
    standing = [e for e in state.encounter.enemies if e.hp > 0]
    archers = [e.id for e in standing if _has_bow(e) and not e.engaged]
    return enemy.id in archers[:len(standing) // 2]


class ArcheryMixin:
    """The part of TurnContext that decides who fights from afar."""

    def choose_attacks(self, enemy: Enemy) -> tuple[tuple[Attack, ...], bool]:
        """Its shots (and True), or its weapons for fighting hand to hand, from where there
        is no way back."""
        monster = MONSTERS[enemy.monster]
        afar = (
            bool(monster.shots) and not enemy.engaged and self.prey_of(enemy) is None
            and (not enemy.opened or stays_back(self.state, enemy))
        )
        enemy.opened = True
        enemy.engaged = enemy.engaged or not afar
        return (monster.shots, True) if afar else (monster.attacks, False)

    def throw_web(
        self, enemy: Enemy, target: Character | Companion, advantage: Advantage
    ) -> list[str] | None:
        """A web instead of its attacks, for someone who can still move. None: it has none."""
        web = MONSTERS[enemy.monster].web
        if (
            web is None or isinstance(target, Companion) or self.prey_of(enemy)
            or "restrained" in target.conditions
            or not self.ready(enemy, web.attack.name, web.recharge)
        ):
            return None
        enemy.spent = [*enemy.spent, web.attack.name]
        enemy.opened = True
        # A shot is hard with an opponent at arm's length.
        mode = _combine(advantage, "disadvantage" if enemy.engaged else "none")
        return self.strike(enemy, web.attack, target, mode, f" from afar ({web.attack.name})")

    def ready(self, enemy: Enemy, name: str, recharge: int | None) -> bool:
        """Whether it can use this again; what recharges does so on a d6."""
        if name in enemy.spent and recharge and self.die(6) >= recharge:
            enemy.spent = [s for s in enemy.spent if s != name]
        return name not in enemy.spent
