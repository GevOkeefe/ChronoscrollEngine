"""What creatures' hits leave behind: poison, paralysis, a grip, and how each one ends.

A character's `conditions` list is what everyone sees. An `Affliction` on the encounter
says who caused some of them and what ends them. A condition without one came from the
story and stays until the story ends it.
"""

from app.game.ailments import more_dice, weigh
from app.game.ambush import SNEAK
from app.game.deeds import mend
from app.game.state import (
    GROUP_DC, HINDERS_CHECKS, FAILED, INCAPACITATING, PASSED, Affliction, Companion, Enemy,
    GameState, _combine,
)
from app.rules.character import Character, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage, roll_d20
from app.rules.monsters import ALL_MONSTERS
from app.rules.potions import POISON_DC, POISON_DICE
from app.rules.riders import Rider
from app.rules.spells import SPELLS

# Attacks against a character in one of these have advantage.
EXPOSES = {"blinded", "paralyzed", "petrified", "restrained", "stunned", "unconscious"}
HOLDS = {"grappled", "restrained"}


def release(state: GameState, affliction: Affliction) -> None:
    """Take an affliction away, with the conditions that nothing else causes."""
    encounter = state.encounter
    encounter.afflictions = [a for a in encounter.afflictions if a is not affliction]
    target = state.characters.get(affliction.target_id)
    if target is None:
        return
    others = {c for a in encounter.afflictions if a.target_id == target.id for c in a.conditions}
    if not target.hp:
        others.add("unconscious")
    for condition in affliction.conditions:
        if condition not in others:
            target.set_condition(condition, False)
    weigh(state)


def release_lifted(state: GameState) -> None:
    """A creature's spell is over for someone: so is what it did to them."""
    for affliction in list(state.encounter.afflictions):
        if affliction.spell and not any(
            s.spell == affliction.spell and s.caster_id == affliction.source_id
            and affliction.target_id in s.targets for s in state.spells
        ):
            release(state, affliction)


