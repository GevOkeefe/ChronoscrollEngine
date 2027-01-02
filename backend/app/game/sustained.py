"""Spells that harm: how they strike, and those that strike again in later turns.

Most of the second kind wait for their caster to spend an action or a bonus action. Guardian
spirits hurt by themselves whoever comes close, and a field of spikes whoever crosses it.
Which spells these are is data in `rules/spell_effects.py`; casting one leaves an
`ActiveSpell` that remembers its dice.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.game.magic import concentration_of, effect_of, name_of
from app.game.state import FAILED, PASSED, ActiveSpell, Enemy, _combine, _required
from app.rules.character import RuleError
from app.rules.dice import Advantage, Again
from app.rules.spell_effects import SUSTAINED
from app.rules.spells import SPELLS, Spell

if TYPE_CHECKING:
    from app.game.wearing import Source


@dataclass(frozen=True)
class Strike:
    """One strike of a harmful spell, whoever it is aimed at."""

    spell: Spell
    kind: str  # attack | save | auto
    dice: str
    dc: int
    to_hit: int
    bonus: int = 0
    again: Again | None = None  # the dice an Empowered Spell may roll again
    touch: bool = False
    drains: bool = False


class SustainedMixin:
    """The part of TurnContext about spells that harm."""

    def beside(self, target: Enemy, count: int) -> list[Enemy]:
        """The target and others next to it, as far as the spell reaches."""
        others = [e for e in self.crowd() if e.id != target.id]
        return [target, *others][:max(1, count)]

    def let_loose(
        self, strike: Strike, targets: list[Enemy], hidden: Advantage = "none"
    ) -> list[str]:
        """Roll for every target. `hidden`: what the caster had from being out of sight."""
        actor, lines, shared = self.actor, [], None
        spell = strike.spell
        for target in targets:
            before = target.hp
            if strike.touch:
                target.engaged = True
            if spell.key == "magic_missile" and (
                self.under(target.id, "reaction") or self.enemy_shields(target)
            ):
                lines.append(self.record(
                    f"The shield stops every dart at {target.name}", FAILED))
            elif strike.kind == "auto":
                total = self._roll(strike.dice, strike.again).total + strike.bonus
                lines.append(self.record(
                    self._hurt_enemy(target, total, spell.damage_type, magical=True)))
                lines += self.extra_damage(target, False, weapon=False, struck=False)
            elif strike.kind == "attack":
                mode = _combine(
                    "advantage" if target.prone else "none", hidden,
                    self.attack_mode(target.id, eyes=actor),
                    self.cursed_aim(target), self.weary(actor),
                )
                hit, critical, roll_text = self.aim_at(
                    target, strike.to_hit, mode, roller=actor.id)
                self.spend(actor, "aims")
                if not hit:
                    lines.append(self.record(f"{roll_text}, misses {target.name}", FAILED))
                    continue
                damage = self._damage_roll([strike.dice], critical, strike.again) + strike.bonus
                harmed = self._hurt_enemy(
                    target, damage, spell.damage_type, magical=True, critical=critical)
                lines.append(self.record(f"{roll_text}, hits. {harmed}", PASSED))
                lines += self.extra_damage(target, critical, weapon=False)
            else:
                saved, total, note = self.enemy_save(target, spell.save_ability, strike.dc)
                if shared is None:
                    shared = self._roll(strike.dice, strike.again).total + strike.bonus
                damage = shared
                if saved:
                    damage = shared // 2 if spell.half_on_save else 0
                harmed = self._hurt_enemy(target, damage, spell.damage_type, magical=True)
                lines.append(self.record(
                    f"{target.name} {spell.save_ability} save {total} vs DC {strike.dc}: "
                    f"{'success' if saved else 'failure'}{note}. {harmed}",
                    FAILED if saved else PASSED,
                ))
                if damage:
                    lines += self.extra_damage(target, False, weapon=False, struck=False)
            if strike.drains and target.hp < before:
                healed = actor.heal_character((before - target.hp) // 2)
                lines.append(self.record(f"{actor.name} regains {healed} HP"))
        return lines

    # --- spells that go on --------------------------------------------------

    def keep_up(
        self, spell: Spell, source: "Source", dice: str, bonus: int, target: Enemy | None
    ) -> None:
        """A spell that will strike again has begun."""
        effect = SUSTAINED[spell.key]
        if effect.bound and (target is None or not target.hp):
            return
        if not effect.concentration:  # cast again, it replaces itself
            self.replace_effect(spell.key, [self.actor_id])
        dice = effect.again_dice or (f"{dice}{bonus:+d}" if bonus else dice)
        self.state.spells = [*self.state.spells, ActiveSpell(
            spell=spell.key, caster_id=self.actor_id,
            targets=[target.id if effect.bound else self.actor_id],
            dc=source.dc, to_hit=source.to_hit, dice=dice, fresh=not effect.waits,
        )]

    def cast_waiting(self, spell: Spell, source: "Source", dice: str, bonus: int) -> str:
        """A spell whose casting harms nobody yet, such as a blade of fire."""
        actor = self.actor
        source.pay()
        told = self.record(f"{actor.name} casts {spell.name}{source.text}")
        self.drop_concentration(SUSTAINED[spell.key].concentration)
        self.keep_up(spell, source, dice, bonus, None)
        self.action_used = True
        return f"{told}. {self.record(f'{actor.name} is {SUSTAINED[spell.key].tag}')}"

    def drop_concentration(self, needed: bool) -> None:
        """A new spell that needs concentration ends the old one."""
        if needed and (old := concentration_of(self.state, self.actor_id)):
            self.end_spells([old])

    def strike_again(self, spell_key: str, target_id: str | None, quick: bool = False) -> str:
        """The action, or the bonus action, that a spell already cast still asks for."""
        actor, encounter = self.actor, self.state.encounter
        self._use_action()
        self.act_freely()
        active = next((
            s for s in self.state.spells
            if s.caster_id == actor.id and s.spell == spell_key and effect_of(s).again), None)
        if active is None:
            raise RuleError(f"{actor.name} has no such spell at work")
        effect, name = effect_of(active), name_of(active)
        if quick != (effect.again == "bonus"):
            raise RuleError(f"{name} strikes again with your "
                            f"{'bonus action' if effect.again == 'bonus' else 'action'}")
        if quick and encounter.bonus_used:
            raise RuleError("You have already used your bonus action this turn")
        if active.fresh:
            raise RuleError(f"{name} strikes again from your next turn on")
        self._require_initiative()
        target = self.foe(active.targets[0] if effect.bound else _required(target_id, "target"))
        standing, start = [e.id for e in self.living_enemies()], len(self.log)
        hidden = self.attack_mode("", actor)  # before the strike gives them away
        self.reveal(actor)
        if effect.touch:
            self.come_down(actor)
        self.spend(actor, "turns_away")
        self.record(f"{actor.name} strikes again with {name}")
        spell = SPELLS[spell_key]
        self.let_loose(Strike(
            spell, "auto" if effect.again_dice else spell.kind, active.dice, active.dc,
            active.to_hit, touch=effect.touch, drains=effect.drains,
        ), self.beside(target, effect.count), hidden)
        self.drive_out()
        self.reap(standing)
        if quick:
            encounter.bonus_used = True
        else:
            self.action_used = True
        return ". ".join(self.log[start:])

    # --- and those that need no telling -------------------------------------

    def face_guardians(self, enemy: Enemy) -> None:
        """As its turn begins, unless it keeps its distance: two clerics are no worse for it
        than one."""
        if not enemy.hp or enemy.possesses or enemy.ethereal or self.keeps_away(enemy) or (
            self.at_peace(enemy)
        ):
            return
        active = next((s for s in self.state.spells if effect_of(s).guards), None)
        if active is None:
            return
        spell = SPELLS[active.spell]
        saved, total, note = self.enemy_save(enemy, spell.save_ability, active.dc)
        damage = self._roll(active.dice).total // (2 if saved else 1)
        harmed = self._hurt_enemy(enemy, damage, spell.damage_type, magical=True)
        self.record(
            f"{name_of(active)}: {enemy.name} {spell.save_ability} save {total} vs DC "
            f"{active.dc}: {'success' if saved else 'failure'}{note}. {harmed}",
            FAILED if saved else PASSED,
        )

    def cross_spikes(self, enemy: Enemy) -> bool:
        """A creature closes in over ground full of spikes. Returns whether that killed it."""
        dice = next((e.spikes for e in map(effect_of, self.state.spells) if e.spikes), "")
        if dice:
            harmed = self._hurt_enemy(enemy, self._roll(dice).total, "piercing", magical=True)
            self.record(f"Spike Growth: {harmed}", PASSED)
        return not enemy.hp
