"""Spells that last: casting them, what they change, concentration and how they end.

Active spells are one list on the game state, for party and enemies alike. Nothing is
copied onto those affected (except Aid's hit points), so ending a spell is enough to
undo it. What each spell does is data in `rules/spell_effects.py`.
"""

from collections.abc import Iterable
from dataclasses import replace
from typing import TYPE_CHECKING

from app.game.afflictions import release_lifted
from app.game.state import (
    FAILED, HELPLESS, INCAPACITATING, PASSED, ActiveSpell, Enemy, GameState, _combine, _required,
)
from app.rules.character import Character, RuleError
from app.rules.data import MONSTERS, SKILLS
from app.rules.dice import Advantage, D20Result, roll_d20
from app.rules.potions import potion
from app.rules.spell_effects import (
    BEASTLY, CHOICES, COMMAND, DEEDS, EFFECTS, READIED, SUSTAINED, SpellEffect,
)
from app.rules.spells import SPELLS, Spell
from app.rules.srd import key_for

if TYPE_CHECKING:
    from app.game.wearing import Source


# In `Character.effects`, where the rules look: what some spells change about them.
LENT = ("strength", "staff", "beast")


def effect_of(active: ActiveSpell) -> SpellEffect:
    if active.trigger:
        return READIED[active.spell]
    if active.spell == "beast":
        return BEASTLY[active.choice]
    if active.spell in DEEDS:
        return DEEDS[active.spell]
    if active.potion:
        return potion(active.potion).effect
    if active.spell in SUSTAINED:
        return SUSTAINED[active.spell]
    return CHOICES[active.spell][active.choice][1] if active.choice else EFFECTS[active.spell]


def choose(spell: str, choice: str) -> tuple[str, SpellEffect | None]:
    """The chosen option's key ("" if the spell offers none) and the effect to cast.

    A model may name the option in its own words: "Bull's Strength", "strength".
    """
    options = CHOICES.get(spell)
    if options is None:
        return "", EFFECTS.get(spell)
    wanted = key_for(choice.strip())
    found = [wanted] if wanted in options else [
        key for key, (label, _) in options.items() if len(wanted) > 2 and wanted in key_for(label)
    ]
    if len(found) != 1:
        raise RuleError(
            f"Choose the effect of {SPELLS[spell].name}: "
            + ", ".join(f"{key} ({label})" for key, (label, _) in options.items())
        )
    return found[0], options[found[0]][1]


def name_of(active: ActiveSpell) -> str:
    if active.trigger:
        return "Readied " + (SPELLS[active.waits].name if active.waits in SPELLS else "strike")
    return active.potion or SPELLS[active.spell].name


def spells_on(state: GameState, target_id: str) -> list[tuple[ActiveSpell, SpellEffect]]:
    """The spells affecting someone. The same effect cast twice does not stack."""
    found = {}
    for active in state.spells:
        if target_id in active.targets:
            found.setdefault((active.spell, active.choice), (active, effect_of(active)))
    return list(found.values())


def concentration_of(state: GameState, caster_id: str) -> ActiveSpell | None:
    return next((
        s for s in state.spells if s.caster_id == caster_id and effect_of(s).concentration
    ), None)


def armor_class(state: GameState, character: Character, extra: int = 0) -> int:
    """A character's armor class with the spells on them (and perhaps one more bonus)."""
    effects = [effect for _, effect in spells_on(state, character.id)]
    total = character.armor_class
    if base := max((e.unarmored_base for e in effects), default=0):
        if not character.wears_armor:
            total = max(total, character.unarmored_class(base))
    total += sum(e.ac for e in effects) + extra
    return max([total, *(e.ac_floor for e in effects)])


def enemy_armor_class(state: GameState, enemy: Enemy) -> int:
    return enemy.armor_class + sum(e.ac for _, e in spells_on(state, enemy.id))


