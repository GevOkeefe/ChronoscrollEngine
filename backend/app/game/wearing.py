"""Putting things on and off, potions, scrolls, the charges of magic items, and what magic weapons
add to a hit. What each item does is data in `rules/gear.py`.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

from app.game.magic import name_of, settle, tidy
from app.game.state import FAILED, PASSED, ActiveSpell, Enemy
from app.rules import items
from app.rules.character import Character, Item, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Again
from app.rules.gear import NOTHING, Cast, Power, scroll_power
from app.rules.potions import Potion, potion
from app.rules.spells import SPELLS, Spell, school

COPY_GP = 50  # for each level of a spell copied into a spellbook


def copy_price(character: Character, spell: Spell) -> int:
    """Gold pieces to copy a spell; an evoker pays half for evocation."""
    price = COPY_GP * spell.level
    cheap = character.has("evocation_savant") and school(spell.key) == "evocation"
    return price // 2 if cheap else price


SLOT_RETURNED = 3  # the highest slot a Pearl of Power gives back
# A player who says in their own words that they put something on or take it off.
_ON = r"put on|don(?!['’]?t)|wear|equip|strap on|slip on|pull on|attune to"
_OFF = r"take off|remove|doff|unequip|pull off|slip off"
_SAID = re.compile(
    rf"\bI(?:['’]ll| will| then| now| also| quickly| carefully)* (?:(?P<on>{_ON})|(?P<off>{_OFF}))\b"
    r"(?P<what>[^.!?;]*)", re.I,
)


@dataclass(frozen=True)
class Source:
    """Where the power of a spell comes from: the caster's own slot, or an item."""

    level: int
    text: str  # what was spent, for the log
    modifier: int
    dc: int
    to_hit: int
    pay: Callable[[], None]
    own: bool = True
    choice: str = ""  # for a spell that offers several effects
    second: str = ""  # whom a Twinned Spell reaches besides
    again: Again | None = None  # the dice an Empowered Spell may roll again


class _Fizzled(Exception):
    """A scroll was too hard to read. Raised before the spell has done anything."""


