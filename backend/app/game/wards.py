"""What stands between a creature's attack and a character's hit points.

Spells such as Shield, Mirror Image and Sanctuary act after an attack is announced or
rolled, and some spells pass damage on. The order is: Sanctuary, images, a protector's
shield, the roll, Shield or Cutting Words, the damage, Uncanny Dodge or Deflect Missiles,
halving, concentration, the share of a Warding Bond, what strikes back, and what the hit does
besides (`afflictions.py`). The reactions of classes are in `talents.py`.
"""

from app.game.aloft import LANDED, in_the_air
from app.game.magic import name_of
from app.game.state import (
    FAILED, PASSED, ActiveSpell, Companion, Enemy, _combine,
)
from app.rules.character import Character
from app.rules.data import MONSTERS
from app.rules.dice import Advantage, RollResult
from app.rules.monsters import Attack
from app.rules.spell_effects import EFFECTS
from app.rules.spells import SPELLS

PHYSICAL = {"bludgeoning", "piercing", "slashing"}
# What a d20 must show for an attack to be drawn to one of so many images.
IMAGE_NEEDS = {3: 6, 2: 8, 1: 11}
NUMB = {"paralyzed", "unconscious"}


class WardsMixin:
    """The part of TurnContext that settles attacks on the party."""

    def face(self, enemy: Enemy, target: Character | Companion) -> Character | Companion | None:
        """Whom the creature really attacks: Sanctuary may turn it to someone else.

        One saving throw covers its whole turn. None: it finds nobody it could attack.
        """
        tried = []
        while wards := [s for s, e in self.spells_on(target.id) if e.turns_away]:
            if self._resists(enemy, EFFECTS[wards[0].spell], wards[0].dc):
                break
            tried.append(target.id)
            self.record(f"{enemy.name} turns away from {target.name}")
            around = [*self.state.characters.values(), *self.state.companions]
            others = [c for c in around if c.id in self.prey() and c.id not in tried]
            if not others:
                self.record(f"{enemy.name} finds nobody else to attack")
                return None
            target = others[self.die(len(others)) - 1]
        return target

    def strike(
        self, enemy: Enemy, attack: Attack, target: Character | Companion,
        advantage: Advantage, using: str = "", spell: bool = False,
    ) -> list[str]:
        """One attack by a creature, from the roll to everything that follows from it.
        `using` names the attack or the spell, for the log."""
        if attack.melee and not isinstance(target, Companion):
            enemy.facing = target.id
        self.spring("attacks", enemy, target)
        if not enemy.hp:
            return []
        lines = self._settle_strike(enemy, attack, target, advantage, using, spell)
        self.mark_fallen(attack, target)
        self.show(enemy)
        self.retort()
        return lines + self.strike_back(enemy, attack, target)

    def _settle_strike(
        self, enemy: Enemy, attack: Attack, target: Character | Companion,
        advantage: Advantage, using: str, spell: bool,
    ) -> list[str]:
        if not spell:
            target = self.draw_shot(attack, target)
        companion = isinstance(target, Companion)
        effects = {} if companion else target.effects
        traits = MONSTERS[enemy.monster].traits
        backed = (traits.pack_tactics or traits.martial_advantage) and self.has_backing(enemy)
        mode = _combine(
            advantage, self.enemy_attack_mode(enemy, target.id, spell=spell),
            "none" if spell else self.opening(enemy, target),
            # Of the attacks of a sapped creature only the next roll suffers.
            "disadvantage" if "guarded" in effects or enemy.sapped else "none",
            "advantage" if "reckless" in effects else "none",
            "advantage" if traits.pack_tactics and backed or attack.melee and (
                enemy.reckless or traits.blood_frenzy and target.hp < target.max_hp
            ) else "none",
            *([] if companion else self.exposure(target, attack.melee)),
            "disadvantage" if attack.melee and self.overhead(enemy, target) else "none",
        )
        enemy.sapped = False
        if not companion and self._drawn_to_image(enemy, attack, target, mode):
            return []
        mode = self.protect(enemy, target, mode)
        roll = self._to_hit(attack.to_hit, mode, enemy.id)
        armor = target.armor_class if companion else self.armor_class(target)
        critical = roll.natural == 20
        hit = critical or roll.natural != 1 and roll.total >= armor
        if hit and not critical and not companion and self._raise_shield(
                target, f"{enemy.name} hits {target.name}: {roll.total} against AC {armor}",
                roll.total):
            hit, armor = False, self.armor_class(target)
        elif hit and not critical:
            roll = self.cut_short(enemy, target, roll, armor)
            hit = roll.total >= armor
        # Struck up close, the paralyzed and the sleeping cannot turn the blow aside.
        if hit and attack.melee and not companion and NUMB & set(target.conditions):
            critical = True
        if hit and traits.assassinate and not spell and self.caught_out(target):
            critical = True
        if critical and not companion and target.worn.no_crits:
            critical = False
        prefix = f"{enemy.name} attacks {target.name}{using}: {roll.breakdown} vs AC {armor}"
        if not hit:
            return [self.record(f"{prefix}, miss", PASSED)]
        if not attack.damage:  # a touch that only curses
            return [self.record(f"{prefix}, hit", FAILED),
                    *self.apply_rider(enemy, attack.rider, target)]
        if self.would_grab(enemy, attack.rider, target):
            return [self.record(f"{prefix}, hit", FAILED),
                    *self._afflict(enemy, attack.rider, target)]
        weak = attack.melee and self.under(enemy.id, "enfeebled")
        parts = [
            (self._damage_roll([self.grown(enemy, dice)], critical), kind)
            for dice, kind in attack.damage
        ]
        if traits.martial_advantage and backed:  # its owner has one attack a turn
            extra = self._damage_roll([traits.martial_advantage], critical)
            self.record(f"{enemy.name} presses the advantage of numbers: {extra} more damage")
            parts.append((extra, attack.damage[0][1]))
        if not spell:
            parts += self.cheap_shot(enemy, attack, target, mode, critical)
        if not spell and self.under(enemy.id, "shrunk"):
            less, (amount, kind) = self._roll("1d4").total, parts[0]
            parts[0] = max(1, amount - less), kind
            self.record(f"{enemy.name} is reduced: {less} less damage")
        if companion:
            harm = self.hurt_companion(
                target, [(amount // 2 if weak else amount, kind) for amount, kind in parts]
            )
            return [
                self.record(f"{prefix}, hit. {harm}", FAILED),
                *self.apply_rider(enemy, attack.rider, target),
            ]
        if weak:
            parts = [(amount // 2, kind) for amount, kind in parts]
        missile = attack.ranged and not spell
        announced = sum(amount for amount, _ in parts)
        parts = self.lessen(enemy, target, parts, missile)
        caught = missile and announced and not sum(amount for amount, _ in parts)
        thorns = [s for s, e in self.spells_on(target.id) if e.thorns] if attack.melee else []
        feeds = attack.rider.feeds if attack.rider else ""
        drunk = self.lessened(target, [(n, kind) for n, kind in parts if kind == feeds])[0]
        harm, damage = self.harm(
            target, parts, critical, magical=spell,
            halved=attack.ranged and not spell and target.worn.missile_guard,
        )
        lines = [self.record(f"{prefix}, hit. {harm}", FAILED)]
        if caught:
            lines += self.throw_back(target, enemy, attack)
        if feeds:  # only this part of a bite drains, whatever follows
            lines += self.feed(enemy, target, drunk)
            lines += self.apply_rider(enemy, attack.rider, target, drunk)
        lines += self.aftermath(target, damage, enemy.id)
        for active in thorns:
            hurt = self._hurt_enemy(enemy, active.power, "cold", magical=True)
            lines.append(self.record(f"{name_of(active)} strikes back: {hurt}", PASSED))
            lines += self.burst(enemy, target)
        if not feeds:
            lines += self.apply_rider(enemy, attack.rider, target, damage)
        return lines + self.apply_rider(enemy, attack.also, target, damage)

    def harm(
        self, target: Character, parts: list[tuple[int, str]], critical: bool = False,
        magical: bool = False, halved: bool = False,
    ) -> tuple[str, int]:
        """Deal damage of some kinds ("" is unknown) to a character: what to say, and how
        much it was."""
        self.absorb(target, parts)
        amount, exposed = self.lessened(target, parts, magical, halved)
        if exposed:
            self.reveal_curse(target.cursed_by("exposes"))
        if amount and target.worn.displaced and self.living_enemies():
            target.effects = {**target.effects, "located": True}  # until its next turn
        return target.take_damage(amount, critical), amount

    def lessened(
        self, target: Character, parts: list[tuple[int, str]], magical: bool = False,
        halved: bool = False,
    ) -> tuple[int, bool]:
        """How much of this damage reaches a character. Resistance halves it, once, however
        many sources of it there are; then a curse may double it, which the second value
        tells."""
        worn = target.worn
        all_of_it = halved or self.is_stone(target) or self.under(target.id, "halves") or (
            not magical and self.under(target.id, "misty"))
        resisted = set(worn.resists) | self.absorbed(target)
        if target.resists_poison:
            resisted.add("poison")
        if "raging" in target.effects or "beast" in target.effects and not magical:
            resisted |= PHYSICAL
        resisted |= {e.resists for _, e in self.spells_on(target.id) if e.resists}
        parts = [(amount, kind) for amount, kind in parts if kind not in worn.immune]
        curse = target.cursed_by("exposes")
        exposed = PHYSICAL - curse.power.resists if curse else set()
        sums: dict[tuple[bool, bool], int] = {}
        for amount, kind in parts:
            how = all_of_it or kind in resisted, kind in exposed
            sums[how] = sums.get(how, 0) + amount
        amount = sum(
            (total // 2 if half else total) * (2 if double else 1)
            for (half, double), total in sums.items()
        )
        return amount, any(double and total for (_, double), total in sums.items())

    def aftermath(self, target: Character, damage: int, by: str = "") -> list[str]:
        """What follows once a character is hurt: concentration, and spells that react.
        `by`: the creature that did it, if it was one."""
        plunges = not target.hp and self.living_enemies() and in_the_air(self.state, target)
        lines = self.test_concentration(target, damage)
        if plunges:  # out cold; whoever only floats is set down gently
            target.effects = {**target.effects, LANDED: "yes"}
            lines += self.fall(target)
        if damage and by:
            self.stung = (*self.stung, (target.id, by))
        if damage:
            lines += [*self.rouse(target), *self.enrage(target), *self.startle(target, by)]
        for active, effect in self.spells_on(target.id):
            if effect.thorns and target.temp_from != active.spell:
                lines += self.end_spells([active])  # its temporary hit points are gone
            if effect.misty and not target.hp and active in self.state.spells:
                lines += self.end_spells([active])
            if effect.shares_damage and damage:
                caster = self.state.characters[active.caster_id]
                # Not halved or shared any further, so two bonds cannot feed each other.
                lines.append(self.record(
                    f"{caster.name} shares the pain: {caster.take_damage(damage)}", FAILED
                ))
                lines += [*self.test_concentration(caster, damage), *self.rouse(caster)]
                if not caster.hp and active in self.state.spells:
                    lines += self.end_spells([active])
        return lines

    def _drawn_to_image(
        self, enemy: Enemy, attack: Attack, target: Character, mode: Advantage
    ) -> bool:
        active = next((s for s, e in self.spells_on(target.id) if e.images and s.power), None)
        blind = any(e.condition == "blinded" for _, e in self.spells_on(enemy.id))
        # An illusion fools only those who see it.
        if active is None or blind or not self.image_draws(active):
            return False
        armor = 10 + target.modifier("dex")
        hit, _, text = self._attack_roll(attack.to_hit, armor, mode, roller=enemy.id)
        prefix = f"{enemy.name} attacks an image of {target.name}: {text}"
        if not hit:
            self.record(f"{prefix}, miss", PASSED)
            return True
        active.power -= 1
        self.record(f"{prefix}, hit. The image bursts, {active.power} left", PASSED)
        if not active.power:
            self.end_spells([active])
        return True

    def image_draws(self, active: ActiveSpell) -> bool:
        """Whether an attack goes for one of the images of Mirror Image."""
        rolled, needed = self.die(20), IMAGE_NEEDS.get(active.power, 11)
        self.record(f"Mirror Image: d20 [{rolled}], an image draws the attack on {needed} or more")
        return rolled >= needed

    def _raise_shield(self, target: Character, what: str, rolled: int = 0) -> bool:
        """The Shield spell, cast as a reaction if the player allows it and it would help.

        Without a roll it is against Magic Missile, which it stops altogether.
        """
        spell, effect = SPELLS["shield"], EFFECTS["shield"]
        if (
            target.status != "ok" or not self.can_react(target)
            or "shield" not in [*target.spells, *target.feat_spells]
            or any(s.spell == "shield" for s, _ in self.spells_on(target.id))
            or rolled >= self.armor_class(target, effect.ac)
        ):
            return False
        slot = target.lowest_slot(spell.level)
        free = "shield" in target.feat_spells and not target.feat_cast_used
        if not (free or slot):
            return False
        paid = "Magic Initiate, no slot" if free else f"level {slot} slot"
        if not self.reacts(target, "shield", what, paid):
            return False
        if free:
            target.feat_cast_used = True
        else:
            target.spend_slot(slot)
        self.react(target)
        self.reveal(target)
        self.state.spells = [*self.state.spells, ActiveSpell(
            spell="shield", caster_id=target.id, targets=[target.id], rounds=effect.rounds,
        )]
        self.record(f"{target.name} casts Shield ({paid}): AC {self.armor_class(target)}", PASSED)
        return True

    def healing(self, target: Character, roll: RollResult) -> int:
        """Rolled healing, or all the dice can give under Beacon of Hope."""
        if not self.under(target.id, "best_healing"):
            return roll.total
        return roll.modifier + sum(
            t.sign * len(t.rolls) * int(t.term.split("d")[1]) for t in roll.terms
        )

    def start_turn(self, character: Character) -> None:
        """Spells that do something as a character's turn begins, then wounds."""
        for active, effect in self.spells_on(character.id):
            if effect.turn_temp_hp and character.status == "ok":
                if character.gain_temp_hp(active.power, active.spell):
                    self.record(f"{character.name} has {character.temp_hp} temporary HP")
        self.bleed(character)
