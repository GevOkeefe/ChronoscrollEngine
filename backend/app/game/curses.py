"""Cursed items: what they do to whoever wears them, and how a curse comes to light.

The players are told nothing until a curse strikes, or until they try to take the item off.
What each curse does is data in `rules/gear.py`.
"""

from app.game.magic import tidy
from app.game.state import FAILED, PASSED, Companion, Enemy
from app.rules.character import Character, Item, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage
from app.rules.monsters import Attack


class CursesMixin:
    """The part of TurnContext about cursed items, and what keeps someone from acting freely."""

    curse_shown = False  # one came to light just now, which the story should mention

    def reveal_curse(self, item: Item) -> None:
        if not item.curse_known:
            item.properties = {**item.properties, "curse_known": True}
            self.curse_shown = True
            self.record(f"{item.name} is cursed: {item.gear.curse.about}", FAILED)

    def clings(self, item: Item) -> bool:
        """Whether a curse keeps an item on. The first attempt shows it; later ones fail."""
        if not item.worn or item.gear.curse is None:
            return False
        if item.curse_known:
            raise RuleError(f"{item.name} is cursed and does not come off without Remove Curse")
        self.reveal_curse(item)
        self.record(f"{item.name} does not come off", FAILED)
        return True

    def lift_curses(self, target: Character) -> list[str]:
        """Remove Curse: cursed things come off. Their magic stays in them."""
        lines = []
        while item := target.cursed_by():
            self.reveal_curse(item)
            target.take_off(item.id)
            lines.append(self.record(f"{item.name} lets go of {target.name}", PASSED))
        target.effects = {k: v for k, v in target.effects.items() if k != "berserk"}
        tidy(self.state)
        return lines

    # --- what curses do ---------------------------------------------------

    def _hates(self, character: Character, enemy: Enemy | None) -> bool:
        """Whether a curse weakens this character against this creature."""
        item = character.cursed_by("hated") if enemy else None
        if item is None or MONSTERS[enemy.monster].subtype != item.gear.curse.hated:
            return False
        self.reveal_curse(item)
        return True

    def cursed_aim(self, target: Enemy, weapon: Item | None = None) -> Advantage:
        """How curses sway an attack by the acting character."""
        hindered = self._hates(self.actor, target)
        item = self.actor.cursed_by("jealous")
        if item and weapon and weapon.id != item.id:
            self.reveal_curse(item)
            hindered = True
        return "disadvantage" if hindered else "none"

    def draw_shot(self, attack: Attack, target: Character | Companion) -> Character | Companion:
        """A ranged weapon attack turns to whoever bears a Shield of Missile Attraction."""
        if not attack.ranged:
            return target
        for character in self.state.characters.values():
            item = character.cursed_by("draws")
            if item and character.hp and character.id != target.id:
                self.reveal_curse(item)
                self.record(f"The shot turns in the air toward {character.name}")
                return character
        return target

    def enrage(self, target: Character) -> list[str]:
        """An enemy hurt someone with a Berserker Axe."""
        item = target.cursed_by("berserk_dc")
        if not item or not target.hp or "berserk" in target.effects or not self.living_enemies():
            return []
        self.reveal_curse(item)
        dc = item.gear.curse.berserk_dc
        roll = self.check(target, "wis", save=True, dc=dc)
        saved = roll.total >= dc
        lines = [self.record(
            f"{target.name} wis save vs DC {dc}: {roll.breakdown}, "
            f"{'success' if saved else 'failure'}", PASSED if saved else FAILED,
        )]
        if not saved:
            target.effects = {**target.effects, "berserk": "yes"}
            lines.append(self.record(f"{target.name} goes berserk", FAILED))
        return lines

    def berserk_with(self, character: Character) -> Item | None:
        """The weapon a berserk character has to attack with, while there is a fight."""
        if "berserk" not in character.effects or not self.living_enemies():
            return None
        return character.cursed_by("berserk_dc")

    def act_freely(self, weapon: Item | None = None) -> None:
        """Refuse what a berserk character, or one turned to mist, cannot do."""
        actor = self.actor
        if self.under(actor.id, "misty"):
            raise RuleError(
                f"{actor.name} is a cloud of mist and cannot do that until the spell ends"
            )
        item = self.berserk_with(actor)
        if item and (weapon is None or weapon.id != item.id):
            raise RuleError(f"{actor.name} is berserk and can only attack with {item.name}")
