"""Creatures that slip out of sight, turn invisible or step into the Ethereal Plane during a
fight, and how they are found.

There are no positions here. A creature tries to hide once in a fight, against
the best passive Perception of the party. While it is hidden nothing of the party's reaches
it. It gives itself away with its next attack, unless a search finds it first, and whoever
finds it points it out to everybody. Nothing reaches the Ethereal Plane, and no search
either; who went there is back with its next attack. Whoever can see the invisible (the spell,
or a Lantern of Revealing) points such creatures out as well.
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
            (self.dimmed(passive_perception(c)), c.name) for c in self.state.characters.values()
            if c.status == "ok" and not (INCAPACITATING | {"blinded"}) & set(c.conditions)
        ]
        eyes += [(ALL_MONSTERS[c.monster].perception, c.name) for c in self.state.companions]
        return max(eyes, default=(0, ""), key=lambda one: one[0])

    def sees(self, character: Character) -> bool:
        """Whether the invisible is plain to this character, by a spell or a lantern's light."""
        return "blinded" not in character.conditions and (
            self.under(character.id, "sees") or any(
                i.gear.magic == "lantern of revealing"
                for c in self.state.characters.values() if c.status == "ok" for i in c.items)
        )

    def seer(self) -> Character | None:
        return next((
            c for c in self.state.characters.values()
            if c.status == "ok" and not INCAPACITATING & set(c.conditions) and self.sees(c)
        ), None)

    def point_out(self) -> None:
        """Someone sees the invisible: nobody stays hidden by that alone."""
        if (seer := self.seer()) is None:
            return
        for enemy in self.lost_from_sight():
            if enemy.invisible and not enemy.ethereal:
                enemy.hidden = 0
                self.record(f"{seer.name} sees {enemy.name}, invisible or not", PASSED)

    # --- out of sight -------------------------------------------------------

    def _can_hide(self, enemy: Enemy) -> bool:
        """Once in a fight, free to move, and never more than half of them at a time."""
        away, all_of_them = len(self.lost_from_sight()), len(self.living_enemies())
        return (
            enemy.hp > 0 and not (enemy.hidden or enemy.possesses) and TRIED not in enemy.spent
            and away < max(1, all_of_them // 2)
            and bool(self.prey()) and not self.prey_of(enemy)
            and not any(self.under(enemy.id, trait) for trait in _PINNED)
        )

    def _hide(self, enemy: Enemy, done: str, tried: str) -> None:
        """`tried` is said of one that is noticed: a model told that it "slips away" would
        have it gone from the story."""
        enemy.spent = [*enemy.spent, TRIED]
        self.as_it_leaves(enemy)
        if enemy.hp <= 0:
            return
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
        fights, and so does a phase spider against one or two: in the simulation it cost
        small parties too many fights."""
        hiding = MONSTERS[enemy.monster].hiding
        few = len(self.prey())
        duel = few <= 2 if hiding.phases else few == 1 and len(self.living_enemies()) == 1
        if duel or not (hiding.slips or hiding.phases) or not self._can_hide(enemy):
            return
        if hiding.phases:
            self._step_out(enemy)
        elif not (hiding.shade and self.state.encounter.light == "sun"):
            self._hide(enemy, "slips away", "tries to slip away")

    def _step_out(self, enemy: Enemy) -> None:
        enemy.spent = [*enemy.spent, TRIED]
        enemy.hidden, enemy.ethereal = 1, True
        self.record(f"{enemy.name} fades into the Ethereal Plane, out of reach", FAILED)

    def vanish(self, enemy: Enemy) -> bool:
        """An imp that is badly hurt spends its turn on turning invisible, a ghost on leaving
        this plane."""
        hiding = MONSTERS[enemy.monster].hiding
        if (
            not (hiding.vanishes or hiding.steps_out) or enemy.hp * 2 >= enemy.max_hp
            or not self._can_hide(enemy)
        ):
            return False
        if hiding.steps_out:
            self._step_out(enemy)
            return True
        enemy.invisible = True
        if seer := self.seer():
            enemy.spent = [*enemy.spent, TRIED]
            self.record(f"{enemy.name} turns invisible, but {seer.name} still sees it", PASSED)
            return True
        self._hide(enemy, "turns invisible", "turns invisible")
        return True

    # --- and back -----------------------------------------------------------

    def show(self, enemy: Enemy) -> None:
        """Whatever it does to the party gives it away."""
        if not (enemy.hidden or enemy.invisible):
            return
        back = "is back from the Ethereal Plane" if enemy.ethereal else "is in sight again"
        enemy.hidden, enemy.invisible, enemy.ethereal = 0, False, False
        if enemy.hp > 0:
            self.record(f"{enemy.name} {back}")
            self.spring("appears", enemy)

    def search(self, character: Character, total: int) -> None:
        """A check to find those who hide. On a tie things stay as they were."""
        hiding = [e for e in self.lost_from_sight() if not e.ethereal]
        if not hiding:
            return
        found = [e for e in hiding if total > e.hidden]
        for enemy in found:
            enemy.hidden = 0
            still = ", though it stays invisible" if self.unseen_foe(enemy) else ""
            self.record(f"{character.name} finds {enemy.name}{still}", PASSED)
            self.spring("appears", enemy)
        if not found:
            self.record(f"{character.name} finds nobody", FAILED)
