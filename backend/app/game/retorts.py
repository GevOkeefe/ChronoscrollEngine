"""Reactions to harm: spells the party answers with, and what some creatures do by nature.

Hellish Rebuke, Absorb Elements and Feather Fall; a knight's Parry, a stone giant that
catches what is slung at it, and oozes that split when they are cut.
"""

from app.game.state import (
    FAILED, MAX_LIVING_ENEMIES, PASSED, ActiveSpell, Combatant, Enemy,
)
from app.rules.character import Character
from app.rules.data import MONSTERS

ELEMENTS = ("acid", "cold", "fire", "lightning", "thunder")
ABSORB = "absorb_elements"
CATCH_DC = 10
SPLIT_HP, MOST_SPLITS = 10, 2  # from Large to Medium to Small, and no further


class RetortsMixin:
    """The part of TurnContext about answers to harm."""

    # Who has been hurt by which creature, until they have had the chance to answer.
    stung: tuple[tuple[str, str], ...] = ()

    def _reaction_slots(self, character: Character, key: str) -> tuple[tuple[str, str], ...]:
        """How this level 1 reaction spell could be paid for; the cheapest way first."""
        if (
            character.status != "ok" or not self.living_enemies() or not self.can_react(character)
            or "raging" in character.effects
            or key not in [*character.spells, *character.feat_spells]
        ):
            return ()
        free = key in character.feat_spells and not character.feat_cast_used
        return (
            *([("free", "Cast it without a slot")] if free else []),
            *((level, f"Use a level {level} slot")
              for level, pool in sorted(character.spell_slots.items()) if pool.remaining > 0),
        )

    def _pay_reaction(self, character: Character, way: str) -> tuple[int, str]:
        """The level it is cast at, and what was spent, for the log."""
        self.react(character)
        self.reveal(character)
        if way == "free":
            character.feat_cast_used = True
            return 1, "Magic Initiate, no slot"
        character.spend_slot(int(way))
        return int(way), f"level {way} slot"

    # --- Hellish Rebuke -----------------------------------------------------

    def retort(self) -> None:
        """Those who have just been hurt may answer with flames."""
        stung, self.stung = self.stung, ()
        for character_id, enemy_id in stung:
            character = self.state.characters.get(character_id)
            enemy = next((e for e in self.living_enemies() if e.id == enemy_id), None)
            if character is None or enemy is None or not self.may_answer(character, enemy):
                continue
            ways = self._reaction_slots(character, "hellish_rebuke")
            way = ways and self.reacts(
                character, "hellish_rebuke", f"{enemy.name} has hurt {character.name}",
                ways[0][1].lower() if len(ways) == 1 else "a spell slot", ways)
            if way:
                level, paid = self._pay_reaction(character, way)
                self.cast_out_of_turn(character, enemy, "hellish_rebuke", level, f" ({paid})")

    # --- Absorb Elements ------------------------------------------------------

    def absorb(self, target: Character, parts: list[tuple[int, str]]) -> None:
        """Before elemental damage arrives: resistance to it until the next turn."""
        kind, amount = max(
            ((k, sum(n for n, other in parts if other == k)) for k in ELEMENTS),
            key=lambda one: one[1])
        if amount < 2 or self.lessened(target, [(amount, kind)])[0] < amount:
            return  # it could not help, or something else halves it already
        ways = self._reaction_slots(target, ABSORB)
        way = ways and self.reacts(
            target, ABSORB, f"{amount} {kind} damage is about to hit {target.name}",
            ways[0][1].lower() if len(ways) == 1 else "a spell slot", ways)
        if not way:
            return
        level, paid = self._pay_reaction(target, way)
        # It resists while `fresh`, which ends as the next turn begins. In that turn the
        # first hit hand to hand gives the energy back.
        self.state.spells = [
            *(s for s in self.state.spells if not (s.spell == ABSORB and s.caster_id == target.id)),
            ActiveSpell(spell=ABSORB, caster_id=target.id, targets=[target.id], rounds=2,
                        fresh=True, waits=kind, power=level)]
        self.record(f"{target.name} casts Absorb Elements ({paid}): half the {kind} damage", PASSED)

    def absorbed(self, target: Character) -> set[str]:
        return {
            s.waits for s in self.state.spells
            if s.spell == ABSORB and s.caster_id == target.id and s.fresh}

    def give_back(self, target: Enemy, critical: bool) -> list[str]:
        """The energy kept from a blow goes into the actor's own."""
        actor = self.actor
        kept = next((
            s for s in self.state.spells
            if s.spell == ABSORB and s.caster_id == actor.id and not s.fresh), None)
        if kept is None or target.hp <= 0 or self.state.encounter.active_id != actor.id:
            return []
        self.state.spells = [s for s in self.state.spells if s is not kept]
        damage = self._damage_roll([f"{kept.power}d6"], critical)
        hurt = self._hurt_enemy(target, damage, kept.waits, magical=True, critical=critical)
        return [self.record(f"The stored {kept.waits} breaks out: {hurt}", PASSED)]

    # --- Feather Fall -----------------------------------------------------------

    def catch_falling(self, falling: list[Character]) -> bool:
        """Somebody slows the fall of up to five, so that it harms nobody."""
        if not falling:
            return False
        names = " and ".join(c.name for c in falling)
        for caster in self.state.characters.values():
            ways = self._reaction_slots(caster, "feather_fall")[:1]  # more brings nothing
            if ways and self.reacts(
                    caster, "feather_fall", f"{names} falls", ways[0][1].lower(), ways):
                _, paid = self._pay_reaction(caster, ways[0][0])
                self.record(
                    f"{caster.name} casts Feather Fall ({paid}): {names} lands unhurt", PASSED)
                return True
        return False

    # --- what creatures do -----------------------------------------------------

    def _ready_to_react(self, enemy: Enemy) -> bool:
        return not (
            enemy.reacted or enemy.turned or enemy.hp <= 0
            or self.under(enemy.id, "loses_turn") or self.under(enemy.id, "helpless"))

    def parries(self, enemy: Enemy, margin: int, attacker: str) -> int:
        """What a creature adds to its armor class against one blow hand to hand that beats
        it by `margin`; 0 if that is no use."""
        parry = MONSTERS[enemy.monster].traits.parry
        striker = self.state.characters.get(attacker)
        if parry <= margin or not self._ready_to_react(enemy) or striker and self.unseen(striker):
            return 0
        enemy.reacted = True
        self.record(f"{enemy.name} parries: +{parry} to its armor class", FAILED)
        return parry

    def catches(self, enemy: Enemy, weapon: str) -> bool:
        """A stone giant plucks a stone out of the air."""
        if (
            weapon != "sling" or not MONSTERS[enemy.monster].traits.catches_rocks
            or not self._ready_to_react(enemy)
        ):
            return False
        enemy.reacted = True
        saved, total, note = self.enemy_save(enemy, "dex", CATCH_DC, magical=False)
        self.record(
            f"{enemy.name} {'catches' if saved else 'reaches for'} the stone "
            f"(dex save {total} vs DC {CATCH_DC}){note}", FAILED if saved else PASSED)
        return saved

    def split(self, enemy: Enemy, kind: str | None) -> str:
        """A cut ooze becomes two smaller ones: to be added to the line about the damage."""
        encounter = self.state.encounter
        if (
            kind not in ("slashing", "lightning") or enemy.hp < SPLIT_HP
            or not MONSTERS[enemy.monster].traits.splits or enemy.splits >= MOST_SPLITS
            or len(self.living_enemies()) >= MAX_LIVING_ENEMIES
        ):
            return ""
        enemy.hp = enemy.max_hp = enemy.hp // 2
        enemy.splits += 1
        self.enter(MONSTERS[enemy.monster])
        other = encounter.enemies[-1]
        other.hp = other.max_hp = enemy.hp
        other.splits, other.offspring = enemy.splits, True
        other.engaged, other.facing, other.opened = enemy.engaged, enemy.facing, enemy.opened
        # It acts right after the one it came from.
        place = next((i for i, c in enumerate(encounter.order) if c.id == enemy.id), None)
        if place is not None:
            encounter.order.insert(place + 1, Combatant(
                id=other.id, side="enemy", initiative=encounter.order[place].initiative))
            encounter.current += place < encounter.current
        return f". It splits in two: {enemy.name} and {other.name}, {enemy.hp} HP each"
