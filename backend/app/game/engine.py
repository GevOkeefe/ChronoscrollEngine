"""Deterministic resolution of everything that changes the game during a turn.

Both the player's declared intent and the DM model's tool calls go through
TurnContext, so the same rules and limits apply to each. All dice come from here.
"""

from collections.abc import Callable

from app.game.afflictions import AfflictionsMixin
from app.game.ailments import AilmentsMixin
from app.game.curses import CursesMixin
from app.game.dm_actions import DmActionsMixin
from app.game.enemy_magic import EnemyMagicMixin
from app.game.magic import MagicMixin, choose
from app.game.state import (  # noqa: F401 (re-exported: callers import these from here)
    CLAIM_MEMORY, FAILED, GROUP_DC, HINDERS_ATTACKS, HINDERS_CHECKS, INCAPACITATING, LOOTING,
    MAX_EFFECT_ROLL, MAX_LISTED_ENEMIES, PASSED, SHOPPING, UNARMED,
    ActiveSpell, Combatant, Command, Companion, Encounter, Enemy, GameState, Intent, Loot, LootItem,
    Remains, RestPlan, RestProposal, _combine, _required,
)
from app.game.wards import WardsMixin
from app.game.wearing import Source, WearingMixin
from app.rules import items
from app.rules.character import HARM, Character, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage, D20Result, DiceError, RandomSource, RollResult, roll_d20, roll_dice
from app.rules.monsters import ALL_MONSTERS
from app.rules.spell_effects import EFFECTS
from app.rules.spells import SPELLS, SUMMONING_SPELLS, Spell


