"""Spells that last: casting them, what they change, concentration and how they end.

Active spells are one list on the game state, for party and enemies alike. Nothing is
copied onto those affected (except Aid's hit points), so ending a spell is enough to
undo it. What each spell does is data in `rules/spell_effects.py`.
"""

from collections.abc import Callable, Iterable
from dataclasses import replace

from app.game.state import (
    FAILED, INCAPACITATING, PASSED, ActiveSpell, Enemy, GameState, _combine, _required,
)
from app.rules.character import Character, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage, D20Result, roll_d20
from app.rules.spell_effects import CURABLE, EFFECTS, SpellEffect
from app.rules.spells import SPELLS, Spell


def effect_of(active: ActiveSpell) -> SpellEffect:
    return EFFECTS[active.spell]


def spells_on(state: GameState, target_id: str) -> list[tuple[ActiveSpell, SpellEffect]]:
    """The spells affecting someone. The same spell cast twice does not stack."""
    found = {}
    for active in state.spells:
        if target_id in active.targets:
            found.setdefault(active.spell, (active, effect_of(active)))
    return list(found.values())


def concentration_of(state: GameState, caster_id: str) -> ActiveSpell | None:
    return next((
        s for s in state.spells if s.caster_id == caster_id and effect_of(s).concentration
    ), None)


def armor_class(state: GameState, character: Character) -> int:
    """A character's armor class with the spells on them."""
    effects = [effect for _, effect in spells_on(state, character.id)]
    total = character.armor_class
    if base := max((e.unarmored_base for e in effects), default=0):
        if not character.wears_armor:
            total = max(total, character.unarmored_class(base))
    total += sum(e.ac for e in effects)
    return max([total, *(e.ac_floor for e in effects)])


def tidy(state: GameState) -> None:
    """End what can no longer last: its caster or its last target is gone, and so on."""
    present = set(state.characters) | {e.id for e in state.encounter.enemies if e.hp > 0}
    kept = []
    for active in state.spells:
        effect, caster = effect_of(active), state.characters.get(active.caster_id)
        if caster is None or effect.concentration and not caster.hp:
            continue
        targets = [t for t in active.targets if t in present]
        if effect.unarmored_base:  # it ends for those who put on armor
            targets = [t for t in targets if not state.characters[t].wears_armor]
        active.targets = targets
        if targets or effect.mark:
            kept.append(active)
    state.spells = kept
    aided = {t for s in kept if s.spell == "aid" for t in s.targets}
    for character in state.characters.values():
        if character.id not in aided:
            character.end_aid()


def view(state: GameState) -> list[dict]:
    """The active spells as the players see them."""
    return [
        {
            "spell": s.spell, "name": SPELLS[s.spell].name, "tag": effect_of(s).tag,
            "about": effect_of(s).about, "caster_id": s.caster_id,
            "targets": s.targets, "concentration": effect_of(s).concentration,
            "helps": effect_of(s).aim != "enemy",
        }
        for s in state.spells
    ]


def told(state: GameState) -> list[str]:
    """One line per active spell for the Dungeon Master model."""
    names = {c.id: c.name for c in state.characters.values()}
    names |= {e.id: e.name for e in state.encounter.enemies}
    return [
        f"{SPELLS[s.spell].name} by {names.get(s.caster_id, 'someone')} on "
        f"{', '.join(names[t] for t in s.targets if t in names) or 'nobody yet'}: "
        f"{effect_of(s).about}"
        for s in state.spells
    ]


