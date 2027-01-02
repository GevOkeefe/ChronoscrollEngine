"""Lycanthropes that change their shape, and the dead that do not rest.

A wraith calls a specter out of someone who died in this fight. A shadow or a wight marks
those it strikes down: if they die, they come back while the party rests.
"""

from app.game.state import (
    FAILED, MAX_LIVING_ENEMIES, Companion, Enemy, Restless,
)
from app.rules.character import Character
from app.rules.data import MONSTERS
from app.rules.monsters import Attack

CALLED = {"zombie": "Risen {}"}  # the body itself; anything else is "Shadow of Mira"


class RisingMixin:
    """The part of TurnContext about other forms and the undead that heroes become."""

    # --- lycanthropes -------------------------------------------------------

    def change_shape(self, enemy: Enemy) -> bool:
        """Once it is hurt, a lycanthrope, in human or animal form, spends a turn on its
        hybrid form. Only its armor and its attacks are different; it keeps its wounds."""
        other = MONSTERS.get(MONSTERS[enemy.monster].changes_to)
        if other is None or enemy.hp >= enemy.max_hp:
            return False
        kind, before = other.called[0].lower(), enemy.name
        if MONSTERS[enemy.monster].poses_as:  # nobody takes it for an animal any more
            enemy.name = before.replace(MONSTERS[enemy.monster].called[0], other.called[0])[:40]
        enemy.monster, enemy.armor_class = other.key, other.armor_class
        self.record(f"{before} changes shape: half human, half beast, a {kind}", FAILED)
        return True

    def change_back(self, enemy: Enemy) -> str:
        """In death it is human again, which is what there is to search."""
        human = MONSTERS.get(MONSTERS[enemy.monster].dies_as)
        if human is None:
            return ""
        enemy.monster = human.key
        return " and turns human again"

    # --- a wraith's specter -------------------------------------------------

    def call_spirit(self, enemy: Enemy) -> bool:
        """Once a fight, and once for each of the dead."""
        raises = MONSTERS[enemy.monster].raises
        if raises is None or raises[0] in enemy.spent:
            return False
        fought = {entry.id for entry in self.state.encounter.order}
        called = {e.name for e in self.state.encounter.enemies}
        fallen = next((
            c for c in self.state.characters.values()
            if c.status == "dead" and c.id in fought  # not one who was dead before it began
            and _name(raises[1], c) not in called
        ), None)
        if fallen is None or len(self.living_enemies()) >= MAX_LIVING_ENEMIES:
            return False
        enemy.spent = [*enemy.spent, raises[0]]
        self.record(f"{enemy.name} calls the spirit of {fallen.name}", FAILED)
        self.spawn_enemy(raises[1], _name(raises[1], fallen))
        return True

    # --- those who come back ------------------------------------------------

    def mark_fallen(self, attack: Attack, target: Character | Companion) -> None:
        """Remember whom such an attack brought down; it matters only if they die."""
        rises = attack.rider and attack.rider.rises
        if not rises or isinstance(target, Companion) or target.hp:
            return
        if rises.not_evil and target.alignment.endswith("_evil"):
            return
        encounter = self.state.encounter
        encounter.restless = [
            *(r for r in encounter.restless if r.character_id != target.id),
            Restless(character_id=target.id, monster=rises.monster, slow=rises.slow),
        ]

    def settle_spirits(self) -> None:
        """Whoever lives after all has nothing to come back from."""
        characters, encounter = self.state.characters, self.state.encounter
        encounter.restless = [
            r for r in encounter.restless
            if r.character_id in characters and not characters[r.character_id].hp
        ]

    def who_rises(self, kind: str) -> list[Restless]:
        """Who comes back during this rest."""
        self.settle_spirits()
        return [
            r for r in self.state.encounter.restless
            if self.state.characters[r.character_id].status == "dead"
            and (kind == "long" or not r.slow)
        ]

    def rise(self, risen: list[Restless]) -> None:
        encounter = self.state.encounter
        encounter.restless = [r for r in encounter.restless if r not in risen]
        for one in risen[:MAX_LIVING_ENEMIES]:
            fallen = self.state.characters[one.character_id]
            self.record(f"Something stirs where {fallen.name} lies")
            self.spawn_enemy(one.monster, _name(one.monster, fallen))


def _name(monster: str, fallen: Character) -> str:
    kind = MONSTERS[monster].name
    return CALLED.get(monster, f"{kind} of {{}}").format(fallen.name)[:40]
