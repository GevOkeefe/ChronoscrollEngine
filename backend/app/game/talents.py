"""Class features at work: reactions the server takes for a character, Hide, Frenzy, Stunning
Strike, Preserve Life and metamagic. Which features a character has is in `rules/features.py`.
"""

import re
from dataclasses import replace

from app.game.magic import choose, concentration_of, effect_of
from app.game.state import (
    FAILED, HINDERS_ATTACKS, PASSED, UNARMED, Companion, Enemy, _combine,
)
from app.rules.blows import MONK_DIE, blow
from app.rules.character import Character, Item, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage, D20Result
from app.rules.features import METAMAGIC_COST
from app.rules.monsters import Attack
from app.rules.resources import remaining, spend
from app.rules.spell_effects import SUSTAINED
from app.rules.spells import Spell

MAX_FRENZY = 3  # levels of exhaustion at which nobody can work up a frenzy any more
STUN_TURNS = 2  # the monk's turns whose end a stun outlasts, plus one: this one and the next
# Damage spells with several darts or rays, which a second target would not get.
BIG = {"large", "huge", "gargantuan"}
# Several targets, or a place rather than a target.
MANY_TARGETS = {"magic_missile", "scorching_ray", "eldritch_blast", "moonbeam", "flaming_sphere",
                "call_lightning", "flame_blade", "spiritual_weapon", "dispel_magic"}


_BOULDER = re.compile(r"\brock|boulder", re.IGNORECASE)  # too big to catch in one hand


def points_of(cost: int) -> str:
    return f"{cost} sorcery point{'s' * (cost != 1)}"


def _ki_dc(character: Character) -> int:
    return 8 + character.proficiency_bonus + character.modifier("wis")