class AfflictionsMixin:
    """The part of TurnContext that keeps track of what holds or sickens a character."""

    # --- what conditions change -------------------------------------------

    def exposure(self, target: Character, melee: bool) -> list[Advantage]:
        """How the target's conditions sway an attack on it."""
        modes: list[Advantage] = []
        if EXPOSES & set(target.conditions) or self.under(target.id, "exposed"):
            modes.append("advantage")
        if "prone" in target.conditions:
            modes.append("advantage" if melee else "disadvantage")
        return modes

    def has_backing(self, enemy: Enemy) -> bool:
        """Whether another creature on its side can act (positions are not tracked)."""
        return any(
            e.id != enemy.id and not e.turned and not self.under(e.id, "loses_turn")
            for e in self.living_enemies()
        )

    # --- how they begin ---------------------------------------------------

    def apply_rider(
        self, enemy: Enemy, rider: Rider | None, target: Character | Companion, damage: int = 0
    ) -> list[str]:
        """The extra effect of a hit that left its target standing."""
        if rider is None or target.hp <= 0 or enemy.hp <= 0 or rider.grabs:
            return []
        if isinstance(target, Companion):
            return self._rider_on_companion(rider, target)
        if {target.race, "humanoid"} & set(rider.spares):
            return []
        if rider.harm:
            return self.sicken(enemy, rider, target, damage)
        if rider.escape_dc:
            return self._afflict(enemy, rider, target)
        # Nothing to win or lose: it is on the ground, or ill, already.
        if not rider.damage and set(rider.conditions) <= set(target.conditions):
            return []
        poison = "poisoned" in rider.conditions or bool(
            rider.damage and rider.damage[1] == "poison"
        )
        hardy = poison and self.hardy(target)
        if poison and (target.worn.unpoisoned or self.is_stone(target)):
            return [self.record(f"The poison does nothing to {target.name}", PASSED)]
        roll = self.check(
            target, rider.ability, "advantage" if hardy else "none", save=True, foe=enemy,
            dc=rider.dc,
        )
        saved = roll.total >= rider.dc
        lines = [self.record(
            f"{target.name} {rider.ability} save vs DC {rider.dc}: {roll.breakdown}, "
            f"{'success' if saved else 'failure'}", PASSED if saved else FAILED,
        )]
        if rider.damage and (not saved or rider.half_on_save):
            dice, kind = rider.damage
            amount = self._roll(dice).total
            if saved:
                amount //= 2
            outcome, amount = self.harm(target, [(amount, kind)])
            lines.append(self.record(f"{kind.capitalize()}: {outcome}", FAILED))
            if rider.stable and target.status == "dying":
                target.stabilize()
                lines.append(self.record(f"{target.name} is stable"))
            lines += self.aftermath(target, amount, enemy.id)
        if not saved and target.hp:
            lines += self._afflict(enemy, rider, target)
        return lines

    def _rider_on_companion(self, rider: Rider, target: Companion) -> list[str]:
        """Companions have no conditions, but poison hurts them all the same."""
        if not rider.damage:
            return []
        modifier = ALL_MONSTERS[target.monster].save_modifiers[rider.ability]
        roll = roll_d20(modifier, "none", self.rng)
        saved = roll.total >= rider.dc
        if saved and not rider.half_on_save:
            return []
        dice, kind = rider.damage
        amount = self._roll(dice).total // (2 if saved else 1)
        return [self.record(
            f"{target.name} {rider.ability} save {roll.total} vs DC {rider.dc}: "
            f"{'success' if saved else 'failure'}. {self.hurt_companion(target, [(amount, kind)])}",
            PASSED if saved else FAILED,
        )]

    def _afflict(self, enemy: Enemy, rider: Rider, target: Character) -> list[str]:
        known = [a for a in self.state.encounter.afflictions if a.target_id == target.id]
        if rider.escape_dc and any(a.source_id == enemy.id and a.escape_dc for a in known):
            return []
        fresh = [c for c in rider.conditions if c not in target.conditions]
        if not fresh and not rider.escape_dc:
            return []
        for condition in rider.conditions:
            target.set_condition(condition, True)
        if rider.conditions != ("prone",):  # which ends by standing up
            self._keep(Affliction(
                target_id=target.id, source_id=enemy.id, source=enemy.name,
                conditions=list(rider.conditions), dc=rider.dc if rider.saves_again else 0,
                ability=rider.ability if rider.saves_again else "",
                escape_dc=rider.escape_dc, lasts=rider.lasts, clings=rider.clings,
            ))
        if rider.clings:
            line = f"{target.name} is caught in the web"
        elif rider.escape_dc:
            line = f"{enemy.name} holds {target.name}: {' and '.join(rider.conditions)}"
        else:
            line = f"{target.name} is {' and '.join(fresh)}"
        return [self.record(line, FAILED), *self.test_concentration(target)]

    def swallow_poison(self, target: Character) -> list[str]:
        """A Potion of Poison: its damage, and a saving throw against being poisoned."""
        outcome, amount = self.harm(target, [(self._roll(POISON_DICE).total, "poison")])
        lines = [self.record(f"Poison: {outcome}", FAILED), *self.aftermath(target, amount)]
        if not target.hp or target.worn.unpoisoned or "poisoned" in target.conditions:
            return lines
        mode = "advantage" if self.hardy(target) else "none"
        roll = self.check(target, "con", mode, save=True, dc=POISON_DC)
        saved = roll.total >= POISON_DC
        lines.append(self.record(
            f"{target.name} con save vs DC {POISON_DC}: {roll.breakdown}, "
            f"{'success' if saved else 'failure'}", PASSED if saved else FAILED,
        ))
        if not saved:
            target.set_condition("poisoned", True)
            self._keep(Affliction(
                target_id=target.id, source="Potion of Poison", conditions=["poisoned"],
                ability="con", dc=POISON_DC, lasts="hour", harm="poison", name="poison",
                # It goes on turn by turn, but there are no turns outside a fight.
                dice=POISON_DICE if self.living_enemies() else "",
            ))
            lines.append(self.record(f"{target.name} is poisoned", FAILED))
        return lines

    def _keep(self, affliction: Affliction) -> None:
        encounter = self.state.encounter
        encounter.afflictions = [*encounter.afflictions, affliction]
        weigh(self.state)

    def disable(self, target: Character, condition: str) -> None:
        """The AI took away a character's turns: they get a saving throw to win them back,
        so that a model that forgets about it cannot end someone's game."""
        self._keep(Affliction(
            target_id=target.id, conditions=[condition], ability="con", dc=GROUP_DC
        ))

    # --- how they end -----------------------------------------------------

    def _free(self, affliction: Affliction) -> None:
        """End it, and the spell behind it for this character."""
        release(self.state, affliction)
        if affliction.harm == "curse":
            self.lose_shape(affliction.target_id)
        for active in list(self.state.spells):
            if (affliction.spell == active.spell and active.caster_id == affliction.source_id
                    and affliction.target_id in active.targets):
                self._release(active, affliction.target_id)

    def clear_condition(self, target: Character, condition: str) -> None:
        """Healing magic or the Dungeon Master ends a condition, whatever caused it."""
        for affliction in list(self.state.encounter.afflictions):
            if affliction.target_id == target.id and condition in affliction.conditions:
                self._free(affliction)
        target.set_condition(condition, False)

    def end_afflictions(self, *lasts: str, but: Character | None = None) -> None:
        """A fight or a rest is over, `but` one of them had no benefit from it."""
        for affliction in list(self.state.encounter.afflictions):
            if affliction.lasts in lasts and not (but and affliction.target_id == but.id):
                self._free(affliction)

    def loosen(self) -> None:
        """A creature that fell or cannot act lets go, and so does one whose prey is down.
        What a fallen creature did for a few turns ends with it; its web stays."""
        self.drive_out()
        standing = {e.id for e in self.living_enemies()}
        able = {
            e.id for e in self.living_enemies()
            if not e.turned and not any(
                self.under(e.id, trait) for trait in ("loses_turn", "lifts"))
        }
        for affliction in list(self.state.encounter.afflictions):
            target = self.state.characters.get(affliction.target_id)
            if affliction.beats and affliction.source_id not in standing:
                self._wear_off(affliction)
            elif affliction.rouses and (
                affliction.source_id not in able or target is None or not target.hp
            ):
                self._free(affliction)
                if target:
                    self.record(
                        f"{target.name} is no longer charmed by {affliction.source}", PASSED)
            elif affliction.escape_dc and not affliction.spell and not affliction.clings and (
                affliction.source_id not in able or target is None or not target.hp
            ):
                self._free(affliction)
                if target:
                    self.record(f"{affliction.source} lets go of {target.name}")

    def prey_of(self, enemy: Enemy) -> str | None:
        """Whom it is holding: it keeps attacking them."""
        return next((
            a.target_id for a in self.state.encounter.afflictions
            if a.source_id == enemy.id and a.escape_dc and not (a.spell or a.clings)
            and a.target_id in self.prey()
        ), None)

    def break_free(self) -> str:
        """The action to escape a grip, with the better of Athletics and Acrobatics."""
        actor = self.actor
        if not HOLDS & set(actor.conditions):
            raise RuleError(f"Nothing is holding {actor.name}")
        grips = [
            a for a in self.state.encounter.afflictions
            if a.target_id == actor.id and HOLDS & set(a.conditions) and not a.harm
        ]
        if not grips and self.suffering(actor, "stone"):
            raise RuleError(f"{actor.name} is turning to stone; there is no grip to break")
        self._use_action()
        grip = max(grips, key=lambda a: a.escape_dc, default=None)
        dc = grip.escape_dc if grip and grip.escape_dc else GROUP_DC
        skill = "str"  # which is what tears webs and the plants of Entangle
        if not (grip and (grip.spell or grip.clings)):
            skill = max(("athletics", "acrobatics"), key=actor.skill_modifier)
        hindered = HINDERS_CHECKS & set(actor.conditions)
        roll = self.check(actor, skill, "disadvantage" if hindered else "none", dc=dc)
        free = roll.total >= dc
        self.action_used = True
        line = self.record(
            f"{actor.name} {skill} check to break free vs DC {dc}: {roll.breakdown}, "
            f"{'success' if free else 'failure'}", PASSED if free else FAILED,
        )
        if free and grip:
            self._free(grip)
        elif free:  # held by something in the story
            for condition in HOLDS:
                actor.set_condition(condition, False)
        if free:
            still = " but something else still holds on" if HOLDS & set(actor.conditions) else ""
            line += ". " + self.record(f"{actor.name} is free{still}", PASSED)
        return line

    # --- turns ------------------------------------------------------------

    def stand_up(self, character: Character) -> None:
        """Rising takes half a turn's movement, which nobody needs for anything else here."""
        stuck = (HOLDS | INCAPACITATING) & set(character.conditions)
        if "prone" in character.conditions and character.status == "ok" and not stuck:
            character.set_condition("prone", False)
            self.record(f"{character.name} gets up")

    def end_character_turn(self, character: Character) -> None:
        """The saving throws that a character repeats at the end of each turn."""
        for affliction in list(self.state.encounter.afflictions):
            if (
                affliction.target_id != character.id or not affliction.ability
                or affliction not in self.state.encounter.afflictions
                or character.status == "dead"
            ):
                continue
            if affliction.harm == "stone":
                self.resist_stone(character, affliction)
                continue
            if affliction.rouses:
                self.shake_off(character, affliction)
                continue
            hardy = "poisoned" in affliction.conditions and self.hardy(character)
            source = next((
                e for e in self.state.encounter.enemies if e.id == affliction.source_id
            ), None)
            roll = self.check(
                character, affliction.ability, "advantage" if hardy else
                "disadvantage" if affliction.hard and source and source.hp else "none", save=True,
                spell=bool(affliction.spell), foe=source, dc=affliction.dc,
            )
            saved = roll.total >= affliction.dc
            self.record(
                f"{character.name} {affliction.ability} save vs DC {affliction.dc}: "
                f"{roll.breakdown}, {'success' if saved else 'failure'}",
                PASSED if saved else FAILED,
            )
            if saved and affliction.harm == "poison" and affliction.dice:
                affliction.dice = more_dice(affliction.dice, -1)
                if affliction.dice:
                    self.record(f"The poison in {character.name} weakens", PASSED)
                    continue
            if saved:
                self._free(affliction)
                over = " or ".join(affliction.conditions)
                self.record(f"{character.name} is no longer {over}" if over else
                            f"{character.name} shakes off {SPELLS[affliction.spell].name}", PASSED)

    def start_enemy_turn(self, enemy: Enemy) -> None:
        """Its reaction is back, what it did for a while wears off, and it regenerates,
        unless something stopped that since its last turn."""
        enemy.reacted = enemy.reckless = False
        enemy.spent = [s for s in enemy.spent if s != SNEAK]
        self.pass_beat(enemy.id)
        self.tire_of_body(enemy)
        if enemy.fades:
            enemy.fades -= 1
            if not enemy.fades:  # not defeated: nobody learns from it, and it leaves nothing
                enemy.hp = 0
                self.state.encounter.enemies = [
                    e for e in self.state.encounter.enemies if e is not enemy]
                self.record(f"{enemy.name} vanishes", PASSED)
                self.stop_casters()
                if not self.living_enemies():
                    self.end_encounter("Nobody is left to fight; the encounter is over")
                return
        traits = MONSTERS[enemy.monster].traits
        self.lose_blood(enemy)
        stopped, enemy.seared = enemy.seared, False
        if not traits.regeneration or enemy.hp >= enemy.max_hp or not enemy.hp:
            return
        if stopped:
            self.record(f"{enemy.name}'s wounds do not close")
            return
        healed = mend(enemy, traits.regeneration)
        self.record(f"{enemy.name} regenerates {healed} HP" if healed
                    else f"{enemy.name}'s wounds do not close")

    def clings_on(
        self, enemy: Enemy, amount: int, damage_type: str | None, critical: bool
    ) -> str:
        """Whether a creature survives a blow that should fell it, and why ("" if not)."""
        traits = MONSTERS[enemy.monster].traits
        if 0 < amount <= traits.relentless and not enemy.relentless_spent:
            enemy.relentless_spent = True
            return " (relentless)"
        if traits.undead_fortitude and not critical and damage_type != "radiant":
            dc = 5 + amount
            saved, total, note = self.enemy_save(enemy, "con", dc, magical=False)
            if saved:
                return f" (undead fortitude: con save {total} vs DC {dc}{note})"
        return ""
