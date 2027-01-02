"""Darkness, fog and blinking: who sees whom, and who is there at all.

In magical darkness or fog nobody sees anybody. Attacks are made blindly, but nobody sees them
coming either, and the two cancel out. Only those whom it does not blind gain from it.
"""

from app.game.magic import effect_of, name_of
from app.game.state import Companion, Enemy, GameState
from app.rules.character import Character, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage
from app.rules.monsters import ALL_MONSTERS
from app.rules.spell_effects import SpellEffect

AWAY = "away"  # in `Character.effects`: on the Ethereal Plane until their next turn
BLINKS_ON = 11


def veil(state: GameState) -> str:
    """ "dark", "mist" or "": fog also hides what no darkness could."""
    found = {effect_of(s).veils for s in state.spells}
    return "mist" if "mist" in found else "dark" if "dark" in found else ""


class FieldsMixin:
    """The part of TurnContext about what hides everybody."""

    def pierces(self, who: Character | Companion | Enemy | None) -> bool:
        """Whether the veil does not blind this one."""
        over = veil(self.state)
        if who is None or not over:
            return not over
        if isinstance(who, Character):
            return over == "dark" and who.chose("invocations", "devils_sight")
        known = ALL_MONSTERS if isinstance(who, Companion) else MONSTERS
        return over in known[who.monster].pierces

    def blindly(
        self, attacker: Character | Companion | Enemy | None,
        target: Character | Companion | Enemy | None,
    ) -> Advantage | None:
        """What not seeing each other does to an attack; None while both see as usual."""
        sees, seen = self.pierces(attacker), self.pierces(target)
        if sees and seen:
            return None
        return "none" if sees == seen else "advantage" if sees else "disadvantage"

    def _allow_field(self, effect: SpellEffect) -> None:
        """Refuse what would be wasted, before it is paid for."""
        if effect.veils == "dark" and any(s.spell == "daylight" for s in self.state.spells):
            raise RuleError("Daylight is stronger than magical darkness")
        fighting = [e for e in self.living_enemies() if not e.hidden]
        if effect.spikes and fighting and all(e.engaged for e in fighting):
            raise RuleError("Every creature here has closed in already; spikes come too late")

    def part_darkness(self, key: str) -> None:
        """Daylight burns magical darkness away."""
        if key == "daylight":
            self.end_spells(s for s in self.state.spells if effect_of(s).veils == "dark")

    # --- who is there -------------------------------------------------------

    def present(self) -> list[Character]:
        """Those standing whom harm can reach."""
        return [c for c in self.state.characters.values()
                if c.hp > 0 and AWAY not in c.effects]

    def blink(self, character: Character) -> None:
        """At the end of their turn someone under Blink may vanish until the next."""
        active = next((s for s, e in self.spells_on(character.id) if e.blinks), None)
        if active is None or character.status != "ok":
            return
        rolled = self.die(20)
        gone = rolled >= BLINKS_ON
        if gone:
            character.effects = {**character.effects, AWAY: "yes"}
        self.record(f"{name_of(active)}: d20 [{rolled}], {character.name} "
                    f"{'vanishes until the next turn' if gone else 'stays'}")
