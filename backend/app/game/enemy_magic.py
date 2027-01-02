"""Creatures that cast spells: what they choose, how they pay, and what stops them.

The server chooses the spell, so that every model plays a priest alike; whoever runs the
game chooses only the target. What a spell does is the same data the party's spells use.
A lasting spell is an `ActiveSpell` with the creature as its caster. The conditions it
gives a character are an `Affliction` that names the spell; the two end together.
"""

import re

from app.game.deeds import mend
from app.game.magic import concentration_of, effect_of, name_of, tidy
from app.game.state import (
    FAILED, INCAPACITATING, PASSED, ActiveSpell, Affliction, Companion, Enemy,
)
from app.rules.casting import DAMAGE_KINDS, HINDERS, WARDS, Casting
from app.rules.character import Character, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage, D20Result, roll_d20
from app.rules.monsters import ALL_MONSTERS, Attack
from app.rules.spell_effects import EFFECTS, SpellEffect
from app.rules.spells import SPELLS, Spell

FEY_BLOOD = {"elf", "half_elf"}  # magic cannot put them to sleep
OPENING_ROUNDS = 2  # when creatures cast the spells that last
CROWD = 3  # with so many in reach, a blast comes before the caster hides
_TERM = re.compile(r"(\d+)d(\d+)|(\d+)")
# What a spell does to a character's conditions, where its data does not name one.
_CONDITIONS = {"sleep": "unconscious"}


def average(notation: str) -> float:
    """The mean of dice notation without subtraction, such as "3d4+3"."""
    return sum(
        int(flat) if flat else int(count) * (int(sides) + 1) / 2
        for count, sides, flat in _TERM.findall(notation)
    )