class TalentsMixin:
    """The part of TurnContext that plays class features out."""

    # --- small questions --------------------------------------------------

    def weary(self, character: Character) -> Advantage:
        """The third level of exhaustion weighs on attacks and saves."""
        return "disadvantage" if character.exhaustion >= 3 else "none"

    def unseen(self, character: Character) -> bool:
        return "hidden" in character.effects or self.under(character.id, "hidden")

    def calm(self) -> None:
        if "raging" in self.actor.effects:
            raise RuleError(f"{self.actor.name} is raging and cannot cast a spell")

    def rage(self) -> None:
        """A rage leaves no room for a spell that needs concentration."""
        actor = self.actor
        if "raging" in actor.effects:
            raise RuleError(f"{actor.name} is already raging")
        if any(i.worn and i.properties.get("armor") == "heavy" for i in actor.items):
            raise RuleError(f"{actor.name} cannot rage in heavy armor")
        actor.effects = {**actor.effects, "raging": "yes"}
        self.record(f"{actor.name} flies into a rage")
        if active := concentration_of(self.state, actor.id):
            self.end_spells([active])

    def stunned(self, enemy_id: str) -> bool:
        return any(e.id == enemy_id and e.stunned_by for e in self.state.encounter.enemies)

    def _need(self, feature: str, name: str) -> None:
        if not self.actor.has(feature):
            raise RuleError(f"{self.actor.name} has no {name}")

    # --- before the blow --------------------------------------------------

    def go_reckless(self) -> None:
        actor = self.actor
        self._need("reckless", "Reckless Attack")
        if "reckless" not in actor.effects:
            actor.effects = {**actor.effects, "reckless": "yes"}
            self.record(f"{actor.name} throws all caution aside")

    def hide(self) -> None:
        """Out of sight until the next attack, the next spell or the next turn."""
        actor = self.actor
        sharpest = max(self.living_enemies(), key=lambda e: MONSTERS[e.monster].perception)
        needed = MONSTERS[sharpest.monster].perception
        roll = self.check(actor, "stealth", dc=needed)
        found = roll.total < needed
        self.record(
            f"{actor.name} tries to hide: stealth {roll.breakdown} vs passive perception "
            f"{needed} ({sharpest.name}), {'failure' if found else 'success'}",
            FAILED if found else PASSED,
        )
        if not found:
            actor.effects = {**actor.effects, "hidden": "yes"}

    def frenzy(self, target_id: str) -> None:
        actor = self.actor
        if "raging" not in actor.effects:
            raise RuleError("A frenzy needs a rage")
        if actor.exhaustion >= MAX_FRENZY:
            raise RuleError(f"{actor.name} is too exhausted for a frenzy")
        weapon = self.berserk_with(actor) or max(
            (i for i in actor.items if i.item_type == "weapon"
             and i.properties.get("ability") != "dex"), key=_heft, default=None,
        )
        actor.effects = {**actor.effects, "frenzied": "yes"}
        self.extra_strikes(target_id, weapon.id if weapon else UNARMED, 1)

    def extra_strikes(
        self, target_id: str, item_ref: str, count: int, flurry: bool = False,
        stunning: bool = False,
    ) -> str:
        """Strikes besides the action, which may still be to come."""
        used, self.action_used = self.action_used, False
        told = self.attack(
            target_id, item_ref, strikes_only=count, flurry=flurry, stunning=stunning
        )
        self.action_used = used
        return told

    def exhaust_frenzied(self) -> None:
        """The price of a frenzy, once the rage is over."""
        for character in self.state.characters.values():
            if "frenzied" in character.effects and character.status != "dead":
                character.tire(1)
                self.record(f"{character.name} is exhausted (level {character.exhaustion})")

    # --- what a hit brings ------------------------------------------------

    def stun(self, target: Enemy) -> list[str]:
        """Stunning Strike: until the end of the monk's next turn."""
        actor = self.actor
        if "stunned" in MONSTERS[target.monster].condition_immunities:
            return [self.record(f"{target.name} cannot be stunned", FAILED)]
        spend(actor, "ki")
        dc = _ki_dc(actor)
        saved, total, note = self.enemy_save(target, "con", dc, magical=False)
        line = f"Stunning Strike: {target.name} con save {total} vs DC {dc}{note}, "
        if saved:
            return [self.record(f"{line}success", FAILED)]
        target.stunned_by, target.stunned_turns = actor.id, STUN_TURNS
        lines = [self.record(f"{line}failure: it is stunned", PASSED)]
        return lines + self.end_spells([
            s for s in self.state.spells
            if s.caster_id == target.id and effect_of(s).concentration
        ])

    def outlast_stuns(self, character_id: str) -> None:
        """One more turn of the monk is over, or was passed over."""
        for enemy in self.state.encounter.enemies:
            if enemy.stunned_by == character_id:
                enemy.stunned_turns -= 1
                if enemy.stunned_turns <= 0:
                    enemy.stunned_by, enemy.stunned_turns = "", 0
                    if enemy.hp > 0:
                        self.record(f"{enemy.name} is no longer stunned")

    def sweep(self, target: Enemy) -> list[str]:
        """Open Hand Technique, for each hit of a Flurry of Blows."""
        if target.prone or "prone" in MONSTERS[target.monster].condition_immunities:
            return []
        dc = _ki_dc(self.actor)
        saved, total, note = self.enemy_save(target, "dex", dc, magical=False)
        target.prone = not saved
        outcome = "keeps its footing" if saved else "is knocked down"
        return [self.record(
            f"{target.name} {outcome} (dex save {total} vs DC {dc}){note}",
            FAILED if saved else PASSED,
        )]

    def reap(self, standing: list[str]) -> list[str]:
        """Dark One's Blessing, if one of those who stood before has fallen."""
        actor = self.actor
        if not actor.has("dark_blessing") or actor.status != "ok":
            return []
        if set(standing) <= {e.id for e in self.living_enemies()}:
            return []
        gift = max(1, actor.modifier("cha") + actor.level)
        if not actor.gain_temp_hp(gift):
            return []
        return [self.record(f"Dark One's Blessing: {actor.name} has {gift} temporary HP")]

    # --- reactions --------------------------------------------------------

    def protect(self, enemy: Enemy, target: Character | Companion, mode: Advantage) -> Advantage:
        """A shield held before someone else (the Protection fighting style)."""
        if mode == "disadvantage":
            return mode
        for guard in self.state.characters.values():
            if (
                guard.id != target.id and guard.chose("style", "protection")
                and guard.status == "ok" and "blinded" not in guard.conditions
                and any(i.worn and i.place == "shield" for i in guard.items)
                and self.can_react(guard) and self.reacts(
                    guard, "protection", f"{enemy.name} attacks {target.name}")
            ):
                self.react(guard)
                self.record(f"{guard.name} holds a shield before {target.name}")
                return _combine(mode, "disadvantage")
        return mode

    def cut_short(
        self, enemy: Enemy, target: Character | Companion, roll: D20Result, armor: int
    ) -> D20Result:
        """Cutting Words: a bard who allows it spends a die where it could spoil the hit."""
        if "charmed" in MONSTERS[enemy.monster].condition_immunities:
            return roll
        for bard in self.state.characters.values():
            sides = 8 if bard.level >= 5 else 6
            if (
                not bard.has("cutting_words")
                or bard.status != "ok" or roll.total - armor >= sides
                or not remaining(bard, "inspiration") or not self.can_react(bard)
                or not self.reacts(
                    bard, "cutting_words",
                    f"{enemy.name} hits {target.name}: {roll.total} against AC {armor}",
                    f"Bardic Inspiration, a d{sides}")
            ):
                continue
            self.react(bard)
            spend(bard, "inspiration")
            less = self.die(sides)
            self.record(f"{bard.name} mocks {enemy.name}: {less} off its attack")
            total = roll.total - less
            return replace(
                roll, total=total, breakdown=f"{roll.breakdown} - {less} cutting words = {total}"
            )
        return roll

    def lessen(
        self, enemy: Enemy, target: Character, parts: list[tuple[int, str]], missile: bool
    ) -> list[tuple[int, str]]:
        """What the one who is hit can still do about it: Uncanny Dodge, Deflect Missiles."""
        announced = sum(amount for amount, _ in parts)
        if (
            not announced or target.status != "ok" or "blinded" in target.conditions
            or not self.can_react(target)
        ):
            return parts
        struck = f"{enemy.name} hits {target.name} for {announced} damage"
        dodges = target.has("uncanny_dodge") and self.reacts(target, "uncanny_dodge", struck)
        if not dodges and not (
            missile and target.has("deflect_missiles")
            and self.reacts(target, "deflect_missiles", struck)
        ):
            return parts
        self.react(target)
        if dodges:
            self.record(f"{target.name} rolls with the blow: half damage", PASSED)
            return [(amount // 2, kind) for amount, kind in parts]
        less = self._roll("1d10").total + max(0, target.modifier("dex") + target.level)
        self.record(f"{target.name} deflects the missile: {less} less damage", PASSED)
        left = []
        for amount, kind in parts:
            taken = min(amount, less)
            less -= taken
            left.append((amount - taken, kind))
        return left

    def throw_back(self, monk: Character, enemy: Enemy, attack: Attack) -> list[str]:
        """A caught missile returns to whoever sent it, for 1 ki and as part of the same
        reaction, if the player allows it."""
        if (
            not monk.has("deflect_missiles") or not remaining(monk, "ki")
            or monk.status != "ok" or enemy.hp <= 0
            or _BOULDER.search(attack.name) or self.spares(monk, enemy)
            # Nobody gives up a hiding place without being asked.
            or self.unseen(monk) or self.under(monk.id, "turns_away")
            or not self.reacts(
                monk, "throw_back", f"{monk.name} has caught what {enemy.name} sent", "1 ki")
        ):
            return []
        spend(monk, "ki")
        modifier = monk.modifier("dex")
        mode = _combine(
            "disadvantage" if HINDERS_ATTACKS & set(monk.conditions) else "none",
            self.weary(monk), self.attack_mode(enemy.id, monk),
        )
        hit, critical, rolled = self.aim_at(
            enemy, modifier + monk.proficiency_bonus, mode, roller=monk.id, weapon=True)
        line = f"{monk.name} catches the missile and throws it at {enemy.name}: {rolled}"
        if not hit:
            return [self.record(f"{line}, miss", FAILED)]
        damage = max(0, self._damage_roll([MONK_DIE], critical) + modifier)
        kind = attack.damage[0][1] if attack.damage else None
        hurt = self._hurt_enemy(enemy, damage, kind, critical=critical)
        return [self.record(f"{line}, hit. {hurt}", PASSED)]

    def strike_back(
        self, enemy: Enemy, attack: Attack, target: Character | Companion
    ) -> list[str]:
        """Giant Killer: a hunter answers something big that attacked up close, hit or miss."""
        if (
            isinstance(target, Companion) or not target.chose("prey", "giant_killer")
            or not attack.melee or enemy.hp <= 0 or not self._is_big(enemy)
            or target.status != "ok" or "blinded" in target.conditions
            or not self.can_react(target) or self.spares(target, enemy)
            or self.under(enemy.id, "veiled")
            # Nobody gives up a hiding place, or burns themselves, without being asked.
            or self.unseen(target) or self.under(target.id, "turns_away")
            or MONSTERS[enemy.monster].traits.searing
            or not self.reacts(
                target, "giant_killer", f"{enemy.name} has attacked {target.name} up close")
        ):
            return []
        weapon = self.berserk_with(target) or close_weapon(target)
        self.react(target)
        self.record(f"{target.name} strikes back")
        return [self.strike_out_of_turn(target, enemy, weapon.id if weapon else UNARMED)]

    def _is_big(self, enemy: Enemy) -> bool:
        size = MONSTERS[enemy.monster].size
        if size == "large" and self.under(enemy.id, "shrunk"):
            return False
        return size in BIG or enemy.large

    # --- healing ----------------------------------------------------------

    def preserve_life(self) -> None:
        """Hit points shared out one by one to whoever is worst off, none above half."""
        actor = self.actor
        pool = 5 * actor.level
        hurt = [
            c for c in self.state.characters.values()
            if c.status != "dead" and c.hp < c.max_hp // 2 and not self.is_stone(c)
            and c.unhealing not in ("all", "magic")
        ]
        if not hurt:
            raise RuleError("Nobody in the party is below half of their hit points")
        given = {c.id: 0 for c in hurt}
        while pool:
            low = [c for c in hurt if c.hp + given[c.id] < c.max_hp // 2]
            if not low:
                break
            worst = min(low, key=lambda c: (c.hp + given[c.id]) / c.max_hp)
            given[worst.id] += 1
            pool -= 1
        self.record(f"{actor.name} calls on the power that preserves life")
        for character in hurt:
            if given[character.id]:
                healed = character.heal_character(given[character.id])
                self.record(f"{character.name} regains {healed} HP")
                self.close_wounds(character)

    # --- metamagic --------------------------------------------------------

    def twist(
        self, spell: Spell, option: str, level: int, target_id: str | None, second_id: str,
        choice: str,
    ) -> tuple[int, str]:
        """Check a metamagic option before anything is spent. Returns its cost in sorcery
        points, and for a Twinned or Heightened Spell whom it concerns."""
        actor = self.actor
        if not actor.chose("metamagic", option):
            raise RuleError(f"{actor.name} does not know that metamagic")
        cost = METAMAGIC_COST.get(option) or max(1, level)
        if remaining(actor, "sorcery") < cost:
            raise RuleError(f"That takes {points_of(cost)}")
        effect = choose(spell.key, choice)[1]
        later = spell.key in SUSTAINED and SUSTAINED[spell.key].waits
        harms = not effect and not later and spell.kind in ("attack", "save", "auto")
        if option == "empowered" and not harms:
            raise RuleError(f"{spell.name} has no damage dice to roll again")
        if option == "heightened":
            saves = harms and spell.kind == "save" if not effect else (
                effect.aim == "enemy" and effect.save and not effect.pool
                and not effect.spell_attack and not effect.slick
                and not (effect.start_save and not effect.count)
            )
            if not saves or not self.foes():
                raise RuleError(f"{spell.name} allows no saving throw to make harder")
            chosen = self.foe(target_id) if target_id else max(
                self.foes(), key=lambda e: e.hp)
            return cost, chosen.id
        if option != "twinned":
            return cost, ""
        if effect:
            reach = effect.count + effect.more_per_slot * max(0, level - spell.level)
            single = effect.aim != "self" and reach == 1
        else:
            single = not spell.area and (harms or spell.kind == "heal")
        if not single or spell.key in MANY_TARGETS:
            raise RuleError(f"{spell.name} cannot be twinned: it does not aim at one target")
        on_enemy = effect.aim == "enemy" if effect else harms
        if on_enemy:
            others = [e.id for e in self.foes() if not target_id
                      or e.id != self.foe(target_id).id]
        else:
            first = self.character(target_id).id if target_id else actor.id
            others = [c.id for c in self.state.characters.values()
                      if c.id != first and c.status != "dead"]
        if second_id and second_id not in others or not others:
            raise RuleError(f"A twinned {spell.name} needs a second target")
        return cost, second_id or others[0]


def close_weapon(character: Character) -> Item | None:
    """The best weapon in the pack for a fight hand to hand, else a bow, else None."""
    weapons = [i for i in character.items if i.item_type == "weapon"]

    def worth(weapon: Item) -> tuple[bool, float]:
        strike = blow(character, weapon)
        # Something like the damage of an average blow.
        return not strike.ranged, (strike.to_hit + 8) * (
            _heft(weapon) + strike.modifier + strike.bonus)

    return max(weapons, key=worth, default=None)


def _heft(weapon: Item) -> float:
    """A weapon's average damage, to find the best one in the pack."""
    count, _, sides = str(weapon.properties.get("damage", "1d6")).partition("d")
    sides = sides.split("+")[0]
    if not count.isdigit() or not sides.isdigit():
        return 0
    return int(count) * (int(sides) + 1) / 2
