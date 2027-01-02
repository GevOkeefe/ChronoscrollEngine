"""A night hag the party ran from comes to them in their sleep.

She steals the rest of one sleeper a night, and some of their life with it.
"""

from app.game.state import FAILED, PASSED, Affliction
from app.rules.character import Character
from app.rules.data import MONSTERS

NIGHTS = 3  # after that she looks for other sleepers
NIGHTMARES = "nightmares"


class NightmaresMixin:
    """The part of TurnContext about what haunts the sleeping."""

    def stay_haunted(self) -> None:
        """The party leaves a fight: whoever haunts sleepers remembers them."""
        for enemy in self.living_enemies():
            if MONSTERS[enemy.monster].haunts:
                self.state.encounter.haunter = enemy.monster
                self.state.encounter.haunted = NIGHTS

    def sheltered(self) -> set[str]:
        """Whom Protection from Evil and Good guards as they lie down."""
        haunter = self.state.encounter.haunter
        kind = MONSTERS[haunter].kind if haunter in MONSTERS else ""
        return {
            c.id for c in self.state.characters.values()
            if any(e.veiled and kind in e.veiled_from for _, e in self.spells_on(c.id))
        }

    def visited(self, asleep: list[Character], sheltered: set[str]) -> Character | None:
        """Who has the nightmares tonight, if she still follows the party."""
        encounter = self.state.encounter
        if not encounter.haunted:
            return None
        encounter.haunted -= 1
        near = [c for c in asleep if c.hp > 0 and c.race != "elf" and not self.is_stone(c)]
        open_to_her = [c for c in near if c.id not in sheltered]
        if not open_to_her:
            if near:
                self.record("Something circles the sleepers all night and cannot touch them",
                            PASSED)
            return None
        return open_to_her[self.die(len(open_to_her)) - 1]

    def give_nightmares(self, sleeper: Character) -> None:
        """No benefit from the rest, and less life until they sleep in peace."""
        encounter = self.state.encounter
        lost = self._roll(MONSTERS[encounter.haunter].haunts).total
        known = next((a for a in self.suffering(sleeper, "drain") if a.name == NIGHTMARES), None)
        if known is None:
            known = Affliction(target_id=sleeper.id, harm="drain", name=NIGHTMARES, lasts="day",
                               source=MONSTERS[encounter.haunter].name)
            self._keep(known)
        known.drained += lost
        self.record(f"{sleeper.name} has dreadful nightmares and finds no rest", FAILED)
        self.record(f"{sleeper.name}'s maximum HP falls by {lost}", FAILED)
        self.settle_harm(sleeper)