class EnemyMagicMixin:
    """The part of TurnContext that casts the monsters' spells."""

    def cast_as_enemy(
        self, enemy: Enemy, target: Character | Companion, advantage: Advantage = "none"
    ) -> str | None:
        """Spend a creature's turn on a spell. None: it attacks (as well) instead."""
        casting = MONSTERS[enemy.monster].casting
        if casting is None or self.prey_of(enemy) or self.under(enemy.id, "silenced"):
            return None
        ready = self._ready_spells(enemy, casting)
        if "cure_wounds" in ready and (friend := self._in_need()):
            return self._heal_friend(enemy, casting, friend, ready["cure_wounds"])
        if self.state.encounter.round <= OPENING_ROUNDS:
            chosen = self._lasting_choice(enemy, target, ready)
            if chosen:
                done = self._cast_long(enemy, casting, chosen, ready[chosen], target)
                if not EFFECTS[chosen].bonus_action:
                    return done
                # A bonus action: only a cantrip or its weapons may follow.
                ready = {k: level for k, level in ready.items() if not level}
        chosen = self._harmful_choice(enemy, casting, ready)
        if chosen is None:
            return None
        return self._cast_harm(enemy, casting, chosen, ready[chosen], target, advantage)

    # --- choosing ---------------------------------------------------------

    @staticmethod
    def _ready_spells(enemy: Enemy, casting: Casting) -> dict[str, int]:
        """The spells it can still cast, each with the level it would cast it at."""
        ready = {}
        for known in casting.spells:
            if known.a_day is not None:  # innate spells keep their lowest level
                if not known.a_day or enemy.casts_used.get(known.spell, 0) < known.a_day:
                    ready[known.spell] = known.level
                continue
            slot = next((
                level for level, count in casting.slots
                if level >= known.level and enemy.slots_used.get(str(level), 0) < count
            ), None)
            if slot:
                ready[known.spell] = slot
        return ready

    def _in_need(self) -> Enemy | None:
        """The worst off of its side, below half its hit points, that magic can heal."""
        hurt = [
            e for e in self.living_enemies()
            if e.hp * 2 < e.max_hp and MONSTERS[e.monster].kind not in ("undead", "construct")
        ]
        return min(hurt, key=lambda e: e.hp / e.max_hp, default=None)

    def _lasting_choice(
        self, enemy: Enemy, target: Character | Companion, ready: dict[str, int]
    ) -> str | None:
        busy = concentration_of(self.state, enemy.id) is not None
        blast_first = self.state.encounter.round == 1 and self._crowd() >= CROWD and any(
            SPELLS[k].area and SPELLS[k].kind in DAMAGE_KINDS for k in ready)
        for key in (*HINDERS, *WARDS):
            effect = EFFECTS[key]
            if key not in ready or effect.concentration and busy:
                continue
            if key == "greater_invisibility" and blast_first:
                continue
            if key in WARDS:
                if not any(s.spell == key for s, _ in self.spells_on(enemy.id)):
                    return key
            elif self._open_to(key, effect, target):
                return key
        return None

    def _open_to(self, key: str, effect: SpellEffect, target: Character | Companion) -> list:
        """The characters a hindering spell could take hold of now."""
        if effect.count and isinstance(target, Companion):
            return []  # companions have no conditions
        standing = self.present()
        condition = _CONDITIONS.get(key, effect.condition)
        found = [
            c for c in (standing if not effect.count else [target])
            if condition not in c.conditions and not self._has_spell(c.id, key)
            and not INCAPACITATING & set(c.conditions)
        ]
        if key == "sleep":
            found = [c for c in found if c.race not in FEY_BLOOD]
            if found and min(c.hp for c in found) > average(f"{effect.pool[0]}d{effect.pool[1]}"):
                return []  # it would hardly work
        return found

    def _has_spell(self, target_id: str, key: str) -> bool:
        return any(s.spell == key for s, _ in self.spells_on(target_id))

    def _crowd(self) -> int:
        """How many an area spell would catch."""
        return len(self.present()) + len(self.state.companions)

    def _harmful_choice(
        self, enemy: Enemy, casting: Casting, ready: dict[str, int]
    ) -> str | None:
        """What hurts most on average: a spell, or its weapons (None)."""
        monster = MONSTERS[enemy.monster]
        crowd = self._crowd()
        best, most = None, sum(
            average(dice) for attack in monster.attacks for dice, _ in attack.damage
        )
        for key, level in ready.items():
            spell = SPELLS[key]
            if spell.kind not in DAMAGE_KINDS:
                continue
            worth = average(self._spell_dice(spell, level, casting.level))
            worth *= crowd if spell.area else 1
            if worth > most:
                best, most = key, worth
        return best

    # --- paying, and being stopped ----------------------------------------

    def _pay(self, enemy: Enemy, casting: Casting, spell: Spell, level: int) -> bool:
        """Spend the slot and announce the spell. False: it was countered."""
        if not spell.reaction:
            self.spring("casts", enemy)
            if not enemy.hp:
                return False
        known = casting.knows(spell.key)
        if known.a_day is None:
            enemy.slots_used = {
                **enemy.slots_used, str(level): enemy.slots_used.get(str(level), 0) + 1
            }
        elif known.a_day:
            enemy.casts_used = {
                **enemy.casts_used, spell.key: enemy.casts_used.get(spell.key, 0) + 1
            }
        self.record(
            f"{enemy.name} casts {spell.name}{f' (level {level})' if spell.level else ''}"
        )
        return not (spell.level and self._counter(enemy, spell, level))

    def _counter(self, enemy: Enemy, spell: Spell, level: int) -> bool:
        """Counterspell, cast as a reaction by the first of the party who allows it."""
        if self.under(enemy.id, "unseen") or enemy.hidden or self.unseen_foe(enemy):
            return False
        encounter = self.state.encounter
        for character in self.state.characters.values():
            slot = character.lowest_slot(3)
            if (
                "counterspell" not in character.spells
                or not slot or character.status != "ok" or not self.can_react(character)
                or "blinded" in character.conditions  # it must see the casting
                # After a bonus-action spell only a cantrip can be cast that turn.
                or encounter.bonus_spell and character.id == encounter.active_id
                or not self.reacts(
                    character, "counterspell",
                    f"{enemy.name} casts {spell.name}{f' (level {level})' if level else ''}",
                    f"level {slot} slot")
            ):
                continue
            character.spend_slot(slot)
            self.react(character)
            self.reveal(character)
            self.record(f"{character.name} casts Counterspell (level {slot} slot)")
            if level > slot:  # it takes an ability check to undo stronger magic
                dc, ability = 10 + level, character.rules.caster_ability
                roll = self.check(character, ability, dc=dc)
                if roll.total < dc:
                    self.record(f"{ability} check vs DC {dc}: {roll.breakdown}, failure", FAILED)
                    return False
                self.record(f"{ability} check vs DC {dc}: {roll.breakdown}, success", PASSED)
            # Said in full: "the spell fails" made a model think that Counterspell had.
            self.record(f"{enemy.name}'s {spell.name} is countered and does nothing", PASSED)
            return True
        return False

    def counters(self, spell: Spell, text: str, seen: bool = True) -> bool:
        """Whether a creature stops a spell of the acting character, who has just paid for
        it. It spends its reaction only on spells of level 2 or higher."""
        if spell.level < 2 or not seen:
            return False
        for enemy in self.living_enemies():
            casting = MONSTERS[enemy.monster].casting
            if (
                casting is None or not casting.knows("counterspell") or enemy.reacted
                or enemy.turned or self.under(enemy.id, "loses_turn")
                or any(e.condition == "blinded" for _, e in self.spells_on(enemy.id))
            ):
                continue
            level = self._ready_spells(enemy, casting).get("counterspell")
            if not level:
                continue
            self.record(f"{self.actor.name} begins to cast {spell.name}{text}")
            enemy.reacted = True
            if self._pay(enemy, casting, SPELLS["counterspell"], level):
                self.record(
                    f"{self.actor.name}'s {spell.name} is countered and does nothing", FAILED)
                return True
            return False
        return False

    def can_react(self, character: Character) -> bool:
        """One reaction a round, and none for those who cannot act."""
        return (
            character.id not in self.state.encounter.reacted
            and not INCAPACITATING & set(character.conditions)
            and not self.under(character.id, "misty")
        )

    def react(self, character: Character) -> None:
        if self.living_enemies():
            encounter = self.state.encounter
            encounter.reacted = [*encounter.reacted, character.id]

    # --- what the spells do -----------------------------------------------

    def _heal_friend(self, enemy: Enemy, casting: Casting, friend: Enemy, level: int) -> str:
        spell = SPELLS["cure_wounds"]
        start = len(self.log)
        if self._pay(enemy, casting, spell, level):
            amount = self._roll(self._spell_dice(spell, level, casting.level)).total
            healed = mend(friend, amount + casting.modifier)
            self.record(f"{friend.name} regains {healed} HP", FAILED)
        return " ".join(self.log[start:])

    def _cast_harm(
        self, enemy: Enemy, casting: Casting, key: str, level: int,
        target: Character | Companion, advantage: Advantage,
    ) -> str:
        spell, start = SPELLS[key], len(self.log)
        if not spell.area:
            target = self.face(enemy, target)
            if target is None:
                return self.log[-1]
        if self._pay(enemy, casting, spell, level):
            dice = self._spell_dice(spell, level, casting.level)
            if spell.kind == "attack":
                blow = Attack(spell.name, casting.to_hit, ((dice, spell.damage_type),))
                self.strike(enemy, blow, target, advantage, f" ({spell.name})", spell=True)
            else:
                targets = [target]
                if spell.area:
                    targets = self.present()
                    targets += self.state.companions
                self.blast(
                    targets, spell.save_ability, casting.dc, self._roll(dice).total,
                    spell.damage_type, spell.half_on_save, spell=key, foe=enemy,
                )
        return " ".join(self.log[start:])

    def blast(
        self, targets: list, ability: str, dc: int, rolled: int, kind: str, half: bool,
        spell: str = "", foe: Enemy | None = None,
    ) -> list[str]:
        """Harm without an attack roll: each target saves, or simply suffers it."""
        lines = []
        for target in targets:
            companion = isinstance(target, Companion)
            if not companion and target.status == "dead":
                continue  # killed by the share of a bond
            damage, saved, prefix = rolled, False, ""
            if ability:
                if companion:
                    modifier = ALL_MONSTERS[target.monster].save_modifiers[ability]
                    save = roll_d20(modifier, "none", self.rng)
                else:
                    save = self.check(
                        target, ability, save=True, spell=bool(spell), foe=foe, dc=dc)
                saved = save.total >= dc
                if saved:
                    damage = rolled // 2 if half else 0
                prefix = (
                    f"{target.name} {ability} save {save.total} vs DC {dc}: "
                    f"{'success' if saved else 'failure'}. "
                )
            elif spell == "magic_missile" and not companion and (
                target.worn.missile_proof
                or self._has_spell(target.id, "shield") or self._raise_shield(
                    target, f"Magic missiles fly at {target.name}")
            ):
                what = "brooch" if target.worn.missile_proof else "shield"
                lines.append(self.record(f"The {what} stops every dart at {target.name}", PASSED))
                continue
            if not damage:
                outcome = f"{target.name} is unhurt"
            elif companion:
                outcome = self.hurt_companion(target, [(damage, kind)])
            else:
                outcome, damage = self.harm(target, [(damage, kind)], magical=bool(spell))
            lines.append(self.record(prefix + outcome, PASSED if saved else FAILED))
            if damage and not companion:
                lines += self.aftermath(target, damage, foe.id if foe else "")
        self.retort()
        return lines

    def _cast_long(
        self, enemy: Enemy, casting: Casting, key: str, level: int,
        target: Character | Companion,
    ) -> str:
        """A spell that lasts, on its own side or on the party."""
        spell, effect, start = SPELLS[key], EFFECTS[key], len(self.log)
        if key in WARDS:
            others = [e for e in self.living_enemies() if e.id != enemy.id]
            reached = [enemy, *others][:effect.count]
        elif effect.count:
            target = self.face(enemy, target)
            reached = [target] if isinstance(target, Character) else []
        else:
            reached = self._open_to(key, effect, target)
        if not reached:
            return " ".join(self.log[start:]) or self.record(f"{enemy.name} hesitates")
        if not self._pay(enemy, casting, spell, level):
            return " ".join(self.log[start:])
        if key in HINDERS:
            reached = self._not_resisting(enemy, casting, effect, reached)
        if not reached:
            self.record("Nobody is affected", PASSED)
            return " ".join(self.log[start:])
        self.state.spells = [*self.state.spells, ActiveSpell(
            spell=key, caster_id=enemy.id, targets=[t.id for t in reached], dc=casting.dc,
            power=effect.images, rounds=effect.rounds,
        )]
        if key in HINDERS:
            for character in reached:
                self._take_hold(enemy, key, effect, casting.dc, character)
        else:
            names = ", ".join(t.name for t in reached)
            self.record(f"{names} {'are' if len(reached) > 1 else 'is'} {effect.tag}")
        return " ".join(self.log[start:])

    def _not_resisting(
        self, enemy: Enemy, casting: Casting, effect: SpellEffect, targets: list[Character]
    ) -> list[Character]:
        for character in list(targets):
            worn = character.worn
            if (effect.condition in ("paralyzed", "restrained") and worn.free
                    or effect.condition == "poisoned" and worn.unpoisoned):
                self.record(f"The spell cannot hold {character.name}", PASSED)
                targets = [c for c in targets if c is not character]
        if effect.pool:  # Sleep: no saving throw, the weakest first while the dice last
            count, sides = effect.pool
            left = self._roll(f"{count}d{sides}").total
            self.record(f"The spell can affect {left} hit points of creatures")
            caught = []
            for character in sorted(targets, key=lambda c: c.hp):
                if character.hp > left:
                    break
                left -= character.hp
                caught.append(character)
            return caught
        if effect.spell_attack:
            struck = []
            for character in targets:
                mode = self.enemy_attack_mode(enemy, character.id, spell=True)
                hit, _, text = self._attack_roll(
                    casting.to_hit, self.armor_class(character), mode, roller=enemy.id
                )
                self.record(
                    f"{text}, {'hits' if hit else 'misses'} {character.name}",
                    FAILED if hit else PASSED,
                )
                if hit:
                    struck.append(character)
            return struck
        caught = []
        for character in targets:
            roll = self.check(
                character, effect.save, save=True, spell=True, foe=enemy, dc=casting.dc)
            saved = roll.total >= casting.dc
            self.record(
                f"{character.name} {effect.save} save vs DC {casting.dc}: {roll.breakdown}, "
                f"{'success' if saved else 'failure'}", PASSED if saved else FAILED,
            )
            if not saved:
                caught.append(character)
        return caught

    def _take_hold(
        self, enemy: Enemy, key: str, effect: SpellEffect, dc: int, target: Character
    ) -> None:
        """Give a character the conditions of a spell, and a way out of it."""
        condition = _CONDITIONS.get(key, effect.condition)
        if condition or effect.saves_again:
            self._keep(Affliction(
                target_id=target.id, source_id=enemy.id, source=enemy.name, spell=key,
                conditions=[condition] if condition else [], dc=dc if effect.saves_again else 0,
                ability=effect.save if effect.saves_again else "",
                # The plants of Entangle can be torn with an action.
                escape_dc=dc if condition == "restrained" else 0,
            ))
        if condition:
            target.set_condition(condition, True)
        self.record(f"{target.name} is {effect.tag}", FAILED)
        self.test_concentration(target)

    # --- defence, and how their spells end --------------------------------

    def aim_at(
        self, enemy: Enemy, bonus: int, mode: Advantage, crit_range: int = 20,
        roller: str = "", weapon: bool = False, melee: bool = False,
    ) -> tuple[bool, bool, str]:
        """An attack roll by the party's side, against images, a Shield and (`melee`: a blow
        hand to hand) a Parry as well."""
        blind = roller in self.state.characters and (
            "blinded" in self.state.characters[roller].conditions
        )
        active = next((s for s, e in self.spells_on(enemy.id) if e.images and s.power), None)
        if active and not blind and self.image_draws(active):
            self.record(f"The attack goes to an image of {enemy.name}")
            armor = 10 + MONSTERS[enemy.monster].initiative
            hit, _, text = self._attack_roll(bonus, armor, mode, crit_range, roller, weapon)
            if hit:
                active.power -= 1
                self.record(f"An image of {enemy.name} bursts, {active.power} left")
                if not active.power:
                    self.end_spells([active])
            return False, False, text
        roll, armor = self._to_hit(bonus, mode, roller, weapon), self.enemy_armor_class(enemy)
        player = self.state.characters.get(roller)

        def settled(roll: D20Result) -> tuple[bool, bool]:
            critical = roll.natural >= crit_range
            return critical or roll.natural != 1 and roll.total >= armor, critical

        def once_more(roll: D20Result) -> D20Result:
            return self.second_chance(
                player, roll, f"{player.name} misses {enemy.name}", armor, failed=True)

        hit, critical = settled(roll)
        if not hit and player:
            roll = once_more(roll)
            hit, critical = settled(roll)
        if hit and not critical and roll.total < armor + EFFECTS["shield"].ac:
            if self.enemy_shields(enemy):
                hit, armor = False, self.enemy_armor_class(enemy)
                if player:
                    roll = once_more(roll)
                    hit, critical = settled(roll)
        if hit and not critical and melee and (
                parry := self.parries(enemy, roll.total - armor, roller)):
            hit, armor = False, armor + parry
            if player:
                roll = once_more(roll)
                hit, critical = settled(roll)
        self.natural = roll.natural
        return hit, critical, f"{roll.breakdown} vs AC {armor}"

    def enemy_shields(self, enemy: Enemy) -> bool:
        """A creature casts Shield as its reaction; the spell lasts until its next turn."""
        casting = MONSTERS[enemy.monster].casting
        if (
            casting is None or not casting.knows("shield") or self._has_spell(enemy.id, "shield")
            or enemy.reacted or self.under(enemy.id, "loses_turn")
            or self.under(enemy.id, "silenced")
        ):
            return False
        level = self._ready_spells(enemy, casting).get("shield")
        if not level:
            return False
        enemy.reacted = True
        if not self._pay(enemy, casting, SPELLS["shield"], level):
            return False
        self.state.spells = [*self.state.spells, ActiveSpell(
            spell="shield", caster_id=enemy.id, targets=[enemy.id],
            rounds=EFFECTS["shield"].rounds,
        )]
        return True

    def shake_caster(self, enemy: Enemy, damage: int) -> str:
        """Harm may break a creature's concentration: what to add to the line about it."""
        active = concentration_of(self.state, enemy.id)
        if active is None or not enemy.hp:
            return ""
        dc = max(10, damage // 2)
        saved, total, note = self.enemy_save(enemy, "con", dc, magical=False)
        name = name_of(active)
        if saved:
            return f". {enemy.name} keeps up {name} ({total} vs DC {dc}){note}"
        self.state.spells = [s for s in self.state.spells if s is not active]
        tidy(self.state)
        return f". {enemy.name} loses hold of {name} ({total} vs DC {dc}){note}"

    def stop_casters(self) -> str:
        """End the spells of creatures that fell or can no longer concentrate."""
        foes = {e.id for e in self.state.encounter.enemies}
        before = [s for s in self.state.spells if s.caster_id in foes]
        tidy(self.state)
        ended = [
            name_of(s) for s in before if not any(s is k for k in self.state.spells)
        ]
        return f". {' and '.join(ended)} ends" if ended else ""

    # --- sleepers ---------------------------------------------------------

    def rouse(self, target: Character) -> list[str]:
        """Harm wakes a character from a magical sleep."""
        lines = []
        for active in list(self.state.spells):
            if effect_of(active).wakes and target.id in active.targets:
                self._release(active, target.id)
                if target.hp:
                    lines.append(self.record(f"{target.name} wakes up", PASSED))
        return lines

    def wake_ally(self, target_id: str) -> str:
        """The action of shaking someone awake, or out of a charm if they make the save."""
        target = self.character(target_id)
        charms = self.charms_on(target)
        if target is self.actor or not (
            charms or any(e.wakes for _, e in self.spells_on(target.id))
        ):
            raise RuleError(f"{target.name} is neither charmed nor under a magical sleep")
        self._use_action()
        self.action_used = True
        self.record(f"{self.actor.name} shakes {target.name}")
        told = self.rouse(target)
        for charm in charms:
            if not self.shake_off(target, charm):
                told.append(f"{target.name} is still charmed")
        return " ".join(told)