def settle(state: GameState) -> None:
    """What a spell lends or does to a character goes when it does."""
    release_lifted(state)
    if any(c.kind == "elemental" for c in state.companions):
        callers = {s.caster_id for s in state.spells if s.spell == COMMAND}
        state.companions = [
            c for c in state.companions if c.kind != "elemental" or c.owner_id in callers]
    for character in state.characters.values():
        if character.temp_from and not any(
            s.spell == character.temp_from and character.id in s.targets
            and (not s.choice or effect_of(s).temp_dice) for s in state.spells
        ):
            character.temp_hp, character.temp_from = 0, ""
        on = [e for _, e in spells_on(state, character.id)]
        strength = max((e.strength for e in on), default=0)
        lent = {"strength": str(strength)} if strength else {}
        if any(e.staff for e in on):
            lent["staff"] = "yes"
        if beast := next((e.beast for e in on if e.beast), ""):
            lent["beast"] = beast
        if lent != {k: v for k, v in character.effects.items() if k in LENT}:
            character.effects = lent | {
                k: v for k, v in character.effects.items() if k not in LENT}


def _distracted(state: GameState, caster_id: str) -> bool:
    """Whether a creature is under a spell that takes away its senses, not just its nerve."""
    return any(
        e.loses_turn and not e.obeys and e.condition != "frightened"
        for _, e in spells_on(state, caster_id)
    )


def tidy(state: GameState) -> None:
    """End what can no longer last: its caster or its last target is gone, and so on."""
    present = set(state.characters) | {e.id for e in state.encounter.enemies if e.hp > 0}
    creatures = {e.id: e for e in state.encounter.enemies}
    kept = []
    for active in state.spells:
        effect = effect_of(active)
        caster = state.characters.get(active.caster_id) or creatures.get(active.caster_id)
        held = effect.concentration or effect.shares_damage
        if caster is None or held and (not caster.hp or _distracted(state, caster.id)):
            continue
        targets = [t for t in active.targets if t in present]
        if active.spell == COMMAND:  # the elemental is gone, or belongs to an older command
            targets = [t for t in targets if any(
                c.owner_id == t and c.kind == "elemental" for c in state.companions)]
        if effect.unarmored_base:  # it ends for those who put on armor
            targets = [t for t in targets if not state.characters[t].wears_armor]
        if effect.misty:
            targets = [t for t in targets if state.characters[t].hp]
        if effect.thorns:  # it lasts as long as its temporary hit points
            targets = [t for t in targets if state.characters[t].temp_from == active.spell]
        active.targets = targets
        if targets or effect.mark:
            kept.append(active)
    state.spells = kept
    aided = {t for s in kept if s.spell == "aid" for t in s.targets}
    for character in state.characters.values():
        if character.id not in aided:
            character.end_aid()
    settle(state)


def view(state: GameState) -> list[dict]:
    """The active spells as the players see them; `caster` names a creature."""
    casters = {e.id: e.name for e in state.encounter.enemies}
    return [
        {
            "spell": s.spell, "name": name_of(s), "tag": effect_of(s).tag,
            "about": effect_of(s).about, "caster_id": s.caster_id, "caster": casters.get(s.caster_id, ""),
            "targets": s.targets, "concentration": effect_of(s).concentration,
            "helps": effect_of(s).aim != "enemy",
            "left": s.power if effect_of(s).images else None,
            # For one that strikes again: with what, and whether it can already.
            "again": effect_of(s).again, "ready": not s.fresh, "bound": effect_of(s).bound,
        }
        for s in state.spells
    ]