class TurnContext(
    DmActionsMixin, MagicMixin, WardsMixin, AfflictionsMixin, EnemyMagicMixin, WearingMixin,
    CursesMixin, AilmentsMixin,
):
    """A scratch copy of the game for one turn. Nothing is saved until commit."""

    def __init__(self, state: GameState, actor_id: str, rng: RandomSource | None = None):
        self.state = state.model_copy(deep=True)
        if actor_id not in self.state.characters:
            raise RuleError("Unknown acting character")
        self.actor_id = actor_id
        self.rng = rng
        self.log: list[str] = []
        # One tag per log line, from the party's side: "passed", "failed" or "" (no roll
        # settled there). The story uses it to colour dice lines.
        self.outcomes: list[str] = []
        self.action_used = False
        self._enemies_acted: set[str] = set()
        self._healed_by_dm: set[str] = set()
        self._grants = 0
        self._gold_changed: set[str] = set()
        self._used: dict[str, int] = {}  # per-turn budgets for DM effects
        # Set when the DM starts a turn with no fight under way: any fight it begins
        # must roll initiative before anyone attacks.
        self.attacks_locked = False
        # Set when the player is looting in their own words: the story may then move
        # things out of the loot pile but may not invent finds.
        self.loot_only = False
        # Set for purchases, sales and rewards: what changes hands then is not loot.
        self.shopping = False
        # A person is running the game: the limits that restrain the AI do not apply.
        self.human_dm = False
        # Words for things only a player has claimed are there (singular, lower case).
        self.imagined: set[str] = set()

    def _spend_budget(self, key: str, limit: int, message: str) -> None:
        if self._used.get(key, 0) >= limit:
            raise RuleError(message)
        self._used[key] = self._used.get(key, 0) + 1

    def _require_initiative(self) -> None:
        if self.attacks_locked:
            raise RuleError("Initiative has not been rolled; the fight starts after this turn")

    def atomically(self, operation: Callable[[], str]) -> str:
        """Run an operation, restoring the scratch state if any part of it fails."""
        saved = (
            self.state.model_copy(deep=True), list(self.log), list(self.outcomes),
            self.action_used,
            set(self._enemies_acted), set(self._healed_by_dm), self._grants,
            set(self._gold_changed), dict(self._used),
        )
        try:
            return operation()
        except Exception:
            (self.state, self.log, self.outcomes, self.action_used, self._enemies_acted,
             self._healed_by_dm, self._grants, self._gold_changed, self._used) = saved
            raise

    # --- lookups ----------------------------------------------------------

    @property
    def actor(self) -> Character:
        return self.state.characters[self.actor_id]

    def character(self, ref: str) -> Character:
        if ref in self.state.characters:
            return self.state.characters[ref]
        for character in self.state.characters.values():
            if character.name.lower() == ref.strip().lower():
                return character
        raise RuleError(f"No character {ref!r} in this party")

    def enemy(self, ref: str) -> Enemy:
        wanted = ref.strip().lower()
        enemies = self.state.encounter.enemies
        # An id is exact; a name falls back to the first one still standing.
        matches = [e for e in enemies if e.id.lower() == wanted] or sorted(
            (e for e in enemies if e.name.lower() == wanted), key=lambda e: e.hp <= 0
        )
        if not matches:
            raise RuleError(f"No enemy {ref!r} in the encounter")
        if matches[0].hp <= 0:
            raise RuleError(f"{matches[0].name} is already defeated")
        return matches[0]

    def die(self, sides: int) -> int:
        """Pick a number from 1 to sides; a single option needs no roll."""
        return self._roll(f"1d{sides}").total if sides > 1 else 1

    def hold_enemies(self, enemy_ids: list[str]) -> None:
        """Stop these enemies from attacking (again) this turn."""
        self._enemies_acted.update(enemy_ids)

    def end_encounter(self, message: str) -> None:
        encounter = self.state.encounter
        encounter.enemies, encounter.order = [], []
        encounter.current = encounter.round = 0
        encounter.bonus_used, encounter.extra_actions = False, 0
        encounter.bonus_spell, encounter.reacted = False, []
        self.record(message)
        self.end_lasting("minutes")
        self.loosen()
        self.turn_or_shake_off()
        self.end_afflictions("fight")
        for character in self.state.characters.values():  # rage ends with the fight
            self.stand_up(character)
            character.effects = {
                k: v for k, v in character.effects.items() if k in ("inspired", "aided", "strength", *HARM)
            }
        self.dismiss_companions("conjured")  # the conjuring does not outlast the fight
        for companion in self.state.companions:
            companion.command = None

    def dismiss_companions(self, *kinds: str) -> None:
        gone = [c for c in self.state.companions if c.kind in kinds]
        if gone:
            self.state.companions = [c for c in self.state.companions if c not in gone]
            self.record(f"{', '.join(c.name for c in gone)} vanishes")

    def hurt_companion(
        self, companion: Companion, parts: list[tuple[int, str]]
    ) -> str:
        """Apply damage of one or more types; at 0 HP the companion is gone."""
        monster, total = ALL_MONSTERS[companion.monster], 0
        for amount, damage_type in parts:
            defence = monster.defence(damage_type, False) if damage_type else None
            if defence:
                amount = {"immune": 0, "resistant": amount // 2,
                          "vulnerable": amount * 2}[defence]
            total += amount
        companion.hp = max(0, companion.hp - total)
        if companion.hp:
            return (
                f"{companion.name} takes {total} damage "
                f"({companion.hp}/{companion.max_hp} HP)"
            )
        self.state.companions = [c for c in self.state.companions if c.id != companion.id]
        return f"{companion.name} takes {total} damage and is gone"

    def companion_attack(self, companion: Companion, enemy: Enemy) -> None:
        for attack in ALL_MONSTERS[companion.monster].attacks:
            if enemy.hp <= 0:
                break
            mode = _combine("advantage" if enemy.prone else "none", self.attack_mode(enemy.id))
            hit, critical, roll_text = self.aim_at(enemy, attack.to_hit, mode)
            prefix = f"{companion.name} attacks {enemy.name} ({attack.name}): {roll_text}"
            if not hit:
                self.record(f"{prefix}, miss", FAILED)
                continue
            outcomes = [
                self._hurt_enemy(
                    enemy, self._damage_roll([dice], critical), damage_type, critical=critical
                )
                for dice, damage_type in attack.damage if enemy.hp > 0
            ]
            self.record(f"{prefix}, hit. {'. '.join(outcomes)}", PASSED)

    def enemy_turn(self, enemy_id: str, character_id: str) -> None:
        """A monster's turn: it gets to its feet and attacks."""
        enemy = self.enemy(enemy_id)
        self.loosen()
        if self.under(enemy.id, "loses_turn"):
            tags = [e.tag for _, e in self.spells_on(enemy.id) if e.loses_turn]
            self.record(f"{enemy.name} is {tags[0]} and does nothing")
            return
        enemy.prone = False
        self._enemies_acted.discard(enemy_id)
        if enemy.turned:
            enemy.turned = False
            self.record(f"{enemy.name} cowers, turned, and does nothing")
            return
        for active, effect in self.spells_on(enemy.id):
            if effect.start_save and not self._resists(enemy, effect, active.dc):
                why = "retches" if effect.condition == "poisoned" else "falters under the curse"
                self.record(f"{enemy.name} {why} and does nothing")
                return
        self.enemy_attack(enemy_id, self.prey_of(enemy) or character_id)

    def end_if_won(self) -> None:
        if self.state.encounter.enemies and not self.living_enemies():
            self.end_encounter("No enemy is left standing; the encounter is over")

    def living_enemies(self) -> list[Enemy]:
        return [e for e in self.state.encounter.enemies if e.hp > 0]

    def record(self, message: str, outcome: str = "") -> str:
        """Add a line to the dice log; outcome is PASSED or FAILED when a roll settled it."""
        self.log.append(message)
        self.outcomes.append(outcome)
        return message

    def record_death_save(self, character: Character) -> str:
        failures = character.death_failures
        bonus = sum(amount for amount, _ in self._extras(character.id, "save", "death"))
        hopeful = any("death" in e.advantage_on for _, e in self.spells_on(character.id))
        message = character.death_save(self.rng, bonus, "advantage" if hopeful else "none")
        return self.record(message, FAILED if character.death_failures > failures else PASSED)

    # --- player actions ---------------------------------------------------

    def _use_action(self) -> None:
        actor = self.actor
        if actor.status != "ok":
            raise RuleError(f"{actor.name} is {actor.status} and cannot act")
        if INCAPACITATING & set(actor.conditions):
            raise RuleError(f"{actor.name} is incapacitated")
        if self.action_used:
            raise RuleError("The acting character has already used their action this turn")

    def resolve_intent(self, intent: Intent) -> None:
        actor = self.actor
        stuck = INCAPACITATING & set(actor.conditions)
        if (
            stuck and actor.status == "ok" and self.living_enemies()
            and intent.type not in ("pass", "death_save")
        ):
            raise RuleError(f"{actor.name} is {min(stuck)} and can only hold back")
        if actor.status == "ok" and self.berserk_with(actor) and intent.type in (
            "check", "escape", "wake", "stanch"
        ):
            self.act_freely()
        if intent.type == "death_save":
            self.record_death_save(actor)
            self.action_used = True
        elif actor.status != "ok":
            hint = " Make a death saving throw." if actor.status == "dying" else ""
            raise RuleError(f"{actor.name} is {actor.status} and cannot act.{hint}")
        elif intent.type == "pass":
            self.record(f"{actor.name} holds back")
            self.action_used = True
        elif intent.type == "check" and intent.group:
            self._use_action()
            self.party_check(
                _required(intent.skill, "skill or ability"), GROUP_DC, save=intent.save
            )
            self.action_used = True
        elif intent.type == "check":
            self._use_action()
            hindered = HINDERS_CHECKS & set(actor.conditions) and not intent.save
            result = self.check(
                actor, _required(intent.skill, "skill or ability"),
                "disadvantage" if hindered else "none", save=intent.save,
            )
            kind = "saving throw" if intent.save else "check"
            self.record(f"{actor.name} {intent.skill} {kind}: {result.breakdown}")
            self.action_used = True
        elif intent.type == "attack":
            self.attack(
                _required(intent.target_id, "target"), intent.item, smite=intent.smite,
                charges=intent.charges,
            )
        elif intent.type == "cast":
            self.cast(
                _required(intent.spell, "spell"), intent.slot_level, intent.target_id,
                intent.choice or "",
            )
        elif intent.type == "escape":
            self.break_free()
        elif intent.type == "stanch":
            self.stanch(self.character(intent.target_id or actor.id))
        elif intent.type == "wake":
            self.wake_ally(_required(intent.target_id, "target"))
        elif intent.type == "use_item":
            self.use_item(
                _required(intent.item, "item"), intent.target_id, intent.spell, intent.charges,
                choice=intent.choice or "",
            )

    def flurry(self, target_id: str) -> None:
        """Two unarmed strikes made as a bonus action; the action is still to come."""
        used = self.action_used
        self.action_used = False
        self.attack(target_id, UNARMED, strikes_only=2)
        self.action_used = used

    def attack(
        self, target_id: str, item_ref: str | None, advantage: Advantage = "none",
        smite: int = 0, strikes_only: int = 0, charges: int = 0,
    ) -> str:
        self._use_action()
        self._require_initiative()
        actor = self.actor
        if smite and (actor.class_name != "paladin" or actor.level < 2):
            raise RuleError(f"{actor.name} cannot smite")
        if smite and not actor.spell_slots.get(str(smite), None):
            raise RuleError(f"No level {smite} spell slot to smite with")
        target = self.enemy(target_id)
        weapon = None
        if item_ref and item_ref.strip().lower() != UNARMED:
            weapon = actor.find_item(item_ref)
            if weapon.item_type != "weapon":
                raise RuleError(f"{weapon.name} is not a weapon")
        elif not item_ref:
            weapon = self.berserk_with(actor) or next(
                (i for i in actor.items if i.item_type == "weapon"), None)
        self.act_freely(weapon)
        self.check_strike(weapon, charges)
        power = self.weapon_power(weapon)

        props = weapon.properties if weapon else {}
        # A weapon the data does not know deals untyped damage.
        harm = power.blade or items.damage_type(
            str(props.get("weapon", weapon.name)).replace("_", " ")
        ) if weapon else "bludgeoning"
        claws = weapon is None and actor.worn.claws  # of a Demon Armor
        if claws:
            harm = "slashing"
        monk = actor.class_name == "monk"
        name = weapon.name if weapon else "Unarmed strike"
        ability = "finesse" if power.finesse else props.get("ability", "str")
        agile = ability in ("finesse", "dex")
        if ability == "finesse" or (monk and weapon is None):
            ability = "dex" if actor.modifier("dex") >= actor.modifier("str") else "str"
        dice = props.get("damage", "1d6") if weapon else (
            "1d8" if claws else "1d6" if monk else "1")
        modifier = actor.modifier(ability)
        proficient = weapon is None or actor.is_proficient(weapon, power)
        to_hit = modifier + power.bonus + claws + (actor.proficiency_bonus if proficient else 0)
        mastery = props.get("mastery") if props.get("weapon") in actor.masteries else None
        subclass = actor.subclass_rules
        crit_range = subclass.crit_range if subclass else 20
        bonus = (subclass.damage_bonus if subclass else 0) + power.bonus + 2 * power.archer + claws
        # Finesse weapons and fists are melee whichever ability is used.
        ranged = props.get("ability") == "dex"
        if weapon:
            bonus += self.weapon_bonus(actor)
        magical = claws or bool(weapon and (weapon.gear.magic or self.weapon_bonus(actor)))
        if "raging" in actor.effects and ability == "str" and not ranged:
            bonus += 2

        # Each entry says whether that strike adds the ability modifier.
        strikes = [True]
        if actor.rules.extra_attack and actor.level >= 5:
            strikes.append(True)
        if monk and weapon is None:
            strikes.append(True)
        if mastery == "nick":
            strikes.append(False)
        strikes += [True] * sum(e.extra_strikes for _, e in self.spells_on(actor.id))
        if strikes_only:
            strikes = [True] * strikes_only
        else:
            self.carry_marks(target)

        messages = []
        sneaked = cleaved = False
        savage = actor.feat == "savage_attacker" and weapon is not None
        for full in strikes:
            if target.hp <= 0:
                break
            vexed = actor.id in target.vexed_by
            mode = _combine(
                advantage, "advantage" if vexed or target.prone else "none",
                "disadvantage" if HINDERS_ATTACKS & set(actor.conditions) else "none",
                self.attack_mode(target.id, actor), self.cursed_aim(target, weapon),
            )
            if vexed:
                target.vexed_by = [i for i in target.vexed_by if i != actor.id]
            inspired = actor.take_inspiration(self.rng)
            hit, critical, roll_text = self.aim_at(
                target, to_hit + inspired, mode, crit_range,
                roller=actor.id, weapon=weapon is not None,
            )
            # Struck up close, a held or sleeping creature cannot turn the blow aside.
            critical = critical or hit and not ranged and self.under(target.id, "helpless")
            if inspired:
                self.record(f"{actor.name}'s inspiration adds {inspired} to the attack")
            prefix = f"{actor.name} attacks {target.name} with {name}: {roll_text}"
            self.reveal(actor)
            self.spend(actor, "aims", "turns_away")
            if not hit:
                if mastery == "graze" and modifier > 0:
                    grazed = self._hurt_enemy(target, modifier, harm)
                    messages.append(self.record(f"{prefix}, miss, but it grazes. {grazed}", FAILED))
                else:
                    messages.append(self.record(f"{prefix}, miss", FAILED))
                continue
            rolled = self._damage_roll([dice], critical)
            if savage:  # once per turn, on the first hit
                savage = False
                again = self._damage_roll([dice], critical)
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
            if actor.class_name == "rogue" and agile and distracted and not sneaked:
                rolled += self._damage_roll([f"{(actor.level + 1) // 2}d6"], critical)
                sneaked = True
            added = modifier if full else min(modifier, 0)
            damage = max(0, added + bonus + rolled)
            if ability == "str" and self.under(actor.id, "enfeebled"):
                damage //= 2
            messages.append(self.record(
                f"{prefix}, {'critical hit' if critical else 'hit'}. "
                f"{self._hurt_enemy(target, damage, harm, magical, critical)}", PASSED,
            ))
            if weapon:
                messages += self.gear_damage(target, weapon, power, critical, harm)
                if charges and target.hp > 0:
                    messages += self.spend_on_hit(target, weapon, charges, critical)
                    charges = 0
            messages += self.extra_damage(target, critical, harm)
            if smite and target.hp > 0:  # spent on the first hit that leaves a target
                actor.spend_slot(smite)
                holy = self._damage_roll([f"{1 + smite}d8"], critical)
                messages.append(self.record(
                    "Divine Smite flares: "
                    f"{self._hurt_enemy(target, holy, 'radiant', magical=True, critical=critical)}"
                ))
                smite = 0
            if mastery == "cleave" and not cleaved:
                cleaved = True
                other = next((e for e in self.living_enemies() if e.id != target.id), None)
                if other:
                    messages.append(
                        self._cleave(other, to_hit, dice, bonus, crit_range, harm, magical)
                    )
            if target.hp > 0 and mastery:
                effect = self._apply_mastery(mastery, target, modifier)
                if effect:
                    messages.append(self.record(effect))
        self.action_used = True
        return " ".join(messages)

    def _cleave(
        self, target: Enemy, to_hit: int, dice: str, bonus: int, crit_range: int,
        harm: str | None, magical: bool,
    ) -> str:
        hit, critical, roll_text = self.aim_at(
            target, to_hit, self.attack_mode(target.id), crit_range,
            roller=self.actor_id, weapon=True,
        )
        critical = critical or hit and self.under(target.id, "helpless")
        if not hit:
            return self.record(
                f"The swing cleaves toward {target.name}: {roll_text}, miss", FAILED
            )
        damage = max(0, bonus + self._damage_roll([dice], critical))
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

    def cast(
        self, spell_key: str, slot_level: int, target_id: str | None, choice: str = ""
    ) -> str:
        self._use_action()
        self.act_freely()
        actor = self.actor
        spell = SPELLS.get(spell_key)
        from_feat = spell_key in actor.feat_spells
        if spell is None or (spell_key not in actor.spells and not from_feat):
            raise RuleError(f"{actor.name} does not know the spell {spell_key!r}")
        if spell_key in SUMMONING_SPELLS:
            raise RuleError(f"Cast {spell.name} from the Companions panel")
        if spell.reaction:
            raise RuleError(
                f"{spell.name} is a reaction: switch it on under Spells on your sheet, and "
                "it is cast when it stops a hit"
            )
        # In a fight some spells take the bonus action, and then only a cantrip may follow.
        encounter, lasting = self.state.encounter, EFFECTS.get(spell_key)
        quick = bool(lasting and lasting.bonus_action and self.living_enemies())
        if quick and encounter.bonus_used:
            raise RuleError("You have already used your bonus action this turn")
        if encounter.bonus_spell and spell.level:
            raise RuleError("After a bonus-action spell only a cantrip can be cast this turn")
        # Asking for no particular slot uses the feat's free casting if it is left.
        free = from_feat and spell.level > 0 and slot_level == 0 and not actor.feat_cast_used
        if spell.level == 0:
            slot_level = 0
        elif free:
            slot_level = spell.level
        elif slot_level < spell.level:
            # Use the lowest slot that can hold the spell (pact slots are higher).
            slot_level = actor.lowest_slot(spell.level) or spell.level
        slot_text = f" (level {slot_level} slot)" if spell.level else ""
        if free:
            slot_text = " (Magic Initiate, no slot)"

        def pay() -> None:
            if free:
                actor.feat_cast_used = True
            elif spell.level:
                actor.spend_slot(slot_level)
            if quick:
                encounter.bonus_used = encounter.bonus_spell = True
            self._show_hand(spell, choice)

        ability = actor.feat_ability if from_feat else actor.rules.caster_ability
        return self._work(spell, Source(
            level=slot_level, text=slot_text, modifier=actor.modifier(ability),
            dc=actor.spell_dc(ability), to_hit=actor.spell_attack(ability), pay=pay,
            choice=choice,
        ), target_id)

    def _show_hand(self, spell: Spell, choice: str = "") -> None:
        """Casting ends invisibility, and harmful spells end Sanctuary."""
        self.reveal(self.actor)
        chosen = choose(spell.key, choice)[1]
        harmful = chosen.aim == "enemy" if chosen else spell.kind in ("attack", "save", "auto")
        if harmful and self.living_enemies():
            self.spend(self.actor, "turns_away")

    def _work(self, spell: Spell, source: Source, target_id: str | None) -> str:
        """What a spell does once it is known where its power comes from."""
        actor, lasting = self.actor, EFFECTS.get(spell.key)
        pay, slot_text = source.pay, source.text
        if lasting:
            result = self._cast_lasting(spell, source, target_id)
            if result is not None:
                return result
        if spell.kind == "utility" or lasting:
            pay()
            self.action_used = True
            return self.record(
                f"{actor.name} casts {spell.name}{slot_text}; its effect plays out in the story"
            )

        if spell.kind in ("stabilize", "revive"):
            target = self.character(_required(target_id, "target"))
            wanted = "dying" if spell.kind == "stabilize" else "dead"
            if target.status != wanted:
                raise RuleError(f"{spell.name} works only on someone who is {wanted}")
            pay()
            if spell.kind == "stabilize":
                target.stabilize()
                outcome = f"{target.name} is stable"
            else:
                target.revive()
                outcome = f"{target.name} returns to life with 1 HP"
            self.action_used = True
            self.record(f"{actor.name} casts {spell.name}{slot_text}")
            return self.record(outcome)

        if spell.kind in ("attack", "save", "auto"):
            self._require_initiative()
        # Resolve targets before spending the slot so a bad target costs nothing.
        if spell.kind == "heal":
            if spell.area:
                targets = [c for c in self.state.characters.values() if c.status != "dead"]
            else:
                targets = [self.character(target_id) if target_id else actor]
            if targets[0].status == "dead":
                raise RuleError(f"{targets[0].name} is beyond this spell")
        elif spell.area:
            targets = self.living_enemies()
            if not targets:
                raise RuleError("There are no enemies to target")
        else:
            targets = [self.enemy(_required(target_id, "target"))]
        hidden = self.attack_mode("", actor)  # before the casting gives them away
        pay()

        subclass = actor.subclass_rules if source.own else None
        healing_bonus = subclass.healing_bonus if subclass else 0
        damage_bonus = subclass.spell_damage_bonus if subclass else 0
        notation = self._spell_dice(spell, source.level, actor.level)
        messages = [self.record(f"{actor.name} casts {spell.name}{slot_text}")]
        shared_damage = None
        for target in targets:
            if spell.kind == "heal":
                extra = (source.modifier if spell.add_ability_modifier else 0) + healing_bonus
                amount = max(0, self.healing(target, self._roll(notation)) + extra)
                healed = target.heal_character(amount)
                messages.append(self.record(f"{target.name} regains {healed} HP"))
                self.close_wounds(target)
            elif spell.key == "magic_missile" and (
                self.under(target.id, "reaction") or self.enemy_shields(target)
            ):
                messages.append(self.record(
                    f"The shield stops every dart at {target.name}", FAILED
                ))
            elif spell.kind == "auto":
                total = self._roll(notation).total + damage_bonus
                messages.append(self.record(
                    self._hurt_enemy(target, total, spell.damage_type, magical=True)
                ))
                messages += self.extra_damage(target, False, weapon=False, struck=False)
            elif spell.kind == "attack":
                mode = _combine(
                    "advantage" if target.prone else "none", hidden, self.attack_mode(target.id),
                    self.cursed_aim(target),
                )
                hit, critical, roll_text = self.aim_at(
                    target, source.to_hit, mode, roller=actor.id
                )
                self.spend(actor, "aims")
                if not hit:
                    messages.append(self.record(f"{roll_text}, misses {target.name}", FAILED))
                    continue
                damage = self._damage_roll([notation], critical) + damage_bonus
                harmed = self._hurt_enemy(
                    target, damage, spell.damage_type, magical=True, critical=critical
                )
                messages.append(self.record(f"{roll_text}, hits. {harmed}", PASSED))
                messages += self.extra_damage(target, critical, weapon=False)
            else:
                dc = source.dc
                saved, total, note = self.enemy_save(target, spell.save_ability, dc)
                if shared_damage is None:
                    shared_damage = self._roll(notation).total + damage_bonus
                damage = shared_damage
                if saved:
                    damage = shared_damage // 2 if spell.half_on_save else 0
                harmed = self._hurt_enemy(target, damage, spell.damage_type, magical=True)
                messages.append(self.record(
                    f"{target.name} {spell.save_ability} save {total} vs DC {dc}: "
                    f"{'success' if saved else 'failure'}{note}. {harmed}",
                    FAILED if saved else PASSED,
                ))
                if damage:
                    messages += self.extra_damage(target, False, weapon=False, struck=False)
        self.action_used = True
        return ". ".join(messages)

    # --- dice helpers -----------------------------------------------------

    def _roll(self, notation: str) -> RollResult:
        return roll_dice(notation, self.rng)

    roll = _roll  # for the modules around the engine

    def _bounded_roll(self, notation: str) -> RollResult:
        """Roll notation that came from a model or a player-edited item."""
        try:
            result = self._roll(notation)
        except DiceError as exc:
            raise RuleError(str(exc)) from exc
        ceiling = abs(result.modifier) + sum(
            len(t.rolls) * int(t.term.split("d")[1]) for t in result.terms if t.sign > 0
        )
        if ceiling > MAX_EFFECT_ROLL and not self.human_dm:
            raise RuleError(f"Effect is too large (maximum possible {MAX_EFFECT_ROLL})")
        return result

    def _to_hit(
        self, bonus: int, advantage: Advantage, roller: str, weapon: bool = False
    ) -> D20Result:
        return self._with_spells(
            roll_d20(bonus, advantage, self.rng), roller, "weapon" if weapon else "attack"
        )

    def _attack_roll(
        self, bonus: int, armor_class: int, advantage: Advantage, crit_range: int = 20,
        roller: str = "", weapon: bool = False,
    ) -> tuple[bool, bool, str]:
        roll = self._to_hit(bonus, advantage, roller, weapon)
        critical = roll.natural >= crit_range
        hit = critical or (roll.natural != 1 and roll.total >= armor_class)
        return hit, critical, f"{roll.breakdown} vs AC {armor_class}"

    def _damage_roll(self, notations: list[str], critical: bool) -> int:
        total = 0
        for notation in notations:
            result = self._bounded_roll(notation)
            total += result.total
            if critical:  # roll the dice, not the flat modifier, a second time
                total += sum(self._roll(t.term).total for t in result.terms)
        return total

    @staticmethod
    def _spell_dice(spell: Spell, slot_level: int, caster_level: int) -> str:
        if spell.level == 0:
            count, sides = spell.dice.split("d")
            return f"{int(count) * (2 if caster_level >= 5 else 1)}d{sides}"
        extra = max(0, slot_level - spell.level) if spell.per_extra_slot else 0
        return "+".join([spell.dice, *[spell.per_extra_slot] * extra])

    def _hurt_enemy(
        self, enemy: Enemy, amount: int, damage_type: str | None = None, magical: bool = False,
        critical: bool = False,
    ) -> str:
        standing = enemy.hp > 0
        defence = None
        if damage_type and amount:
            defence = MONSTERS[enemy.monster].defence(damage_type, magical)
        note = ""
        if defence:
            amount = {"immune": 0, "resistant": amount // 2, "vulnerable": amount * 2}[defence]
            note = f" ({defence} to {damage_type})"
        if amount and damage_type in MONSTERS[enemy.monster].traits.regeneration_stopped_by:
            enemy.seared = True
        left = max(0, enemy.hp - amount)
        if standing and not left:
            clings = self.clings_on(enemy, amount, damage_type, critical)
            left, note = (1, note + clings) if clings else (0, note)
        enemy.hp = left
        state = "is defeated" if enemy.hp == 0 else f"has {enemy.hp}/{enemy.max_hp} HP"
        message = f"{enemy.name} takes {amount} damage{note} and {state}"
        if amount and enemy.hp:
            message += self.wake(enemy) + self.shake_caster(enemy, amount)
        if standing and enemy.hp == 0:
            self.forget(enemy)
            self.loosen()
            message += f"{self.stop_casters()}. {self.award_xp([enemy])}"
            self.state.loot.remains = [
                *self.state.loot.remains, Remains(monster=enemy.monster, name=enemy.name)
            ][-MAX_LISTED_ENEMIES:]
        return message

    def award_xp(self, overcome: list[Enemy]) -> str:
        """Share the experience for these monsters equally among the living party."""
        party = [c for c in self.state.characters.values() if c.status != "dead"]
        if not party:
            return "No one is left to learn from it"
        share = sum(MONSTERS[e.monster].xp for e in overcome) // len(party)
        for character in party:
            character.xp += share
        return f"Each party member gains {share} XP"
