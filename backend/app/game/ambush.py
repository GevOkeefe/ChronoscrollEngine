"""Who sneaks up on whom, and what surprise is worth.

Stealth rolled before a fight is remembered for a while. When creatures join, it is compared
with their passive Perception; and sneaky creatures that nobody knew of may lie in wait
themselves. Whoever is surprised has disadvantage on initiative and loses no turn. Some of those who
surprised somebody begin out of sight. A light in the dark gives the party away.
"""

import re

from app.game.hiding import SEARCHES, TRIED
from app.game.light import shining
from app.game.state import (
    FAILED, INCAPACITATING, PASSED, Companion, Enemy, GameState,
)
from app.rules.character import Character
from app.rules.data import MONSTERS
from app.rules.dice import Advantage, roll_d20
from app.rules.hiding import Hiding
from app.rules.monsters import Attack, Monster
from app.rules.sheet import passive_perception

LOUD = frozenset({"persuasion", "deception", "intimidation", "performance"})
# A hiding place found before the fight: it lasts through the character's first turn.
FIRST = "first"
SNEAK = "Sneak Attack"


def named(kind: str) -> str:
    """A pattern for one or many of a kind: wolf, wolves."""
    kind = kind.lower()
    if "'" in kind:  # a will-o'-wisp, with whatever apostrophe and with or without hyphens
        return re.escape(kind).replace("'", "['’]").replace(r"\-", "[- ]") + "s?"
    if kind.endswith("f"):
        return re.escape(kind[:-1]) + "(?:f|ves)"
    return re.escape(kind) + "(?:e?s)?"


def sneaking(state: GameState) -> list[str]:
    """The names of those whose Stealth still counts."""
    return [c.name for c in state.characters.values() if c.id in state.encounter.stealth]


