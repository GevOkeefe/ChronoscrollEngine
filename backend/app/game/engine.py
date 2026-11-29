"""Deterministic resolution of everything that changes the game during a turn.

Both the player's declared intent and the DM model's tool calls go through
TurnContext, so the same rules and limits apply to each. All dice come from here.
"""

import re
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.rules import items
from app.rules.character import MAX_ITEM_QUANTITY, Character, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage, DiceError, RandomSource, RollResult, roll_d20, roll_dice
from app.rules.monsters import (
    ALL_MONSTERS, Breath, examples, find_monster, max_challenge,
)
from app.rules.spells import SPELLS, Spell

MAX_GOLD_CHANGE = 100
MAX_DM_GOLD_CHANGE = 100_000
UNARMED = "unarmed"
MAX_LIVING_ENEMIES = 8
MAX_LISTED_ENEMIES = 16
MAX_EFFECT_ROLL = 120
MAX_GRANTS_PER_TURN = 3
MAX_GRANT_QUANTITY = 10
INCAPACITATING = {"incapacitated", "stunned"}
# Conditions that give disadvantage on attack rolls and on ability checks.
HINDERS_ATTACKS = {"blinded", "frightened", "poisoned", "prone", "restrained"}
HINDERS_CHECKS = {"frightened", "poisoned"}
MAX_ITEM_REMOVALS = 3
# How much enemy experience value each character of a level adds to what a fight may hold.
ENEMY_XP_PER_LEVEL = {1: 100, 2: 200, 3: 400, 4: 500, 5: 750}
# These bring a creature into play, so they are cast from the Companions panel.
SUMMONING_SPELLS = ("find_familiar", "find_steed", "animate_dead", "conjure_animals")
GROUP_DC = 12  # for a group check a player declares; the DM sets its own
CLAIM_MEMORY = 4  # counts down as each action starts: covers the next three
ONLY_FROM_SEARCH = "Loot is found only with Search for loot"
NOT_THERE = "Nothing like that has been established, so nothing changes hands"
LOOTING = re.compile(r"\b(loot|search|scaveng|rummag|ransack|pillag|plunder)\w*", re.I)
SHOPPING = re.compile(r"\b(buy|bought|pay|paid|purchas|sell|sold|trad|barter|reward)\w*", re.I)
MAX_CONDITION_CHANGES = 3
_PRINTABLE = r"^[^\x00-\x1f\x7f]*$"


class Enemy(BaseModel):
    id: str
    monster: str
    name: str
    armor_class: int
    hp: int
    max_hp: int
    breath_spent: bool = False  # its breath weapon has been used
    turned: bool = False  # loses its next turn
    sapped: bool = False  # disadvantage on its next attack
    prone: bool = False  # attacks against it have advantage
    vexed_by: list[str] = Field(default_factory=list)  # their next attack has advantage


def _combine(*modes: Advantage) -> Advantage:
    """Advantage and disadvantage cancel each other out."""
    up, down = "advantage" in modes, "disadvantage" in modes
    if up == down:
        return "none"
    return "advantage" if up else "disadvantage"


class Combatant(BaseModel):
    id: str
    side: Literal["party", "enemy"]
    initiative: int


class Encounter(BaseModel):
    enemies: list[Enemy] = Field(default_factory=list)
    spawned: int = 0
    order: list[Combatant] = Field(default_factory=list)  # empty outside combat
    current: int = 0
    round: int = 0
    manual: bool = False  # a human DM plays the monsters' turns
    # Whose described action in a fight the human DM has yet to answer.
    awaiting: str | None = None
    bonus_used: bool = False  # by whoever's turn it is
    extra_actions: int = 0  # from Action Surge

    @property
    def active_id(self) -> str | None:
        if 0 <= self.current < len(self.order):
            return self.order[self.current].id
        return None


class RestPlan(BaseModel):
    activity: str = "sleep"  # sleep | watch_1 | watch_2 | watch_3
    hit_dice: int = 0
    ready: bool = False


class RestProposal(BaseModel):
    """A decision the whole party agrees on: a rest, or a way out of a fight."""

    kind: Literal["short", "long", "flee", "surrender", "negotiate"]
    proposed_by: str  # character id
    plans: dict[str, RestPlan] = Field(default_factory=dict)
    approach: str = ""  # the skill used to negotiate


class Remains(BaseModel):
    """A fallen monster nobody has searched yet."""

    monster: str
    name: str


