"""Flying: who is up in the air, who cannot reach them there, and how they come down.

There are no heights. Someone aloft is hard to hit for a creature that can neither fly nor
shoot. Whoever strikes hand to hand comes down for it until their next turn, and so does
whoever is held or thrown to the ground. Losing the spell, or consciousness, means a fall.
Creatures that fly gain nothing from it against the party.
"""

from app.game.magic import effect_of, spells_on
from app.game.state import FAILED, ActiveSpell, Companion, Enemy, GameState
from app.rules.calling import CARRIES
from app.rules.character import Character, Item, RuleError
from app.rules.data import MONSTERS

LANDED = "landed"  # in `Character.effects`, until their next turn
WINGS = "wings"  # the key of what an item does, in `spell_effects.DEEDS`
FALL = "2d6"
_DOWN = frozenset({"grappled", "restrained", "prone", "paralyzed", "petrified", "stunned"})
LIFTABLE = ("tiny", "small", "medium")  # five hundred pounds at most


def held_up(state: GameState, character: Character) -> bool:
    """Whether something lets this character fly."""
    return (
        character.worn.flies
        or any(e.flies for _, e in spells_on(state, character.id))
        or _ridden(state, character)
    )


def _ridden(state: GameState, character: Character) -> bool:
    return any(c.owner_id == character.id and c.monster in CARRIES for c in state.companions)


def aloft(state: GameState, character: Character) -> bool:
    """Whether they are out of reach up there now."""
    return (
        character.status == "ok" and LANDED not in character.effects
        and not {*_DOWN, "unconscious"} & set(character.conditions) and held_up(state, character)
    )


def in_the_air(state: GameState, character: Character) -> bool:
    """Whether someone just knocked out was flying until then."""
    return LANDED not in character.effects and not _DOWN & set(character.conditions) and (
        character.worn.flies
        or any(e.flies and s.spell != "levitate" for s, e in spells_on(state, character.id))
        or _ridden(state, character)
    )


class AloftMixin:
    """The part of TurnContext about flying."""

    def overhead(self, enemy: Enemy, target: Character | Companion | None) -> bool:
        """Whether the target flies and this creature does not."""
        return isinstance(target, Character) and aloft(self.state, target) and not (
            MONSTERS[enemy.monster].flies or self.under(enemy.id, "lifts"))

    def come_down(self, character: Character) -> None:
        """A blow hand to hand is struck from the ground."""
        if aloft(self.state, character):
            character.effects = {**character.effects, LANDED: "yes"}
            self.record(f"{character.name} swoops down to strike")

    def fall(self, character: Character) -> list[str]:
        """Nothing holds them up any more, in the middle of a fight."""
        start = len(self.log)
        if character.status == "dead" or character.worn.lands_softly:
            return []
        if self.catch_falling([character]):
            return self.log[start:]
        return self._land(character)

    def _land(self, character: Character) -> list[str]:
        start = len(self.log)
        hurt, damage = self.harm(character, [(self._roll(FALL).total, "bludgeoning")])
        self.record(f"{character.name} falls: {hurt}", FAILED)
        self.aftermath(character, damage)
        return self.log[start:]

    def flyers_by(self, active: ActiveSpell) -> list[Character]:
        """Those who would fall if this spell were gone. Levitate sets them down gently."""
        if not effect_of(active).flies or active.spell == "levitate":
            return []
        mine = [self.state.characters[t] for t in active.targets if t in self.state.characters]
        return [c for c in mine if aloft(self.state, c)]

    def drop(self, flyers: list[Character]) -> list[str]:
        """After a spell has ended: whoever has no other wings falls."""
        lines = []
        falling = [
            c for c in flyers if self.living_enemies() and not held_up(self.state, c)
            and c.status != "dead" and not c.worn.lands_softly]
        if not self.catch_falling(falling):
            for character in falling:
                lines += self._land(character)
        return lines

    def take_wing(self, item: Item) -> str:
        """Wings, a broom or a carpet, until the next rest."""
        actor = self.actor
        if held_up(self.state, actor):
            raise RuleError(f"{actor.name} can fly already")
        if not item.gear.charges.endless:
            item = self._spend_charges(item, 1)
        self.state.spells = [*self.state.spells, ActiveSpell(
            spell=WINGS, potion=item.name, caster_id=actor.id, targets=[actor.id])]
        self.action_used = True
        return self.record(f"{actor.name} uses {item.name} and takes to the air")