def told(state: GameState) -> list[str]:
    """One line per active spell for the Dungeon Master model."""
    names = {c.id: c.name for c in state.characters.values()}
    names |= {e.id: e.name for e in state.encounter.enemies}
    return [
        f"{name_of(s)}{'' if s.potion else ' by ' + names.get(s.caster_id, 'someone')} on "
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
        if trait in ("loses_turn", "exposed") and self.stunned(target_id):
            return True
        return any(getattr(effect, trait) for _, effect in self.spells_on(target_id))

    def armor_class(self, character: Character, extra: int = 0) -> int:
        return armor_class(self.state, character, extra)

    def enemy_armor_class(self, enemy: Enemy) -> int:
        host = self.host(enemy)
        return self.armor_class(host) if host else enemy_armor_class(self.state, enemy)

    def _extras(self, roller_id: str, kind: str, ability: str = "") -> list[tuple[int, str]]:
        """What spells add to a roll: an attack, a weapon attack, a save or a check."""
        extras = []
        for active, effect in self.spells_on(roller_id):
            name = name_of(active).lower()
            if effect.roll_die and kind != "check":
                extras.append((effect.roll_sign * self._roll(effect.roll_die).total, name))
            if effect.stealth and ability == "stealth":
                extras.append((effect.stealth, name))
            if effect.save_bonus and kind == "save" and effect.save_only in ("", ability):
                extras.append((effect.save_bonus, name))
            if effect.save_die and kind == "save":
                extras.append((self._roll(effect.save_die).total, name))
                self._release(active, roller_id)
            if effect.weapon_bonus and kind == "weapon":
                extras.append((effect.weapon_bonus, name))
            if effect.check_die and kind == "check":
                extras.append((self._roll(effect.check_die).total, name))
                self._release(active, roller_id)
        return extras

    def _with_spells(
        self, roll: D20Result, roller_id: str, kind: str, ability: str = ""
    ) -> D20Result:
        for amount, name in self._extras(roller_id, kind, ability):
            total = roll.total + amount
            sign = "+" if amount >= 0 else "-"
            roll = replace(
                roll, total=total,
                breakdown=f"{roll.breakdown} {sign} {abs(amount)} {name} = {total}",
            )
        return roll

    def check(
        self, character: Character, name: str, advantage: Advantage = "none",
        save: bool = False, bonus: int = 0, spell: bool = False, foe: Enemy | None = None,
        dc: int | None = None,
    ) -> D20Result:
        """A character's check or saving throw, with the spells on them.

        `spell`: it is a save against one, which some magic items help with. `foe`: the
        creature whose doing it is. `dc`: what it takes, if that is known by now.
        """
        if save and spell and character.worn.spell_saves:
            advantage = _combine(advantage, "advantage")
        if save and any(name in e.advantage_on for _, e in self.spells_on(character.id)):
            advantage = _combine(advantage, "advantage")
        if not save and self.adept(character, SKILLS.get(name, name)):
            advantage = _combine(advantage, "advantage")
        if (not save or name == "wis") and any(
            a.hinders for a in self.suffering(character, "curse")
        ):
            advantage = _combine(advantage, "disadvantage")
        if self.weary(character) != "none" or character.exhaustion and not save:
            advantage = _combine(advantage, "disadvantage")
        if "raging" in character.effects and SKILLS.get(name, name) == "str":
            advantage = _combine(advantage, "advantage")
        if (
            save and name == "dex" and character.has("danger_sense")
            and not {"blinded", *INCAPACITATING} & set(character.conditions)
        ):
            advantage = _combine(advantage, "advantage")
        if save and self._hates(character, foe):
            advantage = _combine(advantage, "disadvantage")
        if save and name in ("str", "dex") and (held := HELPLESS & set(character.conditions)):
            return D20Result(0, 0, [], 0, "none", f"no roll ({min(held)})")
        if save and name == "dex" and "restrained" in character.conditions:
            advantage = _combine(advantage, "disadvantage")
        roll = character.check(name, advantage, self.rng, save=save, bonus=bonus)
        kind = "save" if save else "check"
        roll = self._with_spells(roll, character.id, kind, name)
        return self.second_chance(character, roll, f"{character.name}'s {name} {kind}", dc)

    def adept(self, character: Character, ability: str) -> bool:
        """Whether a spell gives advantage on checks with this ability."""
        return any(e.adept == ability for _, e in self.spells_on(character.id))

    def hardy(self, character: Character) -> bool:
        """Whether poison finds it hard to take hold: by birth, by an item or by a spell."""
        return character.resists_poison or self.under(character.id, "antidote")

    def enemy_save(
        self, enemy: Enemy, ability: str, dc: int, advantage: Advantage = "none",
        magical: bool = True,
    ) -> tuple[bool, int, str]:
        """A creature's saving throw: whether it held, the total, and a note on spells."""
        if ability in ("str", "dex"):
            if self.under(enemy.id, "helpless"):
                return False, 0, " (helpless)"
            if enemy.stunned_by:
                return False, 0, " (stunned)"
        if enemy.id == self.heightened:
            self.heightened = ""
            advantage = _combine(advantage, "disadvantage")
        resistant = magical and MONSTERS[enemy.monster].traits.magic_resistance or (
            ability == "str" and enemy.large)
        weak = ability == "dex" and self.under(enemy.id, "snared") or any(
            ability in e.weak_save.split() for _, e in self.spells_on(enemy.id)
        )
        host = self.host(enemy) if ability in ("str", "dex", "con") else None
        roll = roll_d20(
            host.modifier(ability) if host else MONSTERS[enemy.monster].save_modifiers[ability],
            _combine(
                advantage, "disadvantage" if weak else "none",
                "advantage" if resistant else "none",
            ), self.rng,
        )
        extras = self._extras(enemy.id, "save", ability)
        total = roll.total + sum(amount for amount, _ in extras)
        note = "".join(f" ({name} {amount:+d})" for amount, name in extras)
        return total >= dc, total, note

    def attack_mode(
        self, target_id: str, attacker: Character | None = None,
        eyes: Character | None = None,
    ) -> Advantage:
        """How spells sway an attack by the party's side on a creature. `eyes`: who attacks,
        where only what they see counts and not that they are unseen."""
        target = next((e for e in self.state.encounter.enemies if e.id == target_id), None)
        aims = attacker is not None and self.under(attacker.id, "aims")
        open_to = aims or bool(target and target.reckless) or self.under(target_id, "exposed")
        eyes = eyes or attacker
        if (blind := self.blindly(eyes, target)) is not None:
            return _combine("advantage" if open_to else "none", blind if target else "none")
        hidden = attacker is not None and self.unseen(attacker)
        sees = eyes is not None and self.sees(eyes)
        veiled = any(
            e.veiled and not (sees and (e.unseen or e.hidden))
            for _, e in self.spells_on(target_id)
        ) or bool(target and self.unseen_foe(target) and not sees)
        veiled = veiled or target is not None and eyes is not None and self.gropes(eyes)
        return _combine(
            "advantage" if open_to or hidden else "none",
            "disadvantage" if veiled else "none",
        )

    def enemy_attack_mode(
        self, enemy: Enemy, target_id: str, spell: bool = False
    ) -> Advantage:
        """How spells and magic items sway a creature's attack on a character."""
        kind = MONSTERS[enemy.monster].kind
        on = [e for _, e in self.spells_on(target_id) if e.veiled]
        target = self.state.characters.get(target_id)
        hampered = (
            any(kind in e.veiled_from for e in on) or self.under(enemy.id, "hampered")
            or bool(spell and target and target.worn.spell_ward)
            or any(e.averse and s.caster_id == target_id for s, e in self.spells_on(enemy.id))
        )
        other = target or next((c for c in self.state.companions if c.id == target_id), None)
        if (blind := self.blindly(enemy, other)) is not None:
            return _combine("disadvantage" if hampered else "none", blind)
        # What only deceives the eye.
        hampered = hampered or any(not e.veiled_from for e in on) or target is not None and (
            "hidden" in target.effects or target.worn.displaced
            and "located" not in target.effects
            and not (INCAPACITATING | {"restrained"}) & set(target.conditions)
        )
        sees = target is not None and self.sees(target)
        unseen = enemy.hidden or not sees and (
            self.unseen_foe(enemy) or self.under(enemy.id, "unseen"))
        return _combine(
            "disadvantage" if hampered else "none", "advantage" if unseen else "none",
            *self.light_on(enemy, target),
        )

    def weapon_bonus(self, character: Character) -> int:
        return sum(e.weapon_bonus for _, e in self.spells_on(character.id))

    def extra_damage(
        self, target: Enemy, critical: bool, weapon_type: str | None = None,
        weapon: bool = True, struck: bool = True,
    ) -> list[str]:
        """Damage that the acting character's spells add to a hit, or (not `struck`) to a
        spell that needed none."""
        actor, messages, added = self.actor, [], set()
        found = {(s.spell, s.choice): s for s in self.state.spells if (
            s.caster_id == actor.id and target.id in s.targets
            if effect_of(s).mark or effect_of(s).haunts else actor.id in s.targets
        )}
        for active in found.values():
            effect = effect_of(active)
            if not effect.extra_damage or target.hp <= 0 or effect.weapon_only and not weapon:
                continue
            if not struck and not effect.haunts or effect.tag in added:
                continue  # a Potion of Growth and Enlarge make no giant twice over
            added.add(effect.tag)
            harm = self._hurt_enemy(
                target, self._damage_roll([effect.extra_damage], critical),
                effect.damage_type or weapon_type, magical=True, critical=critical,
            )
            messages.append(self.record(f"{name_of(active)}: {harm}"))
        return messages

    # --- casting ----------------------------------------------------------

    def _cast_lasting(
        self, spell: Spell, source: "Source", target_id: str | None
    ) -> str | None:
        """Cast a spell from the table. None if there is nothing here for it to act on,
        so that it remains an effect in the story (a sleeping guard, a cured illness).
        """
        actor, (choice, effect) = self.actor, choose(spell.key, source.choice)
        if effect.aim == "any":
            return self.dispel(spell, source, target_id)
        extra = max(0, source.level - spell.level) if spell.level else 0
        if effect.aim == "enemy":
            if not self.living_enemies():
                if effect.mark:
                    raise RuleError(f"{spell.name} needs an enemy to mark")
                return None
            self._require_initiative()
            targets = self._enemy_targets(spell, effect, extra, target_id)
        else:
            targets = self._party_targets(spell, effect, extra, target_id)
            if self.pointless(spell, targets[0]):
                return None
            self._allow_field(effect)
        if source.second:
            targets = [*targets, self.foe(source.second) if effect.aim == "enemy"
                       else self.character(source.second)]
        power = self._power(effect, extra, source.modifier)
        if effect.thorns and actor.temp_hp >= power:
            raise RuleError(f"{actor.name} already has as many temporary hit points")
        hidden = self.unseen(actor)  # before the casting gives them away
        source.pay()
        messages = [self.record(f"{actor.name} casts {spell.name}{source.text}")]
        self.drop_concentration(effect.concentration)
        self.part_darkness(spell.key)
        dc = source.dc
        if effect.pool:
            caught = self._overcome(spell, effect, targets, extra)
        elif effect.spell_attack:
            caught = [t for t in targets if self._touches(t, source.to_hit, hidden)]
        elif effect.save and effect.aim == "enemy" and not (
            effect.slick or effect.start_save and not effect.count  # a cloud: it saves later
        ):
            caught = [t for t in targets if not self._resists(t, effect, dc)]
        else:
            caught = targets
        if effect.lasts == "instant":
            messages += self.work_at_once(spell, targets[0], extra)
        elif not caught:
            messages.append(self.record("Nobody is affected", FAILED))
        else:
            self._begin(spell, effect, caught, dc, power, choice)
            if spell.key == "aid":
                for ally in caught:
                    healed = ally.gain_aid(5 * (1 + extra))
                    self.record(f"{ally.name} gains {healed} HP ({ally.hp}/{ally.max_hp} HP)")
            names = ", ".join(t.name for t in caught)
            verb = "are" if len(caught) > 1 else "is"
            messages.append(self.record(f"{names} {verb} {effect.tag}"))
            messages += self._at_once(effect, caught, dc, power)
            if ended := self.stop_casters():
                messages.append(self.record(ended.removeprefix(". ")))
        self.action_used = True
        return ". ".join(messages)

    @staticmethod
    def _power(effect: SpellEffect, extra: int, modifier: int) -> int:
        """The number a spell carries with it: hit points it lends, or images."""
        if effect.thorns:
            return 5 * (1 + extra)
        return max(0, modifier) if effect.turn_temp_hp else effect.images

    def _at_once(
        self, effect: SpellEffect, targets: list, dc: int, power: int
    ) -> list[str]:
        """What some spells do the moment they take hold."""
        messages = []
        for target in targets:
            if effect.thorns:
                target.gain_temp_hp(power, "armor_of_agathys")
                messages.append(self.record(f"{target.name} has {power} temporary HP"))
            if effect.temp_dice:
                target.gain_temp_hp(self._roll(effect.temp_dice).total, "enhance_ability")
                messages.append(self.record(f"{target.name} has {target.temp_hp} temporary HP"))
            if effect.antidote:
                self.neutralize_poison(target)
            if effect.fearless:
                target.set_condition("frightened", False)
            if effect.topples and "prone" not in MONSTERS[target.monster].condition_immunities:
                target.prone = True
            if effect.slick:
                messages += self._slip(target, effect, dc)
            if effect.breaks_focus:
                self._chill(target, dc)
        return messages

    def _chill(self, enemy: Enemy, dc: int) -> None:
        """Sleet may cost a creature its hold of a spell."""
        if active := concentration_of(self.state, enemy.id):
            saved, total, note = self.enemy_save(enemy, "con", dc)
            self.record(
                f"{enemy.name} con save {total} vs DC {dc}: {'success' if saved else 'failure'}"
                f"{note}", FAILED if saved else PASSED)
            if not saved:
                self.end_spells([active])

    def _slip(self, enemy: Enemy, effect: SpellEffect, dc: int) -> list[str]:
        if enemy.prone or self._resists(enemy, effect, dc):
            return []
        enemy.prone = True
        return [self.record(f"{enemy.name} slips and falls")]

    def _touches(self, enemy: Enemy, to_hit: int, hidden: bool) -> bool:
        """A spell attack that decides whether a lasting spell takes hold."""
        mode = _combine(
            "advantage" if hidden or enemy.prone else "none",
            self.attack_mode(enemy.id, eyes=self.actor),
            self.cursed_aim(enemy), self.weary(self.actor),
        )
        hit, _, text = self.aim_at(enemy, to_hit, mode, roller=self.actor_id)
        self.record(
            f"{text}, {'hits' if hit else 'misses'} {enemy.name}", PASSED if hit else FAILED
        )
        return hit

    def _begin(
        self, spell: Spell, effect: SpellEffect, targets: list, dc: int, power: int,
        choice: str = "",
    ) -> None:
        reached = [t.id for t in targets]
        if effect.shares_damage:  # one bond at a time for either side of it
            joined = {self.actor_id, *reached}
            self.state.spells = [
                s for s in self.state.spells
                if s.spell != spell.key or not joined & {s.caster_id, *s.targets}
            ]
        if not effect.concentration:  # cast again, it replaces itself
            self.replace_effect(spell.key, reached)
        self.state.spells = [*self.state.spells, ActiveSpell(
            spell=spell.key, choice=choice, caster_id=self.actor_id, targets=reached, dc=dc, power=power,
            rounds=effect.rounds, actions=3 if effect.rounds >= 10 else 1,
        )]

    def replace_effect(self, key: str, reached: list[str]) -> None:
        for active in self.state.spells:
            if active.spell == key:
                active.targets = [t for t in active.targets if t not in reached]
        tidy(self.state)

    def _party_targets(
        self, spell: Spell, effect: SpellEffect, extra: int, target_id: str | None
    ) -> list[Character]:
        actor = self.actor
        chosen = self.character(target_id) if target_id and effect.aim != "self" else actor
        if effect.aim == "other" and chosen is actor:
            raise RuleError(f"{spell.name} needs another member of the party")
        if chosen.status == "dead":
            raise RuleError(f"{chosen.name} is beyond this spell")
        if effect.unarmored_base and chosen.wears_armor:
            raise RuleError(f"{spell.name} works only on someone who wears no armor")
        others = [
            c for c in self.state.characters.values()
            if c.id != chosen.id and c.status != "dead"
        ]
        reached = [chosen, *others]
        return reached[:effect.count + effect.more_per_slot * extra] if effect.count else reached

    def _enemy_targets(
        self, spell: Spell, effect: SpellEffect, extra: int, target_id: str | None
    ) -> list[Enemy]:
        def immune(enemy: Enemy) -> str:
            monster = MONSTERS[enemy.monster]
            if host := self.host(enemy):
                return f"{spell.name} cannot reach the ghost inside {host.name}"
            if effect.only and monster.kind != effect.only:
                return f"{spell.name} works only on a {effect.only}"
            if effect.condition in monster.condition_immunities or (
                spell.key == "sleep" and monster.kind == "undead"
                or effect.minded and monster.intelligence <= 4
                or effect.condition == "poisoned" and "poison" in monster.immunities
            ):
                return f"{enemy.name} is immune to {spell.name}"
            return self.unmoved(enemy, spell, effect)

        if not self.foes():
            raise RuleError("There are no enemies in sight to target")
        open_to_it = [e for e in self.foes() if not immune(e)]
        if not effect.count:
            if not open_to_it:
                raise RuleError(f"Every enemy here is immune to {spell.name}")
            return open_to_it
        chosen = self.foe(_required(target_id, "target"))
        if reason := immune(chosen):
            raise RuleError(reason)
        others = [e for e in open_to_it if e.id != chosen.id]
        return [chosen, *others][:effect.count + effect.more_per_slot * extra]

    def _resists(self, enemy: Enemy, effect: SpellEffect, dc: int) -> bool:
        brave = effect.condition == "frightened" and MONSTERS[enemy.monster].traits.brave
        saved, total, note = self.enemy_save(
            enemy, effect.save, dc, "advantage" if brave or effect.wary else "none")
        self.record(
            f"{enemy.name} {effect.save} save {total} vs DC {dc}: "
            f"{'success' if saved else 'failure'}{note}", FAILED if saved else PASSED,
        )
        return saved

    def _overcome(
        self, spell: Spell, effect: SpellEffect, enemies: list[Enemy], extra: int
    ) -> list[Enemy]:
        """Sleep and Color Spray: no saving throw, the weakest first while the dice last."""
        count, sides = effect.pool
        left = self._roll(f"{count + 2 * extra}d{sides}").total
        self.record(f"The spell can affect {left} hit points of creatures")
        overcome = []
        for enemy in sorted(enemies, key=lambda e: e.hp):
            # Sleepers are passed over, and so are the blind if the spell must be seen.
            if any(
                s.spell in (spell.key, "sleep")
                or e.condition == effect.condition == "blinded"
                for s, e in self.spells_on(enemy.id)
            ):
                continue
            if enemy.hp > left:
                break
            left -= enemy.hp
            overcome.append(enemy)
        return overcome

    def carry_marks(self, target: Enemy) -> None:
        """A mark whose target fell moves to the next one, for a bonus action."""
        encounter = self.state.encounter
        for active in self.state.spells:
            if (active.caster_id == self.actor_id and effect_of(active).mark
                    and not active.targets and not encounter.bonus_used):
                active.targets, encounter.bonus_used = [target.id], True
                self.record(f"{name_of(active)} moves to {target.name}")

    # --- how spells end ---------------------------------------------------

    def end_spells(self, ending: Iterable[ActiveSpell]) -> list[str]:
        ending = list(ending)
        before = self.state.companions
        self.state.spells = [s for s in self.state.spells if s not in ending]
        tidy(self.state)
        lines = [self.record(f"{name_of(s)} ends") for s in ending]
        gone = [c.name for c in before if c not in self.state.companions]
        return [*lines, self.record(f"{', '.join(gone)} vanishes")] if gone else lines

    def end_lasting(self, *lasts: str) -> None:
        """End every spell of these durations, as a fight or a rest is over."""
        self.end_spells(s for s in self.state.spells if effect_of(s).lasts in lasts)

    def _release(self, active: ActiveSpell, target_id: str) -> None:
        """One creature is free of a spell; without targets a spell is over."""
        active.targets = [t for t in active.targets if t != target_id]
        if not active.targets and not effect_of(active).mark:
            self.state.spells = [s for s in self.state.spells if s is not active]
        settle(self.state)

    def forget(self, enemy: Enemy) -> None:
        """A fallen creature is no longer under anything."""
        for active in list(self.state.spells):
            if enemy.id in active.targets:
                self._release(active, enemy.id)

    def wake(self, enemy: Enemy) -> str:
        """Harm rouses sleepers and the entranced, and may end other spells."""
        shaken = ""
        for active, effect in self.spells_on(enemy.id):
            if effect.shakes_off:
                saved, total, note = self.enemy_save(
                    enemy, effect.save, active.dc, "advantage"
                )
                if saved:
                    self._release(active, enemy.id)
                shaken += (
                    f". {enemy.name} is {'no longer' if saved else 'still'} {effect.tag} "
                    f"({total} vs DC {active.dc}){note}"
                )
        roused = [s for s, effect in self.spells_on(enemy.id) if effect.wakes]
        for active in list(self.state.spells):
            if effect_of(active).wakes and enemy.id in active.targets:
                self._release(active, enemy.id)
        return (f". {enemy.name} comes to its senses" if roused else "") + shaken

    def reveal(self, character: Character) -> None:
        """Attacking or casting a spell ends invisibility, and gives away who hides."""
        self.stop_sneaking(character)
        if "hidden" in character.effects:
            character.effects = {k: v for k, v in character.effects.items() if k != "hidden"}
        for active in list(self.state.spells):
            if effect_of(active).hidden and character.id in active.targets:
                self._release(active, character.id)
                self.record(f"{character.name} is visible again")

    def spend(self, character: Character, *traits: str) -> None:
        """End the spells on a character that one attack or harmful spell uses up."""
        for active, effect in self.spells_on(character.id):
            if any(getattr(effect, trait) for trait in traits):
                self._release(active, character.id)
                self.record(f"{name_of(active)} ends")

    def test_concentration(self, character: Character, damage: int = 0) -> list[str]:
        """After harm or a condition: does the caster keep hold of the spell?"""
        active = concentration_of(self.state, character.id)
        if active is None:
            return []
        if not character.hp or INCAPACITATING & set(character.conditions):
            return self._lose_hold(active)
        if not damage:
            return []
        dc = max(10, damage // 2)
        roll = self.check(character, "con", save=True, dc=dc)
        held = roll.total >= dc
        lines = [self.record(
            f"{character.name} concentration vs DC {dc}: {roll.breakdown}, "
            f"{'success' if held else 'failure'}", PASSED if held else FAILED,
        )]
        # A spell that helped with this very save may be over already.
        if held or active not in self.state.spells:
            return lines
        return lines + self._lose_hold(active)

    def _lose_hold(self, active: ActiveSpell) -> list[str]:
        flyers = self.flyers_by(active)
        return [*self.end_spells([active]), *self.drop(flyers)]

    def stop_concentrating(self) -> None:
        active = concentration_of(self.state, self.actor_id)
        if active is None:
            raise RuleError(f"{self.actor.name} is not concentrating on a spell")
        self.record(f"{self.actor.name} lets go of a spell")
        self.end_spells([active])

    def count_round(self, caster_id: str) -> None:
        """At the start of the caster's turn in a fight."""
        for active in self.state.spells:
            if active.caster_id == caster_id:
                active.fresh = False
            if active.caster_id == caster_id and effect_of(active).lasts == "minutes":
                active.rounds -= 1
        self.end_spells(s for s in self.state.spells if s.rounds <= 0)

    def count_action(self) -> None:
        """Outside a fight a short spell covers its caster's next three actions."""
        self.tire_of_sneaking()
        mine = [
            s for s in self.state.spells
            if s.caster_id == self.actor_id and effect_of(s).lasts == "minutes"
        ]
        self.end_spells(s for s in mine if s.actions <= 0)
        for active in mine:
            active.actions -= 1
            active.fresh = False

    def end_enemy_turn(self, enemy_id: str) -> None:
        """Some spells allow a new saving throw at the end of each of its turns."""
        enemy = next((e for e in self.living_enemies() if e.id == enemy_id), None)
        if enemy is None:
            return
        self.pass_beat(enemy.id)
        for active in list(self.state.spells):
            effect = effect_of(active)
            if effect.slick and enemy.id in active.targets:
                self._slip(enemy, effect, active.dc)
                if effect.breaks_focus:
                    self._chill(enemy, active.dc)
            if effect.saves_again and enemy.id in active.targets:
                if self._resists(enemy, effect, active.dc):
                    self._release(active, enemy.id)
                    name = name_of(active)
                    self.record(f"{enemy.name} breaks free of {name} and is itself again")
        self.find_voice(enemy)