class LootItem(BaseModel):
    id: str
    name: str
    quantity: int
    item_type: str
    properties: dict = Field(default_factory=dict)


class Loot(BaseModel):
    """What the party has found but not taken, and what is still to be searched."""

    remains: list[Remains] = Field(default_factory=list)
    items: list[LootItem] = Field(default_factory=list)
    gold_cp: int = 0
    # Story actions since the area was last searched; starts ready.
    since_search: int = 5
    # Loot just collected (item names, or "gold"), with the actions left during which
    # the story may not hand the same thing out again.
    claimed: dict[str, int] = Field(default_factory=dict)

    def claim(self, what: str) -> None:
        self.claimed = {**self.claimed, what.lower(): CLAIM_MEMORY}

    def age_claims(self) -> None:
        self.claimed = {k: v - 1 for k, v in self.claimed.items() if v > 1}


class Command(BaseModel):
    """What an owner told a companion to do when their turn ends."""

    action: Literal["attack", "help", "hold"]
    target_id: str = ""


class Companion(BaseModel):
    """A familiar, steed, summoned creature or ally that belongs to a character."""

    id: str
    owner_id: str
    monster: str
    name: str
    kind: Literal["familiar", "steed", "undead", "conjured", "ally"]
    hp: int
    max_hp: int
    command: Command | None = None  # None: it acts as it sees fit

    @property
    def can_attack(self) -> bool:
        # A familiar cannot attack; some creatures have nothing to attack with.
        return self.kind != "familiar" and bool(ALL_MONSTERS[self.monster].attacks)

    @property
    def armor_class(self) -> int:
        return ALL_MONSTERS[self.monster].armor_class


class GameState(BaseModel):
    companions: list[Companion] = Field(default_factory=list)
    characters: dict[str, Character] = Field(default_factory=dict)
    encounter: Encounter = Field(default_factory=Encounter)
    rest: RestProposal | None = None
    loot: Loot = Field(default_factory=Loot)


class Intent(BaseModel):
    """What the player declared. Everything except "free" is resolved before the DM speaks."""

    model_config = ConfigDict(extra="forbid")

    type: Literal[
        "free", "check", "attack", "cast", "use_item", "death_save", "pass"
    ] = "free"
    skill: str | None = Field(default=None, max_length=40, pattern=_PRINTABLE)
    save: bool = False
    group: bool = False  # the whole party attempts the check together
    # Players do not choose advantage: the rules and the DM decide it.
    target_id: str | None = Field(default=None, max_length=60, pattern=_PRINTABLE)
    item: str | None = Field(default=None, max_length=80, pattern=_PRINTABLE)
    spell: str | None = Field(default=None, max_length=40, pattern=_PRINTABLE)
    slot_level: int = Field(default=0, ge=0, le=9)
    smite: int = Field(default=0, ge=0, le=3)  # spell slot spent on Divine Smite


def _required(value: str | None, label: str) -> str:
    if not value:
        raise RuleError(f"This action needs a {label}")
    return value


