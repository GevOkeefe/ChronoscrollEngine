"""Creatures that slip out of sight or turn invisible during a fight, and how they are found.

There are no positions and no light here. A creature tries to hide once in a fight, against
the best passive Perception of the party. While it is hidden nothing of the party's reaches
it. It gives itself away with its next attack, unless a search finds it first, and whoever
finds it points it out to everybody.
"""

from app.game.state import FAILED, INCAPACITATING, PASSED, Enemy
from app.rules.character import Character
from app.rules.data import MONSTERS
from app.rules.dice import roll_d20
from app.rules.monsters import ALL_MONSTERS
from app.rules.sheet import passive_perception

TRIED = "Hide"  # in `Enemy.spent`: its one attempt is over
SEARCHES = frozenset({"perception", "investigation"})
# It cannot slip away from these.
_PINNED = ("loses_turn", "exposed", "helpless", "snared")


class HidingMixin:
    """The part of TurnContext that decides who can be seen."""

    # --- who is in sight ----------------------------------------------------

    def in_sight(self) -> list[Enemy]:
        return [e for e in self.living_enemies() if not e.hidden]

    def lost_from_sight(self) -> list[Enemy]:
        return [e for e in self.living_enemies() if e.hidden]

    def unseen_foe(self, enemy: Enemy) -> bool:
        """Invisible, even if the party knows where it is. Faerie Fire undoes that."""
        return enemy.invisible and not any(
            s.spell == "faerie_fire" for s, _ in self.spells_on(enemy.id))

    def _watch(self) -> tuple[int, str]:
        """The best passive Perception of the party's side, and whose it is."""
        eyes = [
            (passive_perception(c), c.name) for c in self.state.characters.values()
            if c.status == "ok" and not (INCAPACITATING | {"blinded"}) & set(c.conditions)
        ]
        eyes += [(ALL_MONSTERS[c.monster].perception, c.name) for c in self.state.companions]
        return max(eyes, default=(0, ""), key=lambda one: one[0])

    # --- out of sight -------------------------------------------------------

    def _can_hide(self, enemy: Enemy) -> bool:
        """Once in a fight, free to move, and never more than half of them at a time."""
        away, all_of_them = len(self.lost_from_sight()), len(self.living_enemies())
        return (
            enemy.hp > 0 and not enemy.hidden and TRIED not in enemy.spent
            and away < max(1, all_of_them // 2)
            and bool(self.prey()) and not self.prey_of(enemy)
            and not any(self.under(enemy.id, trait) for trait in _PINNED)
        )

    def _hide(self, enemy: Enemy, done: str, tried: str) -> None:
        """`tried` is said of one that is noticed: a model told that it "slips away" would
        have it gone from the story."""
        enemy.spent = [*enemy.spent, TRIED]
        monster = MONSTERS[enemy.monster]
        skill = monster.initiative if monster.stealth is None else monster.stealth
        roll = roll_d20(max(skill, monster.hiding.stealth), "none", self.rng)
        needed, who = self._watch()
        unnoticed = roll.total >= needed
        enemy.hidden = max(1, roll.total) if unnoticed else 0
        watcher = f" ({who})" if who else ""
        self.record(
            f"{enemy.name} {done if unnoticed else tried}: stealth {roll.breakdown} vs "
            f"passive perception {needed}{watcher}, "
            f"{'out of sight' if unnoticed else 'noticed and still there'}",
            FAILED if unnoticed else PASSED,
        )

    def slip_away(self, enemy: Enemy) -> None:
        """A goblin's bonus action, once it has attacked. One against one it stays and
        fights: in the simulation it cost a hero alone too many fights."""
        duel = len(self.living_enemies()) == 1 and len(self.prey()) == 1
        if MONSTERS[enemy.monster].hiding.slips and not duel and self._can_hide(enemy):
            self._hide(enemy, "slips away", "tries to slip away")

    def vanish(self, enemy: Enemy) -> bool:
        """An imp that is badly hurt spends its turn on turning invisible."""
        if (
            not MONSTERS[enemy.monster].hiding.vanishes or enemy.hp * 2 >= enemy.max_hp
            or not self._can_hide(enemy)
        ):
            return False
        enemy.invisible = True
        self._hide(enemy, "turns invisible", "turns invisible")
        return True

    # --- and back -----------------------------------------------------------

    def show(self, enemy: Enemy) -> None:
        """Whatever it does to the party gives it away."""
        if not (enemy.hidden or enemy.invisible):
            return
        enemy.hidden, enemy.invisible = 0, False
        if enemy.hp > 0:
            self.record(f"{enemy.name} is in sight again")

    def search(self, character: Character, total: int) -> None:
        """A check to find those who hide. On a tie things stay as they were."""
        hiding = self.lost_from_sight()
        if not hiding:
            return
        found = [e for e in hiding if total > e.hidden]
        for enemy in found:
            enemy.hidden = 0
            still = ", though it stays invisible" if self.unseen_foe(enemy) else ""
            self.record(f"{character.name} finds {enemy.name}{still}", PASSED)
        if not found:
            self.record(f"{character.name} finds nobody", FAILED)