class MagicMixin:
    """The part of TurnContext that keeps spells running."""

    # --- what the active spells change ------------------------------------

    def spells_on(self, target_id: str) -> list[tuple[ActiveSpell, SpellEffect]]:
        return spells_on(self.state, target_id)

    def under(self, target_id: str, trait: str) -> bool:
        """Whether some spell gives this creature the trait, such as "exposed"."""
        return any(getattr(effect, trait) for _, effect in self.spells_on(target_id))

    def armor_class(self, character: Character) -> int:
        return armor_class(self.state, character)

    def _extras(self, roller_id: str, kind: str) -> list[tuple[int, str]]:
        """What spells add to a roll: an attack, a weapon attack, a save or a check."""
        extras = []
        for active, effect in self.spells_on(roller_id):
            name = SPELLS[active.spell].name.lower()
            if effect.roll_die and kind != "check":
                extras.append((effect.roll_sign * self._roll(effect.roll_die).total, name))
            if effect.weapon_bonus and kind == "weapon":
                extras.append((effect.weapon_bonus, name))
            if effect.check_die and kind == "check":
                extras.append((self._roll(effect.check_die).total, name))
                self._release(active, roller_id)
        return extras

    def _with_spells(self, roll: D20Result, roller_id: str, kind: str) -> D20Result:
        for amount, name in self._extras(roller_id, kind):
            total = roll.total + amount
            sign = "+" if amount >= 0 else "-"
            roll = replace(
                roll, total=total,
                breakdown=f"{roll.breakdown} {sign} {abs(amount)} {name} = {total}",
            )
        return roll

    def check(
        self, character: Character, name: str, advantage: Advantage = "none",
        save: bool = False, bonus: int = 0,
    ) -> D20Result:
        """A character's check or saving throw, with the spells on them."""
        if save and any(name in e.advantage_on for _, e in self.spells_on(character.id)):
            advantage = _combine(advantage, "advantage")
        roll = character.check(name, advantage, self.rng, save=save, bonus=bonus)
        return self._with_spells(roll, character.id, "save" if save else "check")

    def enemy_save(self, enemy: Enemy, ability: str, dc: int) -> tuple[bool, int, str]:
        """A creature's saving throw: whether it held, the total, and a note on spells."""
        if ability in ("str", "dex") and self.under(enemy.id, "helpless"):
            return False, 0, " (helpless)"
        snared = ability == "dex" and self.under(enemy.id, "snared")
        roll = roll_d20(
            MONSTERS[enemy.monster].save_modifiers[ability],
            "disadvantage" if snared else "none", self.rng,
        )
        extras = self._extras(enemy.id, "save")
        total = roll.total + sum(amount for amount, _ in extras)
        note = "".join(f" ({name} {amount:+d})" for amount, name in extras)
        return total >= dc, total, note

    def attack_mode(self, target_id: str, attacker: Character | None = None) -> Advantage:
        """How spells sway an attack by the party's side on a creature."""
        hidden = attacker is not None and self.under(attacker.id, "hidden")
        return "advantage" if hidden or self.under(target_id, "exposed") else "none"

    def enemy_attack_mode(self, enemy: Enemy, target_id: str) -> Advantage:
        """How spells sway a creature's attack on a character."""
        kind = MONSTERS[enemy.monster].kind
        veiled = any(
            e.veiled and (not e.veiled_from or kind in e.veiled_from)
            for _, e in self.spells_on(target_id)
        )
        return "disadvantage" if veiled or self.under(enemy.id, "hampered") else "none"

    def weapon_bonus(self, character: Character) -> int:
        return sum(e.weapon_bonus for _, e in self.spells_on(character.id))

    def extra_damage(
        self, target: Enemy, critical: bool, weapon_type: str | None = None,
        weapon: bool = True,
    ) -> list[str]:
        """Damage that the acting character's spells add to a hit."""
        actor, messages = self.actor, []
        found = {s.spell: effect_of(s) for s in self.state.spells if (
            s.caster_id == actor.id and target.id in s.targets
            if effect_of(s).mark else actor.id in s.targets
        )}
        for key, effect in found.items():
            if not effect.extra_damage or target.hp <= 0 or effect.weapon_only and not weapon:
                continue
            harm = self._hurt_enemy(
                target, self._damage_roll([effect.extra_damage], critical),
                effect.damage_type or weapon_type, magical=True,
            )
            messages.append(self.record(f"{SPELLS[key].name}: {harm}"))
        return messages

    # --- casting ----------------------------------------------------------

    def _cast_lasting(
        self, spell: Spell, slot_level: int, slot_text: str, target_id: str | None,
        pay: Callable[[], None], modifier: int,
    ) -> str | None:
        """Cast a spell from the table. None if there is nothing here for it to act on,
        so that it remains an effect in the story (a sleeping guard, a cured illness).
        """
        actor, effect = self.actor, EFFECTS[spell.key]
        extra = max(0, slot_level - spell.level) if spell.level else 0
        if effect.aim == "enemy":
            if not self.living_enemies():
                if effect.mark:
                    raise RuleError(f"{spell.name} needs an enemy to mark")
                return None
            self._require_initiative()
            targets = self._enemy_targets(spell, effect, extra, target_id)
        else:
            targets = self._party_targets(spell, effect, extra, target_id)
            if spell.key == "lesser_restoration" and not self._ailment(targets[0]):
                return None
        pay()
        messages = [self.record(f"{actor.name} casts {spell.name}{slot_text}")]
        if effect.concentration and (old := concentration_of(self.state, actor.id)):
            self.end_spells([old])
        dc = 8 + actor.proficiency_bonus + modifier
        if spell.key == "sleep":
            caught = self._lull(targets, extra)
        elif effect.save:
            caught = [t for t in targets if not self._resists(t, effect, dc)]
        else:
            caught = targets
        if spell.key == "false_life":
            gained = self._roll("1d4+4").total + 5 * extra
            actor.temp_hp = max(actor.temp_hp, gained)
            messages.append(self.record(f"{actor.name} has {actor.temp_hp} temporary HP"))
        elif spell.key == "lesser_restoration":
            ailment = self._ailment(targets[0])
            targets[0].set_condition(ailment, False)
            messages.append(self.record(f"{targets[0].name} is no longer {ailment}"))
        elif not caught:
            messages.append(self.record("Nobody is affected", FAILED))
        else:
            self._begin(spell, effect, caught, dc)
            if spell.key == "aid":
                for ally in caught:
                    healed = ally.gain_aid(5 * (1 + extra))
                    self.record(f"{ally.name} gains {healed} HP ({ally.hp}/{ally.max_hp} HP)")
            names = ", ".join(t.name for t in caught)
            verb = "are" if len(caught) > 1 else "is"
            messages.append(self.record(f"{names} {verb} {effect.tag}"))
        self.action_used = True
        return ". ".join(messages)

    def _begin(self, spell: Spell, effect: SpellEffect, targets: list, dc: int) -> None:
        reached = [t.id for t in targets]
        if not effect.concentration:  # cast again, it replaces itself
            for active in self.state.spells:
                if active.spell == spell.key:
                    active.targets = [t for t in active.targets if t not in reached]
            tidy(self.state)
        self.state.spells = [*self.state.spells, ActiveSpell(
            spell=spell.key, caster_id=self.actor_id, targets=reached, dc=dc,
        )]

    def _party_targets(
        self, spell: Spell, effect: SpellEffect, extra: int, target_id: str | None
    ) -> list[Character]:
        actor = self.actor
        chosen = self.character(target_id) if target_id and effect.aim == "ally" else actor
        if chosen.status == "dead":
            raise RuleError(f"{chosen.name} is beyond this spell")
        if effect.unarmored_base and chosen.wears_armor:
            raise RuleError(f"{spell.name} works only on someone who wears no armor")
        others = [
            c for c in self.state.characters.values()
            if c.id != chosen.id and c.status != "dead"
        ]
        return [chosen, *others][:effect.count + effect.more_per_slot * extra]

    def _enemy_targets(
        self, spell: Spell, effect: SpellEffect, extra: int, target_id: str | None
    ) -> list[Enemy]:
        def immune(enemy: Enemy) -> str:
            monster = MONSTERS[enemy.monster]
            if effect.only and monster.kind != effect.only:
                return f"{spell.name} works only on a {effect.only}"
            if effect.condition in monster.condition_immunities or (
                spell.key == "sleep" and monster.kind == "undead"
            ):
                return f"{enemy.name} is immune to {spell.name}"
            return ""

        open_to_it = [e for e in self.living_enemies() if not immune(e)]
        if not effect.count:
            if not open_to_it:
                raise RuleError(f"Every enemy here is immune to {spell.name}")
            return open_to_it
        chosen = self.enemy(_required(target_id, "target"))
        if reason := immune(chosen):
            raise RuleError(reason)
        others = [e for e in open_to_it if e.id != chosen.id]
        return [chosen, *others][:effect.count + effect.more_per_slot * extra]

    def _resists(self, enemy: Enemy, effect: SpellEffect, dc: int) -> bool:
        saved, total, note = self.enemy_save(enemy, effect.save, dc)
        self.record(
            f"{enemy.name} {effect.save} save {total} vs DC {dc}: "
            f"{'success' if saved else 'failure'}{note}", FAILED if saved else PASSED,
        )
        return saved

    def _lull(self, enemies: list[Enemy], extra: int) -> list[Enemy]:
        """Sleep has no saving throw: it takes the weakest while its hit points last."""
        left = self._roll(f"{5 + 2 * extra}d8").total
        self.record(f"The spell can put {left} hit points of creatures to sleep")
        asleep = []
        for enemy in sorted(enemies, key=lambda e: e.hp):
            if any(s.spell == "sleep" for s, _ in self.spells_on(enemy.id)):
                continue
            if enemy.hp > left:
                break
            left -= enemy.hp
            asleep.append(enemy)
        return asleep

    @staticmethod
    def _ailment(character: Character) -> str:
        return next((c for c in CURABLE if c in character.conditions), "")

    def carry_marks(self, target: Enemy) -> None:
        """A mark whose target fell moves to the next one, for a bonus action."""
        encounter = self.state.encounter
        for active in self.state.spells:
            if (active.caster_id == self.actor_id and effect_of(active).mark
                    and not active.targets and not encounter.bonus_used):
                active.targets, encounter.bonus_used = [target.id], True
                self.record(f"{SPELLS[active.spell].name} moves to {target.name}")

    # --- how spells end ---------------------------------------------------

    def end_spells(self, ending: Iterable[ActiveSpell]) -> list[str]:
        ending = list(ending)
        self.state.spells = [s for s in self.state.spells if s not in ending]
        tidy(self.state)
        return [self.record(f"{SPELLS[s.spell].name} ends") for s in ending]

    def end_lasting(self, *lasts: str) -> None:
        """End every spell of these durations, as a fight or a rest is over."""
        self.end_spells(s for s in self.state.spells if effect_of(s).lasts in lasts)

    def _release(self, active: ActiveSpell, target_id: str) -> None:
        """One creature is free of a spell; without targets a spell is over."""
        active.targets = [t for t in active.targets if t != target_id]
        if not active.targets and not effect_of(active).mark:
            self.state.spells = [s for s in self.state.spells if s is not active]

    def forget(self, enemy: Enemy) -> None:
        """A fallen creature is no longer under anything."""
        for active in list(self.state.spells):
            if enemy.id in active.targets:
                self._release(active, enemy.id)

    def wake(self, enemy: Enemy) -> str:
        """Harm rouses sleepers and the entranced."""
        roused = [s for s, effect in self.spells_on(enemy.id) if effect.wakes]
        for active in list(self.state.spells):
            if effect_of(active).wakes and enemy.id in active.targets:
                self._release(active, enemy.id)
        return f". {enemy.name} comes to its senses" if roused else ""

    def reveal(self, character: Character) -> None:
        """Attacking or casting a spell ends invisibility."""
        for active in list(self.state.spells):
            if effect_of(active).hidden and character.id in active.targets:
                self._release(active, character.id)
                self.record(f"{character.name} is visible again")

    def test_concentration(self, character: Character, damage: int = 0) -> list[str]:
        """After harm or a condition: does the caster keep hold of the spell?"""
        active = concentration_of(self.state, character.id)
        if active is None:
            return []
        if not character.hp or INCAPACITATING & set(character.conditions):
            return self.end_spells([active])
        if not damage:
            return []
        dc = max(10, damage // 2)
        roll = self.check(character, "con", save=True)
        held = roll.total >= dc
        lines = [self.record(
            f"{character.name} concentration vs DC {dc}: {roll.breakdown}, "
            f"{'success' if held else 'failure'}", PASSED if held else FAILED,
        )]
        return lines if held else lines + self.end_spells([active])

    def stop_concentrating(self) -> None:
        active = concentration_of(self.state, self.actor_id)
        if active is None:
            raise RuleError(f"{self.actor.name} is not concentrating on a spell")
        self.record(f"{self.actor.name} lets go of a spell")
        self.end_spells([active])

    def count_round(self, caster_id: str) -> None:
        """At the start of the caster's turn in a fight."""
        for active in self.state.spells:
            if active.caster_id == caster_id and effect_of(active).lasts == "minutes":
                active.rounds -= 1
        self.end_spells(s for s in self.state.spells if s.rounds <= 0)

    def count_action(self) -> None:
        """Outside a fight a short spell covers its caster's next three actions."""
        mine = [
            s for s in self.state.spells
            if s.caster_id == self.actor_id and effect_of(s).lasts == "minutes"
        ]
        self.end_spells(s for s in mine if s.actions <= 0)
        for active in mine:
            active.actions -= 1

    def end_enemy_turn(self, enemy_id: str) -> None:
        """Some spells allow a new saving throw at the end of each of its turns."""
        enemy = next((e for e in self.living_enemies() if e.id == enemy_id), None)
        if enemy is None:
            return
        for active in list(self.state.spells):
            effect = effect_of(active)
            if effect.saves_again and enemy.id in active.targets:
                if self._resists(enemy, effect, active.dc):
                    self._release(active, enemy.id)
                    name = SPELLS[active.spell].name
                    self.record(f"{enemy.name} breaks free of {name} and is itself again")
