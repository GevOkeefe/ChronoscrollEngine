"""Attacks made by the party: weapons, fists, and what each blow brings with it."""

from app.game.state import (
    FAILED, HINDERS_ATTACKS, INCAPACITATING, PASSED, UNARMED, Enemy, _combine,
)
from app.rules import items
from app.rules.blows import Blow, blow, is_light, strikes_per_action
from app.rules.character import Item, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import MAX_DICE, Advantage, Again
from app.rules.resources import remaining


class StrikesMixin:
    """Methods of TurnContext. They rely on its helpers (_hurt_enemy, _damage_roll, ...)."""

    def flurry(self, target_id: str) -> None:
        """Two unarmed strikes made as a bonus action; the action is still to come."""
        self.extra_strikes(target_id, UNARMED, 2, flurry=True)

    def _chosen_weapon(self, item_ref: str | None) -> Item | None:
        """What the character strikes with; None is a fist."""
        actor = self.actor
        if not item_ref:
            return self.berserk_with(actor) or next(
                (i for i in actor.items if i.item_type == "weapon"), None)
        if item_ref.strip().lower() == UNARMED:
            return None
        weapon = actor.find_item(item_ref)
        if weapon.item_type != "weapon":
            raise RuleError(f"{weapon.name} is not a weapon")
        return weapon

    def _check_extras(
        self, strike: Blow, smite: int, reckless: bool, stunning: bool
    ) -> None:
        """Refuse what this character cannot add to this attack, before anything is spent."""
        actor = self.actor
        if smite and (actor.class_name != "paladin" or actor.level < 2):
            raise RuleError(f"{actor.name} cannot smite")
        if smite and not actor.spell_slots.get(str(smite), None):
            raise RuleError(f"No level {smite} spell slot to smite with")
        if reckless:
            if strike.ranged or strike.ability != "str":
                raise RuleError("A Reckless Attack is a melee attack with Strength")
            self.go_reckless()
        if stunning:
            self._need("stunning_strike", "Stunning Strike")
            if strike.ranged:
                raise RuleError("A Stunning Strike is a melee attack")
            if not remaining(actor, "ki"):
                raise RuleError("Not enough ki left for a Stunning Strike")

    def attack(
        self, target_id: str, item_ref: str | None, advantage: Advantage = "none",
        smite: int = 0, strikes_only: int = 0, charges: int = 0, reckless: bool = False,
        stunning: bool = False, flurry: bool = False, arrow: str = "", off_hand: bool = False,
    ) -> str:
        """Every strike of an Attack action, or only `strikes_only` extra ones."""
        self._use_action()
        self._require_initiative()
        actor = self.actor
        target = self.foe(target_id)
        weapon = self._chosen_weapon(item_ref)
        self.act_freely(weapon)
        self.check_strike(weapon, charges)
        strike = blow(actor, weapon)
        self._check_extras(strike, smite, reckless, stunning)
        slayer_arrow = self.nock(arrow, weapon, target) if arrow else None
        target.engaged = target.engaged or not strike.ranged
        if not strike.ranged:
            target.facing = actor.id
            self.come_down(actor)
        standing = [e.id for e in self.living_enemies()]

        props = weapon.properties if weapon else {}
        # A weapon the data does not know deals untyped damage.
        harm = strike.power.blade or items.damage_type(
            str(props.get("weapon", weapon.name)).replace("_", " ")
        ) if weapon else strike.kind
        mastery, modifier = strike.mastery, strike.modifier
        if off_hand and mastery == "nick":
            mastery = ""
        subclass = actor.subclass_rules
        crit_range = subclass.crit_range if subclass else 20
        bonus = strike.bonus + (self.weapon_bonus(actor) if weapon else 0)
        magical = bool(strike.claws or weapon and (
            weapon.gear.magic or self.weapon_bonus(actor) or strike.pact
            or "sacred" in actor.effects or "staff" in actor.effects
        ))
        low_dice = Again(MAX_DICE, most=2) if strike.rerolls else None

        # Each entry says whether that strike adds the ability modifier.
        strikes = [True] * strikes_per_action(actor, weapon)
        if mastery == "nick":
            strikes.append(actor.chose("style", "two_weapon"))
        strikes += [True] * sum(e.extra_strikes for _, e in self.spells_on(actor.id))
        if strikes_only:
            strikes = [not off_hand or actor.chose("style", "two_weapon")] * strikes_only
        else:
            self.carry_marks(target)

        messages = []
        cleaved = False
        encounter = self.state.encounter
        # Strikes out of turn fall in somebody else's turn, and count anew.
        had = encounter.once if encounter.active_id == actor.id else []
        sneaked = "sneak" in had
        slayer = actor.chose("prey", "colossus_slayer") and not strikes_only
        savage = (
            actor.feat == "savage_attacker" and weapon is not None and "savage" not in had)
        for full in strikes:
            self.drive_out()  # the strike before may have dropped the body a ghost was in
            if target.hp <= 0 or actor.hp <= 0:  # its flames may fell the attacker
                break
            vexed = actor.id in target.vexed_by
            bold = "reckless" in actor.effects and strike.ability == "str" and not strike.ranged
            mode = _combine(
                advantage, "advantage" if vexed or bold or target.prone else "none",
                "disadvantage" if HINDERS_ATTACKS & set(actor.conditions) else "none",
                self.weary(actor),
                self.attack_mode(target.id, actor), self.cursed_aim(target, weapon),
            )
            if vexed:
                target.vexed_by = [i for i in target.vexed_by if i != actor.id]
            inspired = actor.take_inspiration(self.rng)
            hit, critical, roll_text = self.aim_at(
                target, strike.to_hit + inspired, mode, crit_range,
                roller=actor.id, weapon=weapon is not None, melee=not strike.ranged,
            )
            if hit and weapon and self.catches(target, str(props.get("weapon", ""))):
                hit = False
            # Struck up close, a held or sleeping creature cannot turn the blow aside.
            critical = critical or hit and not strike.ranged and self.under(target.id, "helpless")
            if inspired:
                self.record(f"{actor.name}'s inspiration adds {inspired} to the attack")
            prefix = f"{actor.name} attacks {target.name} with {strike.name}: {roll_text}"
            self.reveal(actor)
            self.spend(actor, "aims", "turns_away")
            if not hit:
                if mastery == "graze" and modifier > 0:
                    grazed = self._hurt_enemy(target, modifier, harm)
                    messages.append(self.record(f"{prefix}, miss, but it grazes. {grazed}", FAILED))
                    messages += self.contact(target, actor, weapon, hit=False)
                else:
                    messages.append(self.record(f"{prefix}, miss", FAILED))
                continue
            rolled = self._damage_roll([strike.dice], critical, low_dice)
            if savage:  # once per turn, on the first hit
                savage = False
                had.append("savage")
                again = self._damage_roll([strike.dice], critical, low_dice)
                messages.append(self.record(
                    f"Savage Attacker: weapon dice {rolled} and {again}, "
                    f"keeping {max(rolled, again)}"
                ))
                rolled = max(rolled, again)
            # Sneak Attack: advantage, or an ally in the fight to distract the target
            # (positions are not modelled) and no disadvantage.
            distracted = mode == "advantage" or (mode == "none" and any(
                c.id != actor.id and c.hp > 0 and not INCAPACITATING & set(c.conditions)
                for c in self.state.characters.values()
            ))
            if actor.class_name == "rogue" and strike.agile and distracted and not sneaked:
                rolled += self._damage_roll([f"{(actor.level + 1) // 2}d6"], critical)
                sneaked = True
                had.append("sneak")
            if slayer and target.hp < target.max_hp:
                slayer = False
                more = self._damage_roll(["1d8"], critical)
                messages.append(self.record(f"Colossus Slayer: {more} more damage"))
                rolled += more
            added = modifier if full else min(modifier, 0)
            damage, before = max(0, added + bonus + rolled), target.hp
            if strike.ability == "str" and self.under(actor.id, "enfeebled"):
                damage //= 2
            messages.append(self.record(
                f"{prefix}, {'critical hit' if critical else 'hit'}. "
                f"{self._hurt_enemy(target, damage, harm, magical, critical)}", PASSED,
            ))
            if weapon:
                messages += self.gear_damage(target, weapon, strike.power, critical, harm)
                if charges and target.hp > 0:
                    messages += self.spend_on_hit(target, weapon, charges, critical)
                    charges = 0
                self.do_deed(target, weapon, strike.power, critical, before)
                if slayer_arrow and target.hp > 0:
                    messages += self.slay_with(slayer_arrow, target)
                    slayer_arrow = None
            messages += self.extra_damage(target, critical, harm)
            if not strike.ranged:
                messages += self.give_back(target, critical)
            if smite and target.hp > 0:  # spent on the first hit that leaves a target
                messages.append(self._smite(target, smite, critical))
                smite = 0
            if stunning and target.hp > 0:
                messages += self.stun(target)
                stunning = False
            if flurry and target.hp > 0 and actor.has("open_hand"):
                messages += self.sweep(target)
            if not strike.ranged:
                messages += self.contact(target, actor, weapon)
            if mastery == "cleave" and not cleaved and actor.hp:
                cleaved = True
                if other := self._another(target):
                    messages.append(self._cleave(
                        other, strike, bonus, crit_range, harm, magical, low_dice
                    ))
                    messages += self.contact(other, actor, weapon, hit=False)
            if target.hp > 0 and mastery:
                effect = self._apply_mastery(mastery, target, modifier)
                if effect:
                    messages.append(self.record(effect))
        if not strikes_only:
            # A Nick weapon has had its second strike already.
            light = is_light(weapon) and mastery != "nick" and not self.berserk_with(actor)
            self.state.encounter.off_hand = weapon.id if light else ""
        if not strikes_only and actor.hp:
            messages += self._follow_up(target, weapon, strike, stunning)
        self.drive_out()
        if not strikes_only:
            messages += self.reap(standing)
        self.action_used = True
        return " ".join(messages)

    def _another(self, target: Enemy) -> Enemy | None:
        return next((e for e in self.crowd() if e.id != target.id), None)

    def _follow_up(
        self, target: Enemy, weapon: Item | None, strike: Blow, stunning: bool
    ) -> list[str]:
        """What the Attack action allows besides: a hunter's second prey, a monk's fist."""
        actor, encounter, told = self.actor, self.state.encounter, []
        other = self._another(target)
        if weapon and other and actor.chose("prey", "horde_breaker"):
            self.record(f"{actor.name} turns on {other.name} as well")
            told.append(self.extra_strikes(other.id, weapon.id, 1))
        aim = target if target.hp > 0 else other
        if (
            strike.monk and aim and aim.hp > 0 and not encounter.bonus_used
            and not self.berserk_with(actor)
        ):
            encounter.bonus_used = True
            told.append(self.extra_strikes(aim.id, UNARMED, 1, stunning=stunning))
        return told

    def _smite(self, target: Enemy, slot: int, critical: bool) -> str:
        self.actor.spend_slot(slot)
        dice = 1 + slot + (MONSTERS[target.monster].kind in ("undead", "fiend"))
        holy = self._damage_roll([f"{dice}d8"], critical)
        return self.record(
            "Divine Smite flares: "
            f"{self._hurt_enemy(target, holy, 'radiant', magical=True, critical=critical)}"
        )

    def _cleave(
        self, target: Enemy, strike: Blow, bonus: int, crit_range: int,
        harm: str | None, magical: bool, low_dice: Again | None,
    ) -> str:
        target.engaged = True
        hit, critical, roll_text = self.aim_at(
            target, strike.to_hit, self.attack_mode(target.id, eyes=self.actor), crit_range,
            roller=self.actor_id, weapon=True, melee=True,
        )
        critical = critical or hit and self.under(target.id, "helpless")
        if not hit:
            return self.record(
                f"The swing cleaves toward {target.name}: {roll_text}, miss", FAILED
            )
        damage = max(0, bonus + self._damage_roll([strike.dice], critical, low_dice))
        return self.record(
            f"The swing cleaves into {target.name}: {roll_text}. "
            f"{self._hurt_enemy(target, damage, harm, magical, critical)}", PASSED,
        )

    def _apply_mastery(self, mastery: str, target: Enemy, modifier: int) -> str:
        actor = self.actor
        if mastery == "vex":
            target.vexed_by = [*target.vexed_by, actor.id]
            return f"{target.name} is vexed"
        if mastery == "sap":
            target.sapped = True
            return f"{target.name} is sapped"
        immune = "prone" in MONSTERS[target.monster].condition_immunities
        if mastery == "topple" and not target.prone and not immune:
            dc = 8 + actor.proficiency_bonus + modifier
            saved, total, note = self.enemy_save(target, "con", dc, magical=False)
            if saved:
                return f"{target.name} keeps its footing ({total} vs DC {dc}){note}"
            target.prone = True
            return f"{target.name} is toppled prone ({total} vs DC {dc}){note}"
        if mastery == "push":
            return f"{target.name} is pushed back"
        if mastery == "slow":
            return f"{target.name} is slowed"
        return ""
