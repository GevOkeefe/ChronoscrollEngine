"""Heroic Inspiration: the Dungeon Master's reward for good play, spent on rolling again.

A character holds one at most. After a failed roll the player sees the die and is asked; the
new die counts, even if it is worse. Not to be confused with the die a bard gives away.
"""

from dataclasses import replace

from app.game.asking import NO, YES
from app.game.state import PASSED
from app.rules.character import Character, RuleError
from app.rules.dice import D20Result
from app.rules.reactions import mode

EVERY = 10  # actions of the party between two awards to the same character


class InspirationMixin:
    """The part of TurnContext that gives inspiration and spends it."""

    def award_inspiration(self, character_id: str) -> str:
        """Given by hand, as often as the Dungeon Master likes."""
        character = self.character(character_id)
        if character.status == "dead":
            raise RuleError(f"{character.name} is dead")
        if character.heroic_inspiration:
            raise RuleError(f"{character.name} has Heroic Inspiration already")
        character.heroic_inspiration = True
        self.state.encounter.inspired = {**self.state.encounter.inspired, character.id: EVERY}
        return self.record(f"{character.name} gains Heroic Inspiration", PASSED)

    def reward(self, character_id: str) -> str:
        """Given by the game itself, which the same character has to wait for."""
        character = self.character(character_id)
        if self.state.encounter.inspired.get(character.id):
            raise RuleError(f"{character.name} was inspired not long ago")
        return self.award_inspiration(character_id)

    def age_awards(self) -> None:
        encounter = self.state.encounter
        encounter.inspired = {k: v - 1 for k, v in encounter.inspired.items() if v > 1}

    def second_chance(
        self, character: Character, roll: D20Result, what: str, needed: int | None = None,
        failed: bool = False,
    ) -> D20Result:
        """Another roll in place of a failed one, if the player spends inspiration on it.

        Without a known difficulty (`needed`) only the player can tell whether it failed.
        `failed`: it has, whatever the total, as an attack does on a 1.
        """
        if (
            not character.heroic_inspiration or not roll.rolls
            or mode(character, "inspiration") == "off"
            or needed is not None and roll.total >= needed and not failed
        ):
            return roll
        text = f"{what}: {roll.total}" + (f" against {needed}" if needed is not None else "")
        answer = self.put_to(
            character, "inspiration", "Heroic Inspiration", text, cost="your inspiration",
            options=((YES, "Roll again"),), refusal="Keep the roll",
        )
        if answer == NO:
            return roll
        character.heroic_inspiration = False
        self.record(f"{character.name} spends Heroic Inspiration to roll again")
        return again(roll, self.die(20))


def again(roll: D20Result, die: int) -> D20Result:
    """The roll with its worst die replaced: with advantage or not, the one to be rid of."""
    rolls = sorted(roll.rolls)
    rolls[0] = die
    natural = min(rolls) if roll.advantage == "disadvantage" else max(rolls)
    total = roll.total - roll.natural + natural
    return replace(
        roll, rolls=rolls, natural=natural, total=total,
        breakdown=f"{roll.breakdown}; rolled again: [{die}] = {total}",
    )
