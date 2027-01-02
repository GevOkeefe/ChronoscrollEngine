"""How light it is where the party is, and what that changes.

The place says whether the sun shines, lamps burn or it is dark (`game/place.py`); while
nobody knows, nothing changes. In the dark the party has a light if somebody carries one.
Then everybody sees, and is seen: nobody can be surprised. Without it, those who cannot see
in the dark fight at a disadvantage, and nobody notices much.
"""

from app.game.state import Companion, Enemy, GameState
from app.rules.character import Character
from app.rules.data import MONSTERS
from app.rules.dice import Advantage
from app.rules.light import has_light, sees_in_dark

DIM = 5  # what poor light takes from a passive score


def bearer(state: GameState) -> Character | None:
    """Who has a light with them, whether it burns or not."""
    return next((
        c for c in state.characters.values() if c.status != "dead" and has_light(c)), None)


def by_magic(state: GameState) -> bool:
    """Whether the spell Daylight shines. (By its key: `magic.py` needs this module.)"""
    return any(s.spell == "daylight" for s in state.spells)


def sees_at_night(state: GameState, character: Character) -> bool:
    return sees_in_dark(character) or any(
        s.spell == "darkvision" and character.id in s.targets for s in state.spells)


def shining(state: GameState) -> bool:
    """A light in the dark: it shows the party to everybody."""
    encounter = state.encounter
    return encounter.light == "dark" and (
        by_magic(state) or not encounter.doused and bearer(state) is not None)


def gloom(state: GameState) -> bool:
    """Dark, and nobody has a light, not even the creatures."""
    return state.encounter.light == "dark" and not shining(state) and all(
        MONSTERS[e.monster].sees_in_dark for e in state.encounter.enemies if e.hp > 0)


def groping(state: GameState) -> list[str]:
    """The names of those who see nothing now."""
    if not gloom(state):
        return []
    return [c.name for c in state.characters.values()
            if c.status != "dead" and not sees_at_night(state, c)]


def view(state: GameState) -> dict:
    """What the page shows beside the place."""
    holder = bearer(state)
    return {"bearer": holder.name if holder else "", "doused": state.encounter.doused,
            "blind": groping(state), "daylight": by_magic(state)}


def told(state: GameState) -> str:
    """For the Dungeon Master model; empty while nobody knows."""
    light = state.encounter.light
    if light != "dark":
        return {"sun": "daylight", "lit": "lamps, fires or moonlight"}.get(light, "")
    if by_magic(state):
        return "dark, but the spell Daylight lights it up"
    if shining(state):
        return f"dark, but {bearer(state).name} has a light"
    if blind := groping(state):
        return f"dark and without any light: {', '.join(blind)} cannot see"
    return "dark, and the party has no light burning"


class LightMixin:
    """The part of TurnContext about seeing and being seen."""

    def gropes(self, character: Character) -> bool:
        return gloom(self.state) and not sees_at_night(self.state, character)

    def dimmed(self, passive: int) -> int:
        """A passive Perception where there is little to see."""
        return passive - DIM if gloom(self.state) else passive

    def light_on(self, enemy: Enemy, target: Character | Companion | None) -> list[Advantage]:
        """What the light does to a creature's attack: some cannot bear the sun, and whoever
        gropes in the dark does not see it coming."""
        modes: list[Advantage] = []
        if self.state.encounter.light == "sun" and MONSTERS[enemy.monster].shuns_sun:
            modes.append("disadvantage")
        if isinstance(target, Character) and self.gropes(target):
            modes.append("advantage")
        return modes

    def turn_light(self, lit: bool) -> None:
        """Somebody puts the party's light out, or lights it again."""
        self.state.encounter.doused = not lit
        doing = "lights the way again" if lit else "puts out the light"
        self.record(f"{self.actor.name} {doing}")
        if blind := groping(self.state):
            self.record(f"{' and '.join(blind)} cannot see in the dark")