class WearingMixin:
    """The part of TurnContext about what characters wear and the magic items they use."""

    # --- on and off -------------------------------------------------------

    def wear(self, item_ref: str, worn: bool) -> bool:
        """Put something on or take it off. Returns whether it took the action."""
        actor = self.actor
        if actor.status != "ok":
            raise RuleError(f"{actor.name} is in no state to do that")
        fighting = bool(self.living_enemies())
        self.act_freely()
        item = actor.find_item(item_ref, worn=not worn)
        if fighting and item.place != "shield":
            raise RuleError(
                f"In a fight there is no time for {item.name}; only a shield can change"
            )
        if (leaves := self._leaves(item, worn)) and self.clings(leaves):
            return False
        if fighting:
            self._use_action()
        if worn:
            item, old = actor.put_on(item.id)
            verb = "takes up" if item.place in ("shield", "held") else "puts on"
            instead = f" in place of {old.name}" if old else ""
            self.record(f"{actor.name} {verb} {item.name}{instead}")
        else:
            item = actor.take_off(item.id)
            verb = "puts away" if item.place in ("shield", "held") else "takes off"
            self.record(f"{actor.name} {verb} {item.name}")
        before = {s.spell: name_of(s) for s in self.state.spells}
        tidy(self.state)  # Mage Armor ends under real armor
        for key in before.keys() - {s.spell for s in self.state.spells}:
            self.record(f"{before[key]} ends")
        self.action_used = self.action_used or fighting
        return fighting

    def _leaves(self, item: Item, worn: bool) -> Item | None:
        """What would have to come off: the item itself, or the one whose place it takes."""
        if not worn:
            return item
        if item.place in ("", "ring", "held") or self.actor.wear_blocker(item):
            return None
        return next((i for i in self.actor.items if i.worn and i.place == item.place), None)

    def dress_as_told(self, text: str) -> None:
        """Outside a fight, "I put on my chain mail" does just that, if it names one thing."""
        said = _SAID.search(text)
        if not said or self.living_enemies() or self.actor.status != "ok":
            return
        on = bool(said["on"])
        what = f" {' '.join(re.findall(r'[a-z0-9+]+', said['what'].lower()))} "
        meant = {
            i.name.lower(): i for i in self.actor.items if i.place and i.worn != on
            and f" {' '.join(re.findall(r'[a-z0-9+]+', i.name.lower()))} " in what
        }
        # "Chain Mail, +1" holds the words of no other item, but "ring" may name several.
        if len(meant) != 1:
            return
        item = next(iter(meant.values()))
        try:
            self.wear(item.id, on)
        except RuleError as problem:  # the story should know that it did not work
            self.record(str(problem), FAILED)

    # --- using items ------------------------------------------------------

    def use_item(
        self, item_ref: str, target_id: str | None, spell_key: str | None = None,
        charges: int = 0, quick: bool = False, choice: str = "",
    ) -> str:
        """Drink, read or use something. `quick`: a scroll read as a bonus action. `choice`:
        the effect, for a scroll of a spell that offers several."""
        self._use_action()
        self.act_freely()
        actor = self.actor
        item = actor.find_item(item_ref)
        if not item.charges_left:  # another of the same name may have some
            item = next((
                i for i in actor.items if i.name == item.name and i.charges_left
            ), item)
        if item.gear.scroll:
            return self._read_scroll(item, target_id, quick, choice)
        if item.item_type != "potion":
            return self._use_charges(item, target_id, spell_key, charges)
        if known := potion(item.name):
            return self._drink(item, known, self.character(target_id) if target_id else actor)
        healing = item.properties.get("healing")
        if not healing:
            # No tracked effect: the potion is used up and the story says what it does.
            actor.remove_item(item.id)
            self.action_used = True
            return self.record(f"{actor.name} uses {item.name}; its effect plays out in the story")
        target = self.character(target_id) if target_id else actor
        healed = target.heal_character(
            max(0, self.healing(target, self._bounded_roll(healing)))
        )
        actor.remove_item(item.id)
        self.action_used = True
        line = self.record(f"{actor.name} uses {item.name}: {target.name} regains {healed} HP")
        return line + self.close_wounds(target)

    def use_quickly(self, item_ref: str, target_id: str | None) -> None:
        """A thief's Fast Hands: a potion as the bonus action."""
        self._need("fast_hands", "Fast Hands")
        encounter = self.state.encounter
        if self.actor.find_item(item_ref).item_type != "potion":
            raise RuleError("Fast Hands are for potions")
        if encounter.bonus_used:
            raise RuleError("You have already used your bonus action this turn")
        self.use_item(item_ref, target_id)
        encounter.bonus_used = True

    def _drink(self, item: Item, known: Potion, target: Character) -> str:
        """A potion that does more than heal. What would be wasted is refused."""
        actor, effect = self.actor, known.effect
        if target.status == "dead":
            raise RuleError(f"{target.name} is beyond the help of a potion")
        if known.poison and target is not actor:
            raise RuleError(f"{actor.name} will not poison a companion")
        if known.slow and self.living_enemies():
            raise RuleError(f"{item.name} takes a minute to apply: there is no time in a fight")
        if effect and effect.strength and effect.strength <= target.score("str"):
            raise RuleError(f"{target.name} is already as strong as {item.name} would make them")
        actor.remove_item(item.id)
        self.action_used = True
        if known.poison:
            lines = [self.record(f"{actor.name} drinks {item.name}"), *self.swallow_poison(target)]
            return ". ".join(lines)
        # It is the drinker's own, whoever held the bottle: it ends on their turns.
        self.replace_effect(known.key, [target.id])
        self.state.spells = [*self.state.spells, ActiveSpell(
            spell=known.key, potion=item.name, caster_id=target.id, targets=[target.id],
            rounds=effect.rounds,
        )]
        if known.temp_hp:
            target.gain_temp_hp(known.temp_hp, known.key)
        settle(self.state)
        return self.record(f"{actor.name} uses {item.name}: {target.name} is {effect.tag}")

    def _read_scroll(
        self, item: Item, target_id: str | None, quick: bool, choice: str
    ) -> str:
        """Cast the spell on a scroll: no slot, and the scroll is gone."""
        actor, encounter = self.actor, self.state.encounter
        self.calm()
        if reason := actor.scroll_blocker(item):
            raise RuleError(reason)
        spell = SPELLS[item.gear.scroll]
        if quick and encounter.bonus_used:
            raise RuleError("You have already used your bonus action this turn")
        if encounter.bonus_spell and spell.level:
            raise RuleError("After a bonus-action spell only a cantrip can be cast this turn")
        ability = actor.rules.caster_ability
        highest = max((int(k) for k, pool in actor.spell_slots.items() if pool.max), default=0)

        def pay() -> None:
            actor.remove_item(item.id)
            if quick:
                encounter.bonus_used = encounter.bonus_spell = True
            if spell.level > highest:
                needed = 10 + spell.level
                roll = self.check(actor, ability, dc=needed)
                read = roll.total >= needed
                self.record(
                    f"{actor.name} {ability} check to read the scroll vs DC {needed}: "
                    f"{roll.breakdown}, {'success' if read else 'failure'}",
                    PASSED if read else FAILED,
                )
                if not read:
                    raise _Fizzled
            self._show_hand(spell, choice)

        dc, to_hit = scroll_power(spell.level)
        try:
            return self._work(spell, Source(
                level=spell.level, text=f" ({item.name})", modifier=actor.modifier(ability),
                dc=dc, to_hit=to_hit, pay=pay, own=False, choice=choice,
            ), target_id)
        except _Fizzled:
            self.action_used = True
            return self.record(f"The writing fades from {item.name}, and nothing happens", FAILED)

    def copy_scroll(self, item_ref: str) -> bool:
        """A wizard writes the spell of a scroll into the spellbook. Returns False: it is
        nothing for a fight, so it never takes the action."""
        actor = self.actor
        item = actor.find_item(item_ref)
        if actor.status != "ok" or self.living_enemies():
            raise RuleError("Copying a spell takes hours of peace and quiet")
        self.act_freely()
        if reason := actor.copy_blocker(item):
            raise RuleError(reason)
        spell = SPELLS[item.gear.scroll]
        price, dc = copy_price(actor, spell), 10 + spell.level
        if actor.gold_cp < price * 100:
            raise RuleError(f"Copying {spell.name} takes {price} gp for ink and materials")
        actor.gold_cp -= price * 100
        actor.remove_item(item.id)
        self.record(f"{actor.name} spends {price} gp on fine ink to copy {spell.name}")
        roll = self.check(actor, "arcana", dc=dc)
        copied = roll.total >= dc
        self.record(
            f"{actor.name} arcana check to copy the spell vs DC {dc}: {roll.breakdown}, "
            f"{'success' if copied else 'failure'}", PASSED if copied else FAILED,
        )
        if copied:
            actor.spells = [*actor.spells, spell.key]
            self.record(f"{actor.name} now knows {spell.name}", PASSED)
        else:
            self.record(f"The writing fades from {item.name}, and nothing is learned", FAILED)
        return False

    def _ready(self, item: Item, charges: int = 1) -> None:
        """Refuse an item that is not worn, or has too few charges."""
        if item.place and not item.worn:
            raise RuleError(f"Put on {item.name} first" if item.place != "held"
                            else f"Attune to {item.name} first")
        if item.charges_left < charges:
            left = item.charges_left
            raise RuleError(f"{item.name} has {left} charge{'s' * (left != 1)} left"
                            if left else f"{item.name} has no charges left")

    def _use_charges(
        self, item: Item, target_id: str | None, spell_key: str | None, charges: int
    ) -> str:
        actor, known = self.actor, item.gear.charges
        if known is None:
            raise RuleError(f"{item.name} has no automatic effect; describe how you use it")
        if known.casts:
            return self._cast_from(item, target_id, spell_key, charges)
        if known.calls:
            return self.call_from(item)
        if known.flies:
            self._ready(item)
            return self.take_wing(item)
        if known.teleports:
            raise RuleError(f"{item.name} takes the party to a known place: choose one on the map")
        if known.by_itself:
            raise RuleError(f"{item.name} spends its charges by itself, on a critical hit")
        self._ready(item)
        if known.slot:
            spent = [
                int(level) for level, pool in actor.spell_slots.items()
                if pool.used and int(level) <= SLOT_RETURNED
            ]
            if not spent:
                raise RuleError(
                    f"{actor.name} has no spent spell slot of level {SLOT_RETURNED} or lower"
                )
            actor.spell_slots[str(max(spent))].used -= 1
            self._spend_charges(item, 1)
            self.action_used = True
            return self.record(
                f"{actor.name} uses {item.name} and regains a level {max(spent)} spell slot"
            )
        if known.strike:
            raise RuleError(f"{item.name} spends its charges on a hit: choose them as you attack")
        item = self._spend_charges(item, 1)
        self.action_used = True
        return self.record(
            f"{actor.name} uses {item.name} ({item.charges_left} of {item.charges_max} charges "
            "left); its effect plays out in the story"
        )

    def _cast_from(
        self, item: Item, target_id: str | None, spell_key: str | None, charges: int
    ) -> str:
        actor, known = self.actor, item.gear.charges
        self.calm()
        casts: tuple[Cast, ...] = known.casts
        cast = casts[0] if not spell_key else next(
            (c for c in casts if c.spell == spell_key), None
        )
        if cast is None:
            raise RuleError(f"{item.name} does not hold that spell")
        charges = max(cast.cost, charges)
        if charges > (cast.most or item.charges_max if cast.rises else cast.cost):
            raise RuleError(f"That is too many charges for {item.name}")
        self._ready(item, charges)
        spell = SPELLS[cast.spell]
        if self.state.encounter.bonus_spell:
            raise RuleError("After a bonus-action spell only a cantrip can be cast this turn")
        ability = actor.rules.caster_ability if actor.rules.caster else None
        spent = f"{charges} charge{'s' * (charges != 1)}"

        def pay() -> None:
            self._spend_charges(item, charges)
            self._show_hand(spell)

        return self._work(spell, Source(
            level=(cast.level or spell.level) + charges - cast.cost,
            text=f" ({item.name}, {spent})",
            modifier=actor.modifier(ability) if ability else 0,
            dc=known.dc or actor.spell_dc(ability),
            to_hit=known.to_hit or actor.spell_attack(ability),
            pay=pay, own=False,
        ), target_id)

    def _spend_charges(self, item: Item, charges: int) -> Item:
        """Take charges from an item. The last one may destroy it."""
        actor, known = self.actor, item.gear.charges
        item = actor.single_out(item)
        item.charges_used += charges
        if item.charges_left or not known.breaks:
            return item
        if known.breaks == "spent":
            self._destroy(item, f"{item.name} is used up")
            return item
        rolled = self.die(20)
        self.record(f"The last charge of {item.name}: d20 [{rolled}]")
        if rolled == 1:
            self._destroy(item, f"{item.name} crumbles and is destroyed"
                          if known.breaks == "gone" else f"{item.name} loses its magic")
            if known.breaks != "gone":
                left = items.stock(known.breaks)
                actor.add_item(left.name, 1, left.item_type, dict(left.properties))
        return item

    def spend_charge_of(self, bearer: Character, item: Item) -> None:
        """One charge of something another than the acting character may carry."""
        acting, self.actor_id = self.actor_id, bearer.id
        try:
            self._spend_charges(item, 1)
        finally:
            self.actor_id = acting

    def _destroy(self, item: Item, line: str) -> None:
        self.actor.remove_item(item.id)
        self.record(line, FAILED)

    def recharge(self, character: Character) -> None:
        """A long rest: charges return, as the rules have it at dawn."""
        for item in character.items:
            known = item.gear.charges
            if not item.charges_used or not known or not known.regains:
                continue
            back = item.charges_used
            if known.regains != "all":
                back = min(back, self._roll(known.regains).total)
            item.charges_used -= back
            self.record(
                f"{character.name}'s {item.name} regains {back} "
                f"charge{'s' * (back != 1)} ({item.charges_left}/{item.charges_max})"
            )

    # --- weapons ----------------------------------------------------------

    def weapon_power(self, weapon: Item | None) -> Power:
        return self.actor.weapon_power(weapon) if weapon else NOTHING

    def check_strike(self, weapon: Item | None, charges: int) -> None:
        """Refuse charges that this weapon cannot spend on a hit."""
        if not charges:
            return
        strike = weapon.gear.charges.strike if weapon and weapon.gear.charges else None
        if strike is None:
            raise RuleError("This weapon has no charges to spend on a hit")
        if charges > strike.most:
            raise RuleError(f"{weapon.name} spends at most {strike.most} on a hit")
        self._ready(weapon, charges)

    def gear_damage(
        self, target: Enemy, weapon: Item, power: Power, critical: bool, harm: str | None
    ) -> list[str]:
        """What a magic weapon deals on top of its hit."""
        lines = []
        kind = "" if self.host(target) else MONSTERS[target.monster].kind  # a friend's body
        extras = []
        if power.extra and (not power.against or kind in power.against):
            extras.append((power.extra[0], power.extra[1] or harm, critical))
        if critical and power.on_critical:
            extras.append((power.on_critical, harm, False))
        for dice, damage_type, twice in extras:
            if target.hp > 0:
                hurt = self._hurt_enemy(
                    target, self._damage_roll([dice], twice), damage_type, magical=True,
                    critical=critical,
                )
                lines.append(self.record(f"{weapon.name}: {hurt}", PASSED))
        return lines

    def spend_on_hit(
        self, target: Enemy, weapon: Item, charges: int, critical: bool
    ) -> list[str]:
        strike = weapon.gear.charges.strike
        self._spend_charges(weapon, charges)
        if strike.dc:
            saved, total, note = self.enemy_save(target, "con", strike.dc)
            if saved:
                return [self.record(
                    f"{target.name} con save vs DC {strike.dc}: {total}{note}, success", FAILED,
                )]
        dealt = self._damage_roll([strike.dice] * charges, critical and not strike.dc)
        hurt = self._hurt_enemy(target, dealt, strike.kind, magical=True, critical=critical)
        lines = [self.record(f"{weapon.name} spends its magic: {hurt}", PASSED)]
        if strike.leaves and target.hp > 0 and not self.host(target) and not (
            strike.leaves_dc and self.withstands(target, "con")
        ):
            self.leave(target, strike.leaves, weapon.name)
        return lines