class TurnContext:
    """A scratch copy of the game for one turn. Nothing is saved until commit."""

    def __init__(self, state: GameState, actor_id: str, rng: RandomSource | None = None):
        self.state = state.model_copy(deep=True)
        if actor_id not in self.state.characters:
            raise RuleError("Unknown acting character")
        self.actor_id = actor_id
        self.rng = rng
        self.log: list[str] = []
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
            self.state.model_copy(deep=True), list(self.log), self.action_used,
            set(self._enemies_acted), set(self._healed_by_dm), self._grants,
            set(self._gold_changed), dict(self._used),
        )
        try:
            return operation()
        except Exception:
            (self.state, self.log, self.action_used, self._enemies_acted,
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
        self.record(message)
        for character in self.state.characters.values():  # rage ends with the fight
            character.effects = {
                k: v for k, v in character.effects.items() if k == "inspired"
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
            mode: Advantage = "advantage" if enemy.prone else "none"
            hit, critical, roll_text = self._attack_roll(
                attack.to_hit, enemy.armor_class, mode
            )
            prefix = f"{companion.name} attacks {enemy.name} ({attack.name}): {roll_text}"
            if not hit:
                self.record(f"{prefix}, miss")
                continue
            outcomes = [
                self._hurt_enemy(enemy, self._damage_roll([dice], critical), damage_type)
                for dice, damage_type in attack.damage if enemy.hp > 0
            ]
            self.record(f"{prefix}, hit. {'. '.join(outcomes)}")

    def enemy_turn(self, enemy_id: str, character_id: str) -> None:
        """A monster's turn: it gets to its feet and attacks."""
        enemy = self.enemy(enemy_id)
        enemy.prone = False
        self._enemies_acted.discard(enemy_id)
        if enemy.turned:
            enemy.turned = False
            self.record(f"{enemy.name} cowers, turned, and does nothing")
            return
        self.enemy_attack(enemy_id, character_id)

    def end_if_won(self) -> None:
        if self.state.encounter.enemies and not self.living_enemies():
            self.end_encounter("No enemy is left standing; the encounter is over")

    def living_enemies(self) -> list[Enemy]:
        return [e for e in self.state.encounter.enemies if e.hp > 0]

    def record(self, message: str) -> str:
        self.log.append(message)
        return message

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
        if intent.type == "death_save":
            self.record(actor.death_save(self.rng))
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
            result = actor.check(
                _required(intent.skill, "skill or ability"),
                "disadvantage" if hindered else "none", self.rng, save=intent.save,
            )
            kind = "saving throw" if intent.save else "check"
            self.record(f"{actor.name} {intent.skill} {kind}: {result.breakdown}")
            self.action_used = True
        elif intent.type == "attack":
            self.attack(
                _required(intent.target_id, "target"), intent.item, smite=intent.smite
            )
        elif intent.type == "cast":
            self.cast(_required(intent.spell, "spell"), intent.slot_level, intent.target_id)
        elif intent.type == "use_item":
            self.use_item(_required(intent.item, "item"), intent.target_id)

    def flurry(self, target_id: str) -> None:
        """Two unarmed strikes made as a bonus action; the action is still to come."""
        used = self.action_used
        self.action_used = False
        self.attack(target_id, UNARMED, strikes_only=2)
        self.action_used = used

    def attack(
        self, target_id: str, item_ref: str | None, advantage: Advantage = "none",
        smite: int = 0, strikes_only: int = 0,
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
            weapon = next((i for i in actor.items if i.item_type == "weapon"), None)

        props = weapon.properties if weapon else {}
        # A weapon the data does not know deals untyped damage.
        harm = items.damage_type(
            str(props.get("weapon", weapon.name)).replace("_", " ")
        ) if weapon else "bludgeoning"
        monk = actor.class_name == "monk"
        name = weapon.name if weapon else "Unarmed strike"
        ability = props.get("ability", "str")
        agile = ability in ("finesse", "dex")
        if ability == "finesse" or (monk and weapon is None):
            ability = "dex" if actor.modifier("dex") >= actor.modifier("str") else "str"
        dice = props.get("damage", "1d6") if weapon else ("1d6" if monk else "1")
        modifier = actor.modifier(ability)
        proficient = weapon is None or actor.rules.is_proficient(props)
        to_hit = modifier + (actor.proficiency_bonus if proficient else 0)
        mastery = props.get("mastery") if props.get("weapon") in actor.masteries else None
        subclass = actor.subclass_rules
        crit_range = subclass.crit_range if subclass else 20
        bonus = subclass.damage_bonus if subclass else 0
        ranged = bool(weapon) and ability == "dex"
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
        if strikes_only:
            strikes = [True] * strikes_only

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
            )
            if vexed:
                target.vexed_by = [i for i in target.vexed_by if i != actor.id]
            inspired = actor.take_inspiration(self.rng)
            hit, critical, roll_text = self._attack_roll(
                to_hit + inspired, target.armor_class, mode, crit_range
            )
            if inspired:
                self.record(f"{actor.name}'s inspiration adds {inspired} to the attack")
            prefix = f"{actor.name} attacks {target.name} with {name}: {roll_text}"
            if not hit:
                if mastery == "graze" and modifier > 0:
                    grazed = self._hurt_enemy(target, modifier, harm)
                    messages.append(self.record(f"{prefix}, miss, but it grazes. {grazed}"))
                else:
                    messages.append(self.record(f"{prefix}, miss"))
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
            messages.append(self.record(
                f"{prefix}, {'critical hit' if critical else 'hit'}. "
                f"{self._hurt_enemy(target, damage, harm)}"
            ))
            if smite and target.hp > 0:  # spent on the first hit that leaves a target
                actor.spend_slot(smite)
                holy = self._damage_roll([f"{1 + smite}d8"], critical)
                messages.append(self.record(
                    "Divine Smite flares: "
                    f"{self._hurt_enemy(target, holy, 'radiant', magical=True)}"
                ))
                smite = 0
            if mastery == "cleave" and not cleaved:
                cleaved = True
                other = next((e for e in self.living_enemies() if e.id != target.id), None)
                if other:
                    messages.append(
                        self._cleave(other, to_hit, dice, bonus, crit_range, harm)
                    )
            if target.hp > 0 and mastery:
                effect = self._apply_mastery(mastery, target, modifier)
                if effect:
                    messages.append(self.record(effect))
        self.action_used = True
        return " ".join(messages)

    def _cleave(
        self, target: Enemy, to_hit: int, dice: str, bonus: int, crit_range: int,
        harm: str | None,
    ) -> str:
        hit, critical, roll_text = self._attack_roll(
            to_hit, target.armor_class, "none", crit_range
        )
        if not hit:
            return self.record(f"The swing cleaves toward {target.name}: {roll_text}, miss")
        damage = max(0, bonus + self._damage_roll([dice], critical))
        return self.record(
            f"The swing cleaves into {target.name}: {roll_text}. "
            f"{self._hurt_enemy(target, damage, harm)}"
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
            save = roll_d20(MONSTERS[target.monster].save_modifiers["con"], "none", self.rng)
            if save.total >= dc:
                return f"{target.name} keeps its footing ({save.total} vs DC {dc})"
            target.prone = True
            return f"{target.name} is toppled prone ({save.total} vs DC {dc})"
        if mastery == "push":
            return f"{target.name} is pushed back"
        if mastery == "slow":
            return f"{target.name} is slowed"
        return ""

    def cast(self, spell_key: str, slot_level: int, target_id: str | None) -> str:
        self._use_action()
        actor = self.actor
        spell = SPELLS.get(spell_key)
        from_feat = spell_key in actor.feat_spells
        if spell is None or (spell_key not in actor.spells and not from_feat):
            raise RuleError(f"{actor.name} does not know the spell {spell_key!r}")
        if spell_key in SUMMONING_SPELLS:
            raise RuleError(f"Cast {spell.name} from the Companions panel")
        # Asking for no particular slot uses the feat's free casting if it is left.
        free = from_feat and spell.level > 0 and slot_level == 0 and not actor.feat_cast_used
        if spell.level == 0:
            slot_level = 0
        elif free:
            slot_level = spell.level
        elif slot_level < spell.level:
            # Use the lowest slot that can hold the spell (pact slots are higher).
            fitting = [
                int(lvl) for lvl, pool in actor.spell_slots.items()
                if int(lvl) >= spell.level and pool.remaining > 0
            ]
            slot_level = min(fitting, default=spell.level)
        slot_text = f" (level {slot_level} slot)" if spell.level else ""
        if free:
            slot_text = " (Magic Initiate, no slot)"

        def pay() -> None:
            if free:
                actor.feat_cast_used = True
            elif spell.level:
                actor.spend_slot(slot_level)

        if spell.kind == "utility":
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
        pay()

        subclass = actor.subclass_rules
        healing_bonus = subclass.healing_bonus if subclass else 0
        damage_bonus = subclass.spell_damage_bonus if subclass else 0
        modifier = actor.modifier(
            actor.feat_ability if from_feat else actor.rules.caster_ability
        )
        notation = self._spell_dice(spell, slot_level, actor.level)
        messages = [self.record(f"{actor.name} casts {spell.name}{slot_text}")]
        shared_damage = None
        for target in targets:
            if spell.kind == "heal":
                extra = (modifier if spell.add_ability_modifier else 0) + healing_bonus
                amount = max(0, self._roll(notation).total + extra)
                healed = target.heal_character(amount)
                messages.append(self.record(f"{target.name} regains {healed} HP"))
            elif spell.kind == "auto":
                total = self._roll(notation).total + damage_bonus
                messages.append(self.record(
                    self._hurt_enemy(target, total, spell.damage_type, magical=True)
                ))
            elif spell.kind == "attack":
                mode = "advantage" if target.prone else "none"
                hit, critical, roll_text = self._attack_roll(
                    modifier + actor.proficiency_bonus, target.armor_class, mode
                )
                if not hit:
                    messages.append(self.record(f"{roll_text}, misses {target.name}"))
                    continue
                damage = self._damage_roll([notation], critical) + damage_bonus
                harmed = self._hurt_enemy(target, damage, spell.damage_type, magical=True)
                messages.append(self.record(f"{roll_text}, hits. {harmed}"))
            else:
                dc = 8 + actor.proficiency_bonus + modifier
                save = roll_d20(
                    MONSTERS[target.monster].save_modifiers[spell.save_ability], "none", self.rng
                )
                if shared_damage is None:
                    shared_damage = self._roll(notation).total + damage_bonus
                saved = save.total >= dc
                damage = shared_damage
                if saved:
                    damage = shared_damage // 2 if spell.half_on_save else 0
                harmed = self._hurt_enemy(target, damage, spell.damage_type, magical=True)
                messages.append(self.record(
                    f"{target.name} {spell.save_ability} save {save.total} vs DC {dc}: "
                    f"{'success' if saved else 'failure'}. {harmed}"
                ))
        self.action_used = True
        return ". ".join(messages)

    def use_item(self, item_ref: str, target_id: str | None) -> str:
        self._use_action()
        actor = self.actor
        item = actor.find_item(item_ref)
        healing = item.properties.get("healing")
        if item.item_type != "potion" or not healing:
            raise RuleError(f"{item.name} has no automatic effect; describe how you use it")
        target = self.character(target_id) if target_id else actor
        healed = target.heal_character(max(0, self._bounded_roll(healing).total))
        actor.remove_item(item.id)
        self.action_used = True
        return self.record(f"{actor.name} uses {item.name}: {target.name} regains {healed} HP")

    # --- DM actions -------------------------------------------------------

    def ability_check(
        self, character_id: str, name: str, dc: int, advantage: Advantage, save: bool
    ) -> str:
        if not 1 <= dc <= 30:
            raise RuleError("DC must be between 1 and 30")
        character = self.character(character_id)
        result = character.check(name, advantage, self.rng, save=save)
        outcome = "success" if result.total >= dc else "failure"
        kind = "saving throw" if save else "check"
        return self.record(
            f"{character.name} {name} {kind} vs DC {dc}: {result.breakdown}, {outcome}"
        )

    def party_check(
        self, name: str, dc: int, advantage: Advantage = "none", save: bool = False
    ) -> str:
        """Everyone rolls the same check or saving throw.

        A group check succeeds if at least half of those rolling succeed. Saving throws
        have no group result: each character suffers or escapes on their own roll.
        """
        if not 1 <= dc <= 30:
            raise RuleError("DC must be between 1 and 30")
        if not save and self.living_enemies():
            raise RuleError("In a fight each character acts on their own turn")
        # Those who are down or incapacitated cannot attempt a task, but can be harmed.
        rolling = [
            c for c in self.state.characters.values()
            if c.hp > 0 and (save or not INCAPACITATING & set(c.conditions))
        ]
        if not rolling:
            raise RuleError("Nobody is able to make that roll")
        kind = "saving throw" if save else "check"
        self._spend_budget(
            f"party:{kind}:{name}", 1, f"The party already made that {kind} this turn"
        )
        lines, passed = [], 0
        for character in rolling:
            hindered = not save and HINDERS_CHECKS & set(character.conditions)
            mode = _combine(advantage, "disadvantage" if hindered else "none")
            result = character.check(name, mode, self.rng, save=save)
            success = result.total >= dc
            passed += success
            lines.append(self.record(
                f"{character.name} {name} {kind} vs DC {dc}: {result.breakdown}, "
                f"{'success' if success else 'failure'}"
            ))
        if not save:
            verdict = "succeeds" if passed * 2 >= len(rolling) else "fails"
            lines.append(self.record(
                f"Group {name} check: {passed} of {len(rolling)} succeed, so the party "
                f"{verdict}"
            ))
        return ". ".join(lines)

    def spawn_enemy(self, monster_key: str, name: str | None = None) -> str:
        level = max(c.level for c in self.state.characters.values())
        monster = find_monster(monster_key)
        if monster is None:
            raise RuleError(
                f"Unknown monster. Use a fifth-edition SRD creature such as: "
                f"{', '.join(examples(level))}"
            )
        if monster.challenge > max_challenge(level) and not self.human_dm:
            raise RuleError(
                f"{monster.name} is too strong for this party (challenge "
                f"{monster.challenge:g}, limit {max_challenge(level)}). "
                f"Choose for example: {', '.join(examples(level))}"
            )
        if len(self.living_enemies()) >= MAX_LIVING_ENEMIES:
            raise RuleError("The encounter is already full")
        encounter = self.state.encounter
        if len(encounter.enemies) >= MAX_LISTED_ENEMIES:
            encounter.enemies = self.living_enemies()
        encounter.spawned += 1
        chosen = (name or f"{monster.name} {encounter.spawned}")[:40]
        taken = {text.lower() for e in encounter.enemies for text in (e.id, e.name)}
        if chosen.lower() in taken:
            chosen = f"{chosen[:34]} ({encounter.spawned})"
        enemy = Enemy(
            id=f"{monster.key}-{encounter.spawned}",
            monster=monster.key,
            name=chosen,
            armor_class=monster.armor_class,
            hp=monster.hp,
            max_hp=monster.hp,
        )
        encounter.enemies = [*encounter.enemies, enemy]
        return self.record(f"{enemy.name} (id {enemy.id}) joins the encounter")

    def spawn_group(self, monster_key: str, name: str | None = None, count: int = 1) -> str:
        """Bring in several creatures of one kind, as many as the party can face.

        A single creature within the challenge limit is always allowed. Beyond that,
        the experience value of everything standing is capped by the party's size and
        levels (this game's own limit, so that a story cannot bury the players).
        """
        if not 1 <= count <= MAX_LIVING_ENEMIES:
            raise RuleError(f"Choose between 1 and {MAX_LIVING_ENEMIES} creatures")
        monster = find_monster(monster_key)
        if monster and {monster.name.lower().split()[-1], monster.key} & self.imagined:
            raise RuleError(
                f"{monster.name} was only the player's idea: nothing has brought one here. "
                "Describe none."
            )
        if monster and name and name.strip().lower().rstrip("s") == monster.name.lower():
            name = None  # "goblins" is the kind, not a name
        if monster is None or count == 1 and not self.living_enemies():
            return self.spawn_enemy(monster_key, name)  # which explains an unknown one
        standing = sum(MONSTERS[e.monster].xp for e in self.living_enemies())
        affordable = (self.encounter_budget() - standing) // max(1, monster.xp)
        if self.human_dm:
            affordable = MAX_LIVING_ENEMIES
        affordable = min(affordable, MAX_LIVING_ENEMIES - len(self.living_enemies()))
        if not self.living_enemies():
            affordable = max(1, affordable)
        if affordable < 1:
            raise RuleError("The fight is already as large as this party can face")
        joined = []
        for number in range(1, min(count, affordable) + 1):
            chosen = f"{name} {number}" if name and count > 1 else name
            joined.append(self.spawn_enemy(monster_key, chosen))
        if count > affordable:
            joined.append(f"Only {affordable} came: more would overwhelm the party")
        return ". ".join(joined)

    def encounter_budget(self) -> int:
        """The total experience value of enemies this party may face at once."""
        return sum(
            ENEMY_XP_PER_LEVEL[c.level] for c in self.state.characters.values()
            if c.status != "dead"
        )

    def enemy_attack(self, enemy_id: str, character_id: str, advantage: Advantage = "none") -> str:
        enemy = self.enemy(enemy_id)
        if enemy.id in self._enemies_acted:
            raise RuleError(f"{enemy.name} has already attacked this turn")
        companion = next(
            (c for c in self.state.companions if c.id == character_id), None
        )
        target = companion or self.character(character_id)
        if companion is None and target.status == "dead":
            raise RuleError(f"{target.name} is dead")
        monster = MONSTERS[enemy.monster]
        self._enemies_acted.add(enemy.id)
        if monster.breath and self._breath_ready(enemy, monster.breath):
            return self._breathe(enemy, monster.breath)
        attacks = monster.attacks
        messages = []
        for index, attack in enumerate(attacks):
            # A creature turns away once its target is down.
            if index and target.hp == 0:
                break
            effects = {} if companion else target.effects
            mode = advantage
            if "guarded" in effects:
                mode = _combine(mode, "disadvantage")
            if enemy.sapped:  # only its next attack roll suffers
                mode = _combine(advantage, "disadvantage")
                enemy.sapped = False
            hit, critical, roll_text = self._attack_roll(
                attack.to_hit, target.armor_class, mode
            )
            using = f" ({attack.name})" if len(attacks) > 1 else ""
            prefix = f"{enemy.name} attacks {target.name}{using}: {roll_text}"
            if not hit:
                messages.append(self.record(f"{prefix}, miss"))
                continue
            if companion:
                effect = self.hurt_companion(companion, [
                    (self._damage_roll([dice], critical), kind)
                    for dice, kind in attack.damage
                ])
            else:
                damage = self._damage_roll([dice for dice, _ in attack.damage], critical)
                physical = {kind for _, kind in attack.damage} <= {
                    "bludgeoning", "piercing", "slashing"
                }
                if "raging" in effects and physical:
                    damage //= 2
                effect = target.take_damage(damage, critical)
            messages.append(self.record(f"{prefix}, hit. {effect}"))
        return " ".join(messages)

    def _breath_ready(self, enemy: Enemy, breath: Breath) -> bool:
        if enemy.breath_spent and breath.recharge and self.die(6) >= breath.recharge:
            enemy.breath_spent = False
        return not enemy.breath_spent

    def _breathe(self, enemy: Enemy, breath: Breath) -> str:
        """Everyone still standing saves against it; one damage roll serves all."""
        enemy.breath_spent = True
        rolled = sum(self._roll(dice).total for dice, _ in breath.damage)
        messages = [self.record(f"{enemy.name} uses {breath.name}")]
        characters = [c for c in self.state.characters.values() if c.hp > 0]
        for target in [*characters, *self.state.companions]:
            if isinstance(target, Companion):
                modifier = ALL_MONSTERS[target.monster].save_modifiers[breath.ability]
                save = roll_d20(modifier, "none", self.rng)
            else:
                save = target.check(breath.ability, "none", self.rng, save=True)
            saved = save.total >= breath.dc
            damage = rolled
            if saved:
                damage = rolled // 2 if breath.half_on_save else 0
            if not damage:
                outcome = f"{target.name} is unhurt"
            elif isinstance(target, Companion):
                outcome = self.hurt_companion(target, [(damage, breath.damage[0][1])])
            else:
                outcome = target.take_damage(damage)
            messages.append(self.record(
                f"{target.name} {breath.ability} save {save.total} vs DC {breath.dc}: "
                f"{'success' if saved else 'failure'}. {outcome}"
            ))
        return " ".join(messages)

    def damage_character(self, character_id: str, notation: str, reason: str) -> str:
        target = self.character(character_id)
        self._spend_budget(
            f"hazard:{target.id}", 1, f"{target.name} was already harmed by a hazard this turn"
        )
        total = max(0, self._bounded_roll(notation).total)
        return self.record(f"{reason[:80]}: {target.take_damage(total)}")

    def dm_heal(self, character_id: str, notation: str) -> str:
        target = self.character(character_id)
        if target.id in self._healed_by_dm:
            raise RuleError(f"{target.name} was already healed this turn")
        healed = target.heal_character(max(0, self._bounded_roll(notation).total))
        self._healed_by_dm.add(target.id)
        return self.record(f"{target.name} regains {healed} HP ({target.hp}/{target.max_hp})")

    def damage_enemy(self, enemy_id: str, notation: str) -> str:
        enemy = self.enemy(enemy_id)
        self._spend_budget(
            f"harm:{enemy.id}", 1, f"{enemy.name} was already harmed by a hazard this turn"
        )
        total = max(0, self._bounded_roll(notation).total)
        return self.record(self._hurt_enemy(enemy, total))

    def grant_item(self, character_id: str, name: str, quantity: int, item_type: str) -> str:
        if self._grants >= MAX_GRANTS_PER_TURN:
            raise RuleError("No more items can be granted this turn")
        most = MAX_ITEM_QUANTITY if self.human_dm else MAX_GRANT_QUANTITY
        if not 1 <= quantity <= most:
            raise RuleError(f"Quantity must be between 1 and {most}")
        name = name.strip()[:60]
        if not name:
            raise RuleError("Item needs a name")
        defaults = {
            "potion": {"healing": "2d4+2"} if "heal" in name.lower() else {},
            "weapon": {"damage": "1d6", "ability": "str"},
        }
        target = self.character(character_id)
        loot = self.state.loot
        waiting = None
        if not self.shopping:
            waiting = next((i for i in loot.items if i.name.lower() == name.lower()), None)
        if waiting:  # handing it over empties the pile; it is never copied
            name, quantity = waiting.name, min(quantity, waiting.quantity)
            item_type, properties = waiting.item_type, dict(waiting.properties)
        elif name.lower() in loot.claimed and not (self.shopping or self.human_dm):
            raise RuleError(f"{name} was already collected from the loot")
        elif self.loot_only:
            raise RuleError(NOT_THERE if self.imagined else ONLY_FROM_SEARCH)
        elif stock := items.stock(name):  # ordinary equipment keeps its real statistics
            item_type, properties = stock.item_type, dict(stock.properties)
        else:
            properties = defaults.get(item_type, {})
        target.add_item(name, quantity, item_type, properties)
        self._grants += 1
        message = f"{target.name} receives {quantity} x {name}"
        if waiting:
            waiting.quantity -= quantity
            if not waiting.quantity:
                loot.items = [i for i in loot.items if i.id != waiting.id]
                loot.claim(name)
            message += " from the loot pile"
        return self.record(message)

    def take_item(self, character_id: str, item_ref: str, quantity: int) -> str:
        target = self.character(character_id)
        self._spend_budget("removals", MAX_ITEM_REMOVALS, "No more items can be taken this turn")
        item = target.remove_item(item_ref, quantity)
        return self.record(f"{target.name} loses {quantity} x {item.name}")

    def change_gold(self, character_id: str, amount_gp: int, reason: str) -> str:
        most = MAX_DM_GOLD_CHANGE if self.human_dm else MAX_GOLD_CHANGE
        if amount_gp == 0 or abs(amount_gp) > most:
            raise RuleError(f"Gold changes must be between 1 and {most} gp")
        target = self.character(character_id)
        if target.id in self._gold_changed:
            raise RuleError(f"{target.name}'s purse already changed this turn")
        loot, source, from_pile = self.state.loot, reason[:80], False
        if amount_gp > 0 and not (self.shopping or self.human_dm):
            # Coins count as loot when the player is looting, the reason says so, the
            # sum is exactly what lies there, or this turn already drew on the pile.
            looted = (
                self.loot_only or bool(LOOTING.search(reason))
                or amount_gp * 100 == loot.gold_cp
                or any("from the loot pile" in line for line in self.log)
            )
            if looted and loot.gold_cp >= 100:
                amount_gp = min(amount_gp, loot.gold_cp // 100)
                source, from_pile = "from the loot pile", True
            elif looted and "gold" in loot.claimed:
                raise RuleError("Those coins were already collected from the loot")
            elif self.loot_only:
                raise RuleError(NOT_THERE if self.imagined else ONLY_FROM_SEARCH)
        target.change_gold(amount_gp * 100)
        self._gold_changed.add(target.id)
        if from_pile:
            loot.gold_cp -= amount_gp * 100
            if loot.gold_cp < 100:
                loot.claim("gold")
        verb = "gains" if amount_gp > 0 else "pays"
        return self.record(f"{target.name} {verb} {abs(amount_gp)} gp ({source})")

    def set_condition(self, character_id: str, condition: str, active: bool) -> str:
        target = self.character(character_id)
        if condition == "unconscious":
            raise RuleError("Unconsciousness follows from hit points; deal damage instead")
        self._spend_budget(
            "conditions", MAX_CONDITION_CHANGES, "No more conditions can change this turn"
        )
        target.set_condition(condition, active)
        verb = "is now" if active else "is no longer"
        return self.record(f"{target.name} {verb} {condition}")

    # --- dice helpers -----------------------------------------------------

    def _roll(self, notation: str) -> RollResult:
        return roll_dice(notation, self.rng)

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

    def _attack_roll(
        self, bonus: int, armor_class: int, advantage: Advantage, crit_range: int = 20
    ) -> tuple[bool, bool, str]:
        roll = roll_d20(bonus, advantage, self.rng)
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
        self, enemy: Enemy, amount: int, damage_type: str | None = None, magical: bool = False
    ) -> str:
        standing = enemy.hp > 0
        defence = None
        if damage_type and amount:
            defence = MONSTERS[enemy.monster].defence(damage_type, magical)
        note = ""
        if defence:
            amount = {"immune": 0, "resistant": amount // 2, "vulnerable": amount * 2}[defence]
            note = f" ({defence} to {damage_type})"
        enemy.hp = max(0, enemy.hp - amount)
        state = "is defeated" if enemy.hp == 0 else f"has {enemy.hp}/{enemy.max_hp} HP"
        message = f"{enemy.name} takes {amount} damage{note} and {state}"
        if standing and enemy.hp == 0:
            message += f". {self.award_xp([enemy])}"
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
