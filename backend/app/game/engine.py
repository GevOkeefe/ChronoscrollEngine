"""Deterministic resolution of everything that changes the game during a turn.

Both the player's declared intent and the DM model's tool calls go through
TurnContext, so the same rules and limits apply to each. All dice come from here.
"""

from collections.abc import Callable

from app.game.afflictions import AfflictionsMixin
from app.game.ailments import AilmentsMixin
from app.game.aloft import AloftMixin
from app.game.ambush import AmbushMixin
from app.game.archery import ArcheryMixin
from app.game.asking import AskerMixin
from app.game.beast import BeastMixin
from app.game.calling import CallingMixin
from app.game.calming import CalmingMixin
from app.game.curses import CursesMixin
from app.game.deeds import DeedsMixin
from app.game.dm_actions import DmActionsMixin
from app.game.enemy_magic import EnemyMagicMixin
from app.game.magic import MagicMixin, choose
from app.game.state import (  # noqa: F401 (re-exported: callers import these from here)
    CLAIM_MEMORY, FAILED, GROUP_DC, HINDERS_ATTACKS, HINDERS_CHECKS, INCAPACITATING, LOOTING,
    MAX_EFFECT_ROLL, MAX_LISTED_ENEMIES, PASSED, SHOPPING, UNARMED,
    ActiveSpell, Combatant, Command, Companion, Encounter, Enemy, GameState, Intent, Loot, LootItem,
    Remains, RestPlan, RestProposal, _combine, _required,
)
from app.game.ferocity import FerocityMixin
from app.game.fields import FieldsMixin
from app.game.hiding import HidingMixin
from app.game.inspiration import InspirationMixin
from app.game.instants import InstantsMixin
from app.game.light import LightMixin, gloom
from app.game.lures import LuresMixin
from app.game.nightmares import NightmaresMixin
from app.game.open_turn import OpenTurnMixin
from app.game.openings import OpeningsMixin
from app.game.possession import PossessionMixin
from app.game.powers import PowersMixin
from app.game.readied import ReadiedMixin
from app.game.retorts import RetortsMixin
from app.game.rising import RisingMixin
from app.game.strikes import StrikesMixin
from app.game.sustained import Strike, SustainedMixin
from app.game.talents import TalentsMixin, points_of
from app.game.wandering import WanderingMixin
from app.game.wards import WardsMixin
from app.game.wearing import Source, WearingMixin
from app.rules.character import LASTING, Character, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import (
    Advantage, Again, D20Result, DiceError, RandomSource, RollResult, roll_d20, roll_dice,
)
from app.rules.features import DAILY
from app.rules.monsters import ALL_MONSTERS
from app.rules.resources import remaining, spend
from app.rules.spell_effects import EFFECTS, SUSTAINED
from app.rules.spells import SPELLS, SUMMONING_SPELLS, Spell


class Countered(Exception):
    """A creature stopped the spell. Raised once it is paid for, before it does anything."""


