"""Creatures that stop fighting: charmed, calmed, persuaded, or silenced for a while.

Such a creature does nothing (`loses_turn`) until somebody harms it (`wakes`), and the party's
area spells and companions spare it. Once nobody is left who wants to fight, the fight is over
as if they had been talked out of it.
"""

from app.game.aloft import LIFTABLE
from app.game.state import Enemy
from app.rules.data import MONSTERS
from app.rules.spell_effects import SpellEffect
from app.rules.spells import Spell


class CalmingMixin:
    """The part of TurnContext about creatures that hold their peace."""

    def at_peace(self, enemy: Enemy) -> bool:
        return self.under(enemy.id, "calms")

    def unmoved(self, enemy: Enemy, spell: Spell, effect: SpellEffect) -> str:
        """Why such a spell has no hold over this creature, or ""."""
        monster = MONSTERS[enemy.monster]
        if effect.living and monster.kind == "undead":
            return f"{enemy.name} is undead and obeys nobody"
        if effect.tames and monster.intelligence > 3:
            return f"{enemy.name} is too clever for {spell.name}"
        if effect.lifts and (monster.flies or monster.size not in LIFTABLE):
            return f"{enemy.name} {'flies' if monster.flies else 'is too heavy to lift'}"
        song = monster.lures.charm is not None and monster.lures.charm.song
        if effect.silenced and not (monster.casting or song):
            return f"{enemy.name} casts no spells"
        return ""

    def make_peace(self) -> bool:
        """Everybody still standing has stopped fighting. Returns whether that is so."""
        standing = self.living_enemies()
        if not standing or not all(self.at_peace(e) for e in standing):
            return False
        self.record(self.award_xp(standing))
        self.end_encounter("Nobody wants to fight any more; the encounter is over")
        return True

    def find_voice(self, enemy: Enemy) -> None:
        """At the end of its turn a creature has walked out of the silence, if it could."""
        held = any(self.under(enemy.id, trait) for trait in ("snared", "loses_turn"))
        for active, effect in self.spells_on(enemy.id):
            if effect.silenced and not held:
                self._release(active, enemy.id)
                self.record(f"{enemy.name} leaves the silence")
