"""Actions in answer to somebody else's: one strike as a reaction, and the Ready action.

A readied action waits for its moment as an `ActiveSpell` of its own kind, so the rules for
what lasts and for concentration apply to it unchanged.
"""

from app.game.state import UNARMED, ActiveSpell, Companion, Enemy
from app.game.wearing import Source
from app.rules.blows import blow
from app.rules.character import Character, RuleError
from app.rules.spell_effects import EFFECTS, READIED, SUSTAINED
from app.rules.spells import SPELLS, SUMMONING_SPELLS

ATTACK, SPELL = READIED
TRIGGERS = {
    "attacks": "a creature attacks {}", "casts": "a creature casts a spell",
    "appears": "a creature comes out of hiding",
}


class ReadiedMixin:
    """The part of TurnContext about strikes out of turn."""

    def may_answer(self, character: Character, enemy: Enemy) -> bool:
        """Whether a character could strike at this creature out of turn."""
        return (
            enemy.hp > 0 and character.status == "ok" and self.can_react(character)
            and "blinded" not in character.conditions and not self.spares(character, enemy)
            and not self.under(enemy.id, "veiled") and not self.unseen_foe(enemy)
            and not enemy.hidden and not enemy.ethereal
        )

    def strike_out_of_turn(self, character: Character, enemy: Enemy, weapon_ref: str) -> str:
        """One strike by somebody who is not up, or whose action is not touched by it."""
        weapon = None if weapon_ref == UNARMED else character.find_item(weapon_ref)
        afar = weapon is not None and blow(character, weapon).ranged and enemy.engaged
        return self._as(character, lambda: self.attack(
            enemy.id, weapon_ref, "disadvantage" if afar else "none", strikes_only=1))

    def _as(self, character: Character, act) -> str:
        """For a moment this character is the one who acts."""
        before = self.actor_id, self.action_used, self.attacks_locked
        self.actor_id, self.action_used, self.attacks_locked = character.id, False, False
        try:
            return act()
        finally:
            self.actor_id, self.action_used, self.attacks_locked = before

    # --- Ready ----------------------------------------------------------------

    def hold_ready(
        self, trigger: str, ward_id: str, item_ref: str, spell_key: str, slot_level: int
    ) -> str:
        """Prepare one strike or a harmful spell for a moment that may come."""
        self._use_action()
        self.act_freely()
        actor = self.actor
        if not self.living_enemies():
            raise RuleError("There is nothing to be ready for outside a fight")
        if trigger not in TRIGGERS:
            raise RuleError("Choose what to wait for")
        ward = self.character(ward_id) if ward_id else actor
        waiting = ActiveSpell(
            spell=ATTACK, caster_id=actor.id, targets=[actor.id], rounds=1, trigger=trigger,
            ward=ward.id if trigger == "attacks" else "")
        if spell_key:
            waiting.spell, waiting.waits = SPELL, spell_key
            waiting.power = self._hold_spell(spell_key, slot_level)
            self.drop_concentration(True)
        else:
            weapon = self._chosen_weapon(item_ref)
            waiting.waits = weapon.id if weapon else UNARMED
        self.state.spells = [
            s for s in self.state.spells if not (s.caster_id == actor.id and s.trigger)]
        self.state.spells = [*self.state.spells, waiting]
        self.action_used = True
        named = "them" if ward.id == actor.id else ward.name
        what = SPELLS[spell_key].name if spell_key else "a strike"
        return self.record(
            f"{actor.name} holds {what} ready for when {TRIGGERS[trigger].format(named)}")

    def _hold_spell(self, key: str, slot_level: int) -> int:
        """Check and pay for a spell to be held. Returns the level it is cast at."""
        actor, spell, encounter = self.actor, SPELLS.get(key), self.state.encounter
        self.calm()
        if spell is None or key not in [*actor.spells, *actor.feat_spells]:
            raise RuleError(f"{actor.name} does not know the spell {key!r}")
        if (
            spell.kind not in ("attack", "save", "auto") or spell.reaction or spell.bonus_action
            or key in EFFECTS or key in SUSTAINED or key in SUMMONING_SPELLS
        ):
            raise RuleError("Only a spell that does its harm at once can be held ready")
        if not spell.level:
            return 0
        if encounter.bonus_spell:
            raise RuleError("After a bonus-action spell only a cantrip can be cast this turn")
        level = max(slot_level, actor.lowest_slot(spell.level) or spell.level)
        actor.spend_slot(level)
        encounter.big_spell = True
        return level

    def spring(self, trigger: str, enemy: Enemy, target: Character | Companion | None = None):
        """The moment somebody has waited for: what they hold ready goes off, once."""
        for waiting in [s for s in self.state.spells if s.trigger == trigger]:
            owner = self.state.characters.get(waiting.caster_id)
            if (
                owner is None or waiting not in self.state.spells
                or waiting.ward and (target is None or waiting.ward != target.id)
                or not self.may_answer(owner, enemy)
            ):
                continue
            self.state.spells = [s for s in self.state.spells if s is not waiting]
            self.react(owner)
            self.record(f"This is what {owner.name} has waited for")
            if waiting.spell == ATTACK:
                if waiting.waits == UNARMED or any(i.id == waiting.waits for i in owner.items):
                    self.strike_out_of_turn(owner, enemy, waiting.waits)
                continue
            self.cast_out_of_turn(owner, enemy, waiting.waits, waiting.power)

    def cast_out_of_turn(
        self, caster: Character, enemy: Enemy, key: str, level: int, text: str = ""
    ) -> str:
        """A harmful spell that has been paid for, at this creature."""
        ability = caster.feat_ability if key in caster.feat_spells else (
            caster.rules.caster_ability)
        return self._as(caster, lambda: self._work(SPELLS[key], Source(
            level=level, text=text, modifier=caster.modifier(ability),
            dc=caster.spell_dc(ability), to_hit=caster.spell_attack(ability), pay=lambda: None,
        ), enemy.id))