class TurnContext(
    DmActionsMixin, MagicMixin, WardsMixin, AfflictionsMixin, EnemyMagicMixin, WearingMixin,
    CursesMixin, AilmentsMixin, StrikesMixin, TalentsMixin, ArcheryMixin, PowersMixin,
    FerocityMixin, AmbushMixin, WanderingMixin, LuresMixin, RisingMixin, HidingMixin,
    PossessionMixin, LightMixin, CallingMixin, DeedsMixin, SustainedMixin, CalmingMixin,
    FieldsMixin, InstantsMixin, AloftMixin, BeastMixin, NightmaresMixin,
    AskerMixin, InspirationMixin, OpenTurnMixin, ReadiedMixin,
    OpeningsMixin, RetortsMixin,
):
    """A scratch copy of the game for one turn. Nothing is saved until commit."""

    def __init__(self, state: GameState, actor_id: str, rng: RandomSource | None = None):
        self.state = state.model_copy(deep=True)
        if actor_id not in self.state.characters:
            raise RuleError("Unknown acting character")
        self.actor_id = actor_id
        self.minutes = 0  # how long this takes in the story; a fight takes no time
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
        self.natural = 0  # the die of the party's last attack roll
        self.wounded = False  # a Sword of Wounding has left its wound for this turn
        self.heightened = ""  # the enemy whose next save a Heightened Spell makes harder
        # Words for things only a player has claimed are there (singular, lower case).
        self.imagined: set[str] = set()
        # For ambushes: the action and the recent story, whether the player went for a
        # creature, and whether the human DM wants those joining to lie in wait.
        self.lately = ""
        self.looks_for_trouble = False
        self.lying_in_wait = False
        self.met_by_chance = False  # the server has just brought creatures in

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
        encounter.begin_turn()
        encounter.reacted = []
        encounter.braved, encounter.surprised = [], []
        self.settle_spirits()
        self.record(message)
        self.end_lasting("minutes")
        self.loosen()
        self.turn_or_shake_off()
        self.end_afflictions("fight")
        self.exhaust_frenzied()
        for character in self.state.characters.values():  # rage ends with the fight
            self.stand_up(character)
            character.effects = {
                k: v for k, v in character.effects.items() if k in ("inspired", "aided", "strength", *LASTING)
            }
        # What was conjured or called does not outlast the fight.
        self.dismiss_companions("conjured", "summoned", "elemental")
        for companion in self.state.companions:
            companion.command = None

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
        return (
            f"{companion.name} takes {total} damage and is gone{self.lose_companion(companion)}")

    def companion_attack(self, companion: Companion, enemy: Enemy) -> None:
        for attack in ALL_MONSTERS[companion.monster].attacks:
            enemy.engaged = enemy.engaged or attack.melee
            self.drive_out()
            if enemy.hp <= 0 or companion.hp <= 0:
                break
            mode = _combine("advantage" if enemy.prone else "none", self.attack_mode(enemy.id))
            hit, critical, roll_text = self.aim_at(
                enemy, attack.to_hit, mode, melee=attack.melee)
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
            if attack.melee:
                self.contact(enemy, companion)

    def enemy_turn(self, enemy_id: str, character_id: str) -> None:
        """A monster's turn: it gets to its feet and attacks."""
        enemy = self.enemy(enemy_id)
        self.loosen()
        if enemy.stunned_by:
            self.record(f"{enemy.name} is stunned and does nothing")
            return
        if self.under(enemy.id, "loses_turn"):
            tags = [e.tag for _, e in self.spells_on(enemy.id) if e.loses_turn]
            if any(s.spell == "fear" for s, _ in self.spells_on(enemy.id)):
                self.as_it_leaves(enemy)
                enemy.engaged = False
                if enemy.hp <= 0:
                    return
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
        self.slip_away(enemy)

    def end_if_won(self) -> None:
        if self.state.encounter.enemies and not self.living_enemies():
            self.end_encounter("No enemy is left standing; the encounter is over")
        else:
            self.make_peace()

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
        message = character.death_save(
            self.rng, bonus, "advantage" if hopeful else "none",
            lambda roll: self.second_chance(
                character, roll, f"{character.name}'s death save", 10 - bonus),
        )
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
            and intent.type not in ("pass", "death_save", "end")
        ):
            raise RuleError(f"{actor.name} is {min(stuck)} and can only hold back")
        if actor.status == "ok" and self.berserk_with(actor) and intent.type in (
            "check", "escape", "wake", "stanch", "cut"
        ):
            self.act_freely()
        if intent.type == "end":
            self.action_used = True
        elif intent.type == "death_save":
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
            skill = _required(intent.skill, "skill or ability")
            # Whoever they meet decides whether the party was quiet enough.
            quiet = skill == "stealth" and not intent.save
            self.party_check(skill, None if quiet else GROUP_DC, save=intent.save)
            self.action_used = True
        elif intent.type == "check":
            self._use_action()
            hindered = not intent.save and (
                HINDERS_CHECKS & set(actor.conditions)
                or intent.skill == "perception" and gloom(self.state))
            result = self.check(
                actor, _required(intent.skill, "skill or ability"),
                "disadvantage" if hindered else "none", save=intent.save,
            )
            kind = "saving throw" if intent.save else "check"
            self.record(f"{actor.name} {intent.skill} {kind}: {result.breakdown}")
            if not intent.save:
                self.heed(actor, intent.skill, result.total)
            self.action_used = True
        elif intent.type == "attack":
            self.attack(
                _required(intent.target_id, "target"), intent.item, smite=intent.smite,
                charges=intent.charges, reckless=intent.reckless, stunning=intent.stunning,
                arrow=intent.arrow or "",
            )
        elif intent.type == "cast":
            self.cast(
                _required(intent.spell, "spell"), intent.slot_level, intent.target_id,
                intent.choice or "", intent.metamagic or "", intent.second_target_id or "",
            )
        elif intent.type == "again":
            self.strike_again(_required(intent.spell, "spell"), intent.target_id)
        elif intent.type == "ready":
            self.hold_ready(
                intent.trigger or "", intent.second_target_id or "", intent.item or "",
                intent.spell or "", intent.slot_level)
        elif intent.type == "change":
            self.change_form()
        elif intent.type == "escape":
            self.break_free()
        elif intent.type == "stanch":
            self.stanch(self.character(intent.target_id or actor.id))
        elif intent.type == "cut":
            self.cut_web(self.character(intent.target_id or actor.id), intent.item, intent.spell)
        elif intent.type == "wake":
            self.wake_ally(_required(intent.target_id, "target"))
        elif intent.type == "use_item":
            self.use_item(
                _required(intent.item, "item"), intent.target_id, intent.spell, intent.charges,
                choice=intent.choice or "",
            )

    def cast(
        self, spell_key: str, slot_level: int, target_id: str | None, choice: str = "",
        metamagic: str = "", second_id: str = "",
    ) -> str:
        """Cast a spell the character knows. `metamagic`: one way to bend it, perhaps toward
        a second target."""
        self._use_action()
        self.act_freely()
        self.calm()
        actor = self.actor
        spell = SPELLS.get(spell_key)
        from_feat = spell_key in actor.feat_spells
        known = spell_key in actor.spells or from_feat
        # An invocation works without a slot, but only on the warlock.
        at_will = spell_key in actor.at_will and (not known or slot_level == 0) and (
            not target_id or self.character(target_id) is actor
        )
        # Others work once a day, with a slot.
        invocation = next((key for key, taught in DAILY.items() if taught == spell_key
                           and not known and actor.chose("invocations", key)), "")
        if invocation and not remaining(actor, invocation):
            raise RuleError(f"{actor.name} cannot cast {spell.name} again before a long rest")
        if spell is not None and spell_key in actor.at_will and not (known or at_will):
            raise RuleError(f"{actor.name} can cast {spell.name} only on themselves")
        if spell is None or not (known or at_will or invocation):
            raise RuleError(f"{actor.name} does not know the spell {spell_key!r}")
        if spell_key in SUMMONING_SPELLS:
            raise RuleError(f"Cast {spell.name} from the Companions panel")
        if spell.reaction:
            raise RuleError(
                f"{spell.name} is a reaction: it is cast when its moment comes, as you choose "
                "under Reactions on your sheet"
            )
        # In a fight some spells take the bonus action, and then only a cantrip may follow.
        encounter = self.state.encounter
        quick = metamagic == "quickened" or spell.bonus_action and bool(self.living_enemies())
        if quick and encounter.bonus_used:
            raise RuleError("You have already used your bonus action this turn")
        if quick and encounter.big_spell:
            raise RuleError("After a spell with your action no bonus-action spell is possible")
        if encounter.bonus_spell and spell.level:
            raise RuleError("After a bonus-action spell only a cantrip can be cast this turn")
        # Asking for no particular slot uses the feat's free casting if it is left.
        free = from_feat and spell.level > 0 and slot_level == 0 and not (
            actor.feat_cast_used or at_will)
        if spell.level == 0:
            slot_level = 0
        elif free or at_will:
            slot_level = spell.level
        elif slot_level < spell.level:
            # Use the lowest slot that can hold the spell (pact slots are higher).
            slot_level = actor.lowest_slot(spell.level) or spell.level
        slot_text = f" (level {slot_level} slot)" if spell.level else ""
        if free:
            slot_text = " (Magic Initiate, no slot)"
        elif at_will:
            slot_text = " (at will)"
        points, other = self.twist(
            spell, metamagic, slot_level, target_id, second_id, choice
        ) if metamagic else (0, "")

        seen = not self.unseen(actor)  # before the casting gives them away

        def pay() -> None:
            if free:
                actor.feat_cast_used = True
            elif spell.level and not at_will:
                actor.spend_slot(slot_level)
            if invocation:
                spend(actor, invocation)
            if metamagic:
                spend(actor, "sorcery", points)
                self.record(f"{metamagic.capitalize()} Spell ({points_of(points)})")
                self.heightened = other if metamagic == "heightened" else ""
            if quick:
                encounter.bonus_used = encounter.bonus_spell = True
            elif spell.level:
                encounter.big_spell = bool(self.living_enemies())
            self._show_hand(spell, choice)
            if self.counters(spell, slot_text, seen):
                raise Countered

        ability = actor.feat_ability if from_feat else actor.rules.caster_ability
        return self._work(spell, Source(
            level=slot_level, text=slot_text, modifier=actor.modifier(ability),
            dc=actor.spell_dc(ability), to_hit=actor.spell_attack(ability), pay=pay,
            choice=choice, second=other if metamagic == "twinned" else "",
            again=Again(max(1, actor.modifier("cha"))) if metamagic == "empowered" else None,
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
        standing, start = [e.id for e in self.living_enemies()], len(self.log)
        try:
            told = self._play_out(spell, source, target_id)
        except Countered:
            self.action_used = True
            told = ". ".join(self.log[start:])
        self.heightened = ""
        self.drive_out()
        self.point_out()
        return ". ".join([told, *self.reap(standing)])

    def _play_out(self, spell: Spell, source: Source, target_id: str | None) -> str:
        actor, lasting = self.actor, EFFECTS.get(spell.key)
        sustained = SUSTAINED.get(spell.key)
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
                self.settle_spirits()
                outcome = f"{target.name} returns to life with 1 HP"
            self.action_used = True
            self.record(f"{actor.name} casts {spell.name}{slot_text}")
            return self.record(outcome)

        healing_bonus = damage_bonus = 0
        if source.own:
            healing_bonus = actor.subclass_bonus("healing_bonus")
            damage_bonus = actor.subclass_bonus("spell_damage_bonus")
            if actor.has("disciple") and spell.level:
                healing_bonus += 2 + source.level
            if spell.key == "eldritch_blast" and actor.chose("invocations", "agonizing_blast"):
                beams = 2 if actor.level >= 5 else 1  # rolled as one attack
                damage_bonus += beams * max(0, actor.modifier("cha"))
        if spell.add_ability_modifier:
            healing_bonus += source.modifier
            damage_bonus += source.modifier
        notation = self._spell_dice(spell, source.level, actor.level)
        if sustained and sustained.waits:
            return self.cast_waiting(spell, source, notation, damage_bonus)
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
            targets = self.crowd()
            if not targets:
                raise RuleError("There are no enemies in sight to target" if not self.foes() else
                                "That would only catch a friend with a ghost inside")
        else:
            targets = [self.foe(_required(target_id, "target"))]
        if source.second:
            targets.append(
                self.character(source.second) if spell.kind == "heal"
                else self.foe(source.second)
            )
        hidden = self.attack_mode("", actor)  # before the casting gives them away
        pay()

        messages = [self.record(f"{actor.name} casts {spell.name}{slot_text}")]
        if spell.kind == "heal":
            for target in targets:
                amount = self.healing(target, self._roll(notation)) + healing_bonus
                healed = target.heal_character(max(0, amount))
                messages.append(self.record(f"{target.name} regains {healed} HP"))
                self.close_wounds(target)
        else:
            if sustained:
                self.drop_concentration(sustained.concentration)
                targets = self.beside(targets[0], sustained.count)
            before = targets[0].hp
            messages += self.let_loose(Strike(
                spell, spell.kind, notation, source.dc, source.to_hit, damage_bonus,
                source.again, touch=bool(sustained and sustained.touch),
                drains=bool(sustained and sustained.drains),
            ), targets, hidden)
            missed = spell.kind == "attack" and targets[0].hp == before
            if sustained and not (sustained.bound and missed):
                self.keep_up(spell, source, notation, damage_bonus, targets[0])
        self.action_used = True
        return ". ".join(messages)

    # --- dice helpers -----------------------------------------------------

    def _roll(self, notation: str, again: Again | None = None) -> RollResult:
        return roll_dice(notation, self.rng, again)

    roll = _roll  # for the modules around the engine

    def _bounded_roll(self, notation: str, again: Again | None = None) -> RollResult:
        """Roll notation that came from a model or a player-edited item."""
        try:
            result = self._roll(notation, again)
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
        roller: str = "", weapon: bool = False, what: str = "",
    ) -> tuple[bool, bool, str]:
        """`what` names the attack for a player who may roll again."""
        roll = self._to_hit(bonus, advantage, roller, weapon)
        if what and roller in self.state.characters and (
            roll.natural == 1 or roll.natural < crit_range and roll.total < armor_class
        ):
            roll = self.second_chance(
                self.state.characters[roller], roll, what, armor_class, failed=True)
        critical = roll.natural >= crit_range
        hit = critical or (roll.natural != 1 and roll.total >= armor_class)
        return hit, critical, f"{roll.breakdown} vs AC {armor_class}"

    def _damage_roll(
        self, notations: list[str], critical: bool, again: Again | None = None
    ) -> int:
        total = 0
        for notation in notations:
            result = self._bounded_roll(notation, again)
            total += result.total
            if critical:  # roll the dice, not the flat modifier, a second time
                total += sum(self._roll(t.term, again).total for t in result.terms)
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
        if host := self.host(enemy):
            return self.hurt_host(host, amount, damage_type, magical)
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
            message += self.fallen(enemy)
        return message + self.split(enemy, damage_type)

    def fallen(self, enemy: Enemy) -> str:
        """What follows a creature's last breath: to be added to the line that tells of it."""
        self.forget(enemy)
        self.loosen()
        if MONSTERS[enemy.monster].haunts:
            self.state.encounter.haunted = 0
        told = self.change_back(enemy)
        told += self.stop_casters()
        if gained := self.award_xp([enemy]):
            told += f". {gained}"
        self.state.loot.remains = [
            *self.state.loot.remains, Remains(monster=enemy.monster, name=enemy.name)
        ][-MAX_LISTED_ENEMIES:]
        return told

    def award_xp(self, overcome: list[Enemy]) -> str:
        """Share the experience for these monsters equally among the living party."""
        party = [c for c in self.state.characters.values() if c.status != "dead"]
        if not party:
            return "No one is left to learn from it"
        share = sum(
            MONSTERS[e.monster].xp for e in overcome if not e.offspring) // len(party)
        if not share:
            return ""
        for character in party:
            character.xp += share
        return f"Each party member gains {share} XP"