class AmbushMixin:
    """The part of TurnContext that decides who is surprised."""

    # --- the party sneaks -------------------------------------------------

    def heed(self, character: Character, name: str, total: int) -> None:
        """What a check means besides its result: Stealth before a fight is remembered,
        talking gives the character away, and looking around finds who hides."""
        encounter = self.state.encounter
        if name in SEARCHES:
            self.search(character, total)
        if name in LOUD:
            encounter.stealth.pop(character.id, None)
        if name != "stealth" or self.living_enemies():
            return
        # Nobody may try again and again until the roll is high.
        if (first := encounter.stealth.get(character.id)) is not None:
            self.record(f"{character.name} is sneaking already: the first roll counts ({first})")
            return
        if shining(self.state):
            self.record("The party's light can be seen from afar: nobody will be surprised "
                        "before it is put out")
        encounter.stealth[character.id] = total
        encounter.stealth_left = len(self.state.characters) + 1

    def stop_sneaking(self, character: Character | None = None) -> None:
        """Somebody was noticed, or everybody."""
        if character:
            self.state.encounter.stealth.pop(character.id, None)
        else:
            self.state.encounter.stealth = {}

    def tire_of_sneaking(self) -> None:
        """One more story action has passed."""
        encounter = self.state.encounter
        if encounter.stealth and not encounter.stealth_left:
            encounter.stealth = {}
        encounter.stealth_left = max(0, encounter.stealth_left - 1)

    # --- creatures join ---------------------------------------------------

    def bring_in(self, monster_key: str, name: str | None = None, count: int = 1) -> str:
        """Creatures join the story; if that starts a fight, one side may surprise the other."""
        fresh = not self.state.encounter.order
        before = {e.id for e in self.living_enemies()}
        told = self.spawn_group(monster_key, name, count)
        joined = [e for e in self.living_enemies() if e.id not in before]
        met = self.meet(joined) if fresh and joined else ""
        return f"{told}. {met}" if met else told

    def meet(self, joined: list[Enemy]) -> str:
        """Compare Stealth and passive Perception for creatures of one kind."""
        encounter, monster = self.state.encounter, MONSTERS[joined[0].monster]
        names = ", ".join(e.name for e in joined)
        able = [
            c for c in self.state.characters.values()
            if c.status == "ok" and not INCAPACITATING & set(c.conditions)
        ]
        if encounter.stealth:
            unnoticed = [] if shining(self.state) else [
                c for c in able if encounter.stealth.get(c.id, 0) >= monster.perception
            ]
            # The rule for group checks: half of them are enough.
            caught = bool(unnoticed) and len(unnoticed) * 2 >= len(able)
            if caught:
                encounter.surprised = [*encounter.surprised, *(e.id for e in joined)]
            rolls = ", ".join(f"{c.name} {encounter.stealth.get(c.id, 'none')}" for c in able)
            if shining(self.state):
                rolls += ", and a light in the dark"
            return self.record(
                f"{names} {'taken by surprise' if caught else 'noticed the party coming'} "
                f"(passive perception {monster.perception} vs stealth: {rolls})",
                PASSED if caught else FAILED,
            )
        if self.human_dm and not self.lying_in_wait:
            return ""
        if not self.human_dm and self._expected(monster):
            return ""
        if monster.hiding.poses:
            return self._come_alive(names, monster.hiding, able)
        if not self.human_dm and monster.stealth is None:
            return ""
        skill = monster.initiative if monster.stealth is None else monster.stealth
        roll = roll_d20(skill, "none", self.rng)
        caught = [c for c in able if roll.total >= self.dimmed(passive_perception(c))]
        encounter.surprised = [
            *encounter.surprised, *(c.id for c in caught if c.id not in encounter.surprised)
        ]
        if caught:
            self._lie_low(joined, roll.total, len(able))
        who = ", ".join(c.name for c in caught)
        return self.record(
            f"An ambush by {names}: stealth {roll.breakdown} vs passive perception, "
            f"{who or 'nobody'} taken by surprise",
            FAILED if caught else PASSED,
        )

    def _lie_low(self, joined: list[Enemy], total: int, party: int) -> None:
        """Half of the ambushers, or one who is alone, are still out of sight as the fight
        begins. One against one they come out at once, like creatures that hide later."""
        if len(self.living_enemies()) == 1 and party == 1:
            return
        room = max(1, len(self.living_enemies()) // 2) - len(self.lost_from_sight())
        for enemy in joined[:max(0, room)]:
            enemy.hidden, enemy.spent = max(1, total), [*enemy.spent, TRIED]

    def _come_alive(self, names: str, hiding: Hiding, able: list[Character]) -> str:
        """What looked like an object was none: no roll, for nobody can tell the difference."""
        encounter = self.state.encounter
        caught = [c for c in able if not hiding.spot
                  or self.dimmed(passive_perception(c)) < hiding.spot]
        encounter.surprised = [
            *encounter.surprised, *(c.id for c in caught if c.id not in encounter.surprised)
        ]
        who = ", ".join(c.name for c in caught)
        needs = f" (passive perception {hiding.spot} to notice)" if hiding.spot else ""
        return self.record(
            f"An ambush by {names}, taken for {hiding.poses}{needs}: "
            f"{who or 'nobody'} taken by surprise",
            FAILED if caught else PASSED,
        )

    def _expected(self, monster: Monster) -> bool:
        """Whether the party knew that such a creature was about."""
        return self.looks_for_trouble or any(
            re.search(rf"\b{named(name.split()[-1])}\b", self.lately, re.IGNORECASE)
            for name in monster.called
        )

    def begin_hidden(self) -> None:
        """As the fight starts, whoever no creature has noticed is still out of sight."""
        encounter = self.state.encounter
        sharpest = max(MONSTERS[e.monster].perception for e in self.living_enemies())
        for character in self.state.characters.values():
            if (
                encounter.stealth.get(character.id, 0) >= sharpest and character.status == "ok"
                and not shining(self.state)
            ):
                character.effects = {**character.effects, "hidden": FIRST}
                self.record(f"{character.name} is still out of sight")
        encounter.stealth, encounter.stealth_left = {}, 0

    # --- what it is worth -------------------------------------------------

    def caught_out(self, target: Character | Companion) -> bool:
        """Whether the target was surprised and this is still the first round."""
        encounter = self.state.encounter
        return encounter.round <= 1 and target.id in encounter.surprised

    def opening(self, enemy: Enemy, target: Character | Companion) -> Advantage:
        """A doppelganger against those it surprised, an assassin against the slow."""
        traits, encounter = MONSTERS[enemy.monster].traits, self.state.encounter
        if traits.ambusher and self.caught_out(target):
            return "advantage"
        if not traits.assassinate or encounter.round > 1:
            return "none"
        owner = target.owner_id if isinstance(target, Companion) else target.id
        waiting = [entry.id for entry in encounter.order[encounter.current + 1:]]
        return "advantage" if owner in waiting else "none"

    def cheap_shot(
        self, enemy: Enemy, attack: Attack, target: Character | Companion, mode: Advantage,
        critical: bool,
    ) -> list[tuple[int, str]]:
        """More damage for a hit on someone surprised, or by a creature that fights dirty."""
        traits, parts = MONSTERS[enemy.monster].traits, []
        kind = attack.damage[0][1]
        if traits.surprise_attack and self.caught_out(target):
            extra = self._damage_roll([traits.surprise_attack], critical)
            self.record(f"{enemy.name} strikes before {target.name} is ready: {extra} more damage")
            parts.append((extra, kind))
        if (
            traits.sneak_attack and SNEAK not in enemy.spent
            and (mode == "advantage" or mode == "none" and self.has_backing(enemy))
        ):
            enemy.spent = [*enemy.spent, SNEAK]  # until its next turn
            extra = self._damage_roll([traits.sneak_attack], critical)
            self.record(f"{enemy.name} finds an opening: {extra} more damage")
            parts.append((extra, kind))
        return parts
