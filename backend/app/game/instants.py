"""Spells that change something at once and are over: cures, a step through the mist, berries,
and the end of other spells."""

from typing import TYPE_CHECKING

from app.game.afflictions import HOLDS
from app.game.magic import name_of
from app.game.state import FAILED, PASSED, ActiveSpell, Affliction
from app.rules.character import Character, RuleError
from app.rules.dice import roll_d20
from app.rules.spell_effects import CURABLE
from app.rules.spells import SPELLS, Spell

if TYPE_CHECKING:
    from app.game.wearing import Source

BERRY, BERRIES = "Goodberry", 10
SURELY_DISPELLED = 3  # spells up to this level, or up to that of the slot


class InstantsMixin:
    """The part of TurnContext about spells that leave nothing running."""

    def pointless(self, spell: Spell, target: Character) -> bool:
        """Whether there is nothing here for the spell to act on: then it is a matter for the
        story (an illness, a step across a chasm)."""
        if spell.key == "lesser_restoration":
            return not self._ailment(target)
        if spell.key == "remove_curse":
            return not (target.cursed_by() or self.suffering(target, "curse"))
        return spell.key == "misty_step" and not self._hold_on(target)

    def work_at_once(self, spell: Spell, target: Character, extra: int) -> list[str]:
        if spell.key == "false_life":
            target.gain_temp_hp(self._roll("1d4+4").total + 5 * extra)
            return [self.record(f"{target.name} has {target.temp_hp} temporary HP")]
        if spell.key == "lesser_restoration":
            if (ailment := self._ailment(target)) == "disease":
                return self.cure(target, "disease", one=True)
            self.clear_condition(target, ailment)
            return [self.record(f"{target.name} is no longer {ailment}")]
        if spell.key == "remove_curse":
            return [*self.lift_curses(target), *self.cure(target, "curse")]
        if spell.key == "goodberry":
            target.add_item(BERRY, BERRIES, "potion", {"healing": "1"})
            return [self.record(f"{target.name} holds {BERRIES} berries full of life")]
        return self.slip_free(target)

    def _ailment(self, character: Character) -> str:
        """What Lesser Restoration would end: a disease, or else a condition."""
        if self.suffering(character, "disease"):
            return "disease"
        return next((c for c in CURABLE if c in character.conditions), "")

    # --- out of a grip ------------------------------------------------------

    def _hold_on(self, character: Character) -> list[Affliction]:
        """The grips, webs and plants that keep someone where they are."""
        return [
            a for a in self.state.encounter.afflictions
            if a.target_id == character.id and HOLDS & set(a.conditions) and not a.harm
        ]

    def slip_free(self, character: Character) -> list[str]:
        """Teleported away: nothing holds them any more."""
        for grip in self._hold_on(character):
            self._free(grip)
        return [self.record(f"{character.name} is gone from there, and free", PASSED)]

    # --- ending spells ------------------------------------------------------

    def _magic_on(self, target_id: str) -> list[ActiveSpell]:
        """What creatures have cast on someone. Nobody dispels their own side's blessing."""
        foes = {e.id for e in self.state.encounter.enemies}
        return [s for s in self.state.spells if target_id in s.targets and s.caster_id in foes]

    def dispel(self, spell: Spell, source: "Source", target_id: str | None) -> str | None:
        """Dispel Magic on a friend or a foe. None: no one was named, so the story tells."""
        if not target_id:
            return None
        if any(e.id == target_id for e in self.living_enemies()):
            target = self.foe(target_id)
        else:
            target = self.character(target_id)
        if not self._magic_on(target.id):
            raise RuleError(f"No creature's spell is at work on {target.name}")
        actor, start = self.actor, len(self.log)
        source.pay()
        self.record(f"{actor.name} casts {spell.name}{source.text}")
        for active in self._magic_on(target.id):
            level, name = SPELLS[active.spell].level, name_of(active)
            if level > max(SURELY_DISPELLED, source.level):
                roll = roll_d20(source.modifier, "none", self.rng)
                ended = roll.total >= 10 + level
                self.record(
                    f"{actor.name} check to dispel {name} vs DC {10 + level}: {roll.breakdown}, "
                    f"{'success' if ended else 'failure'}", PASSED if ended else FAILED)
                if not ended:
                    continue
            self._release(active, target.id)
            self.record(f"{name} on {target.name} ends", PASSED)
        self.action_used = True
        return ". ".join(self.log[start:])
