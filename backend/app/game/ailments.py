"""Harm that lasts: drained life, stone, bleeding wounds, diseases and curses.

Each one is an `Affliction` that says what it does and what ends it. What a character loses
by them (maximum hit points, Strength, healing) is never counted up along the way: `weigh`
works it out from the afflictions, so that ending one gives back exactly what it took.
"""

from app.game.state import FAILED, PASSED, Affliction, Enemy, GameState
from app.rules.character import Character, RuleError
from app.rules.riders import Rider

CLEAN_FROM = 3  # the level from which a paladin catches no disease
MISSED_BY_FAR = 5
UNHEALING = {"all": "cannot regain hit points", "natural": "only magic can heal it"}


def weigh(state: GameState) -> None:
    """Bring everyone's numbers in line with what they suffer from now."""
    for character in state.characters.values():
        mine = [a for a in state.encounter.afflictions if a.target_id == character.id]
        blocked = {a.unhealing for a in mine}
        character.suffer(
            sum(a.drained for a in mine), sum(a.weakened for a in mine),
            next((kind for kind in UNHEALING if kind in blocked), ""),
        )


def told(state: GameState, character_id: str) -> list[str]:
    """The harm on someone, for the Dungeon Master."""
    lines = []
    for harm in state.encounter.afflictions:
        if harm.target_id == character_id and harm.rouses:
            lines.append(f"charmed by {harm.source}")
        if harm.target_id != character_id or not harm.harm:
            continue
        name = "turned to stone" if "petrified" in harm.conditions else harm.name
        notes = [
            f"maximum HP lowered by {harm.drained}" if harm.drained else "",
            UNHEALING.get(harm.unhealing, ""),
        ]
        notes = ", ".join(filter(None, notes))
        lines.append(f"{name} ({notes})" if notes else name)
    return lines


def more_dice(dice: str, change: int) -> str:
    """"2d6" and 1 make "3d6"; "" once none are left."""
    count, sides = dice.split("d")
    left = int(count) + change
    return f"{left}d{sides}" if left > 0 else ""


class AilmentsMixin:
    """The part of TurnContext about harm that outlasts a hit."""

    def suffering(self, target: Character, *kinds: str) -> list[Affliction]:
        return [
            a for a in self.state.encounter.afflictions
            if a.target_id == target.id and a.harm in kinds
        ]

    def is_stone(self, target: Character) -> bool:
        return "petrified" in target.conditions

    def prey(self) -> list[str]:
        """Whom creatures attack: those standing and within reach, but not statues, nor
        whoever has one of them inside."""
        taken = {e.possesses for e in self.living_enemies()}
        return [
            c.id for c in self.present()
            if not self.is_stone(c) and c.id not in taken
        ] + [c.id for c in self.state.companions]

    # --- how it begins ----------------------------------------------------

    def sicken(
        self, enemy: Enemy, rider: Rider, target: Character, damage: int = 0
    ) -> list[str]:
        """What a hit, a gaze or a breath brings that lasts."""
        if self.is_stone(target) or rider.harm == "drain" and not damage:
            return []
        known = next((
            a for a in self.suffering(target, rider.harm)
            if a.name == rider.name or rider.harm in ("stone", "disease")
        ), None)
        if known and rider.harm == "wound":  # each further blow tears it open
            known.dice = more_dice(known.dice, int(rider.dice.split("d")[0]))
            return [self.record(f"{target.name}'s {rider.name} grows worse", FAILED)]
        if known and rider.harm not in ("drain", "weaken"):
            return []
        if rider.harm == "disease" and target.class_name == "paladin" and (
            target.level >= CLEAN_FROM
        ):
            return [self.record(f"No disease takes hold of {target.name}", PASSED)]
        lines, total = [], 0
        if rider.ability:
            saved, total, lines = self._withstand(target, rider.ability, rider.dc, enemy)
            if saved:
                return lines
        if rider.harm == "drain":
            return lines + self._take(enemy, rider, target, known, drained=damage)
        if rider.harm == "weaken":
            lost = self._roll(rider.dice).total
            return lines + self._take(enemy, rider, target, known, weakened=lost)
        affliction = Affliction(
            target_id=target.id, source_id=enemy.id, source=enemy.name, harm=rider.harm,
            name=rider.name, conditions=list(rider.conditions), lasts=rider.lasts,
            dc=rider.stanch or rider.dc, dice=rider.dice, unhealing=rider.unhealing,
            hinders=rider.hinders,
        )
        for condition in rider.conditions:
            target.set_condition(condition, True)
        self._keep(affliction)
        if rider.harm == "stone":
            if rider.at_once and total <= rider.dc - MISSED_BY_FAR:
                return lines + self.petrify(affliction)
            affliction.ability = rider.ability  # once more, as its next turn ends
            line = f"{target.name} begins to turn to stone"
        elif rider.harm == "wound":
            line = f"{target.name} bleeds from an {rider.name}"
        elif rider.harm == "curse":
            line = f"{target.name} is cursed: {rider.name}"
        else:
            line = f"{target.name} has caught a disease"
        return [*lines, self.record(line, FAILED), *self.test_concentration(target)]

    def _withstand(
        self, target: Character, ability: str, dc: int, foe: Enemy | None = None
    ) -> tuple[bool, int, list[str]]:
        roll = self.check(target, ability, save=True, foe=foe, dc=dc)
        saved = roll.total >= dc
        return saved, roll.total, [self.record(
            f"{target.name} {ability} save vs DC {dc}: {roll.breakdown}, "
            f"{'success' if saved else 'failure'}", PASSED if saved else FAILED,
        )]

    def _take(
        self, enemy: Enemy, rider: Rider, target: Character, known: Affliction | None,
        drained: int = 0, weakened: int = 0,
    ) -> list[str]:
        """Life or Strength is gone until a rest. Without any left, so is its owner."""
        if known is None:
            known = Affliction(
                target_id=target.id, source=enemy.name, harm=rider.harm, name=rider.name,
                lasts=rider.lasts,
            )
            self._keep(known)
        known.drained += drained
        known.weakened += weakened
        what = f"maximum HP falls by {drained}" if drained else f"Strength falls by {weakened}"
        return [self.record(f"{target.name}'s {what}", FAILED), *self.settle_harm(target)]

    def settle_harm(self, target: Character) -> list[str]:
        """After harm grew: it may be more than its victim has to give."""
        mine = [a for a in self.state.encounter.afflictions if a.target_id == target.id]
        full = target.max_hp + target.drained
        spent = sum(a.drained for a in mine) >= full or (
            sum(a.weakened for a in mine) >= target.abilities["str"]
        )
        weigh(self.state)
        if not spent or target.status == "dead":
            return []
        target.die()
        return [
            self.record(f"Nothing is left of {target.name}'s strength to live", FAILED),
            *self.test_concentration(target),
        ]

    # --- stone ------------------------------------------------------------

    def petrify(self, affliction: Affliction) -> list[str]:
        target = self.state.characters[affliction.target_id]
        for condition in affliction.conditions:
            target.set_condition(condition, False)
        affliction.conditions, affliction.ability = ["petrified"], ""
        target.set_condition("petrified", True)
        return [
            self.record(f"{target.name} turns to stone", FAILED),
            *self.test_concentration(target),
        ]

    def gaze(self, enemy: Enemy, rider: Rider | None, target) -> list[str]:
        """A basilisk or medusa meets the eyes of whoever it is about to attack."""
        if rider is None or not isinstance(target, Character):
            return []
        blind = any(e.condition == "blinded" for _, e in self.spells_on(enemy.id))
        if blind or "blinded" in target.conditions or self.is_stone(target) or (
            self.suffering(target, "stone")
        ):
            return []
        return [self.record(f"{target.name} meets the gaze of {enemy.name}"),
                *self.sicken(enemy, rider, target)]

    def turn_or_shake_off(self) -> None:
        """The fight is over: whoever was turning to stone makes the last saving throw,
        and a poison that was drunk does no more damage."""
        for affliction in list(self.state.encounter.afflictions):
            target = self.state.characters.get(affliction.target_id)
            if affliction.harm == "stone" and affliction.ability and target:
                self.resist_stone(target, affliction)
            elif affliction.harm == "poison":
                affliction.dice = ""  # no more turns for it to work in

    def resist_stone(self, target: Character, affliction: Affliction) -> None:
        if self._withstand(target, affliction.ability, affliction.dc)[0]:
            self._free(affliction)
            self.record(f"{target.name} shakes off the stone", PASSED)
        else:
            self.petrify(affliction)

    def leave_statues(self) -> None:
        """Creatures lose interest once everyone still standing is stone."""
        party = self.state.characters.values()
        standing = [c for c in party if c.hp > 0]
        if standing and all(self.is_stone(c) for c in standing) and self.living_enemies() and (
            not any(c.status == "dying" for c in party)
        ):
            self.end_encounter("Only stone is left to fight, and the creatures wander off")

    # --- wounds and poison that go on ---------------------------------------

    def bleed(self, character: Character) -> None:
        """What wounds, and a poison that was drunk, cost as a turn begins."""
        for affliction in self.suffering(character, "wound", "poison"):
            if not character.hp or not affliction.dice:
                continue
            kind = "poison" if affliction.harm == "poison" else ""
            outcome, amount = self.harm(character, [(self._roll(affliction.dice).total, kind)])
            self.record(f"{affliction.name.capitalize()}: {outcome}", FAILED)
            self.aftermath(character, amount)

    def stanch(self, target: Character) -> str:
        """The action to close a wound, one's own or a companion's."""
        actor = self.actor
        self.act_freely()
        wounds = self.suffering(target, "wound")
        if not wounds:
            raise RuleError(f"{target.name} has no wound that needs stanching")
        self._use_action()
        roll = self.check(actor, "medicine", dc=wounds[0].dc)
        closed = roll.total >= wounds[0].dc
        self.action_used = True
        line = self.record(
            f"{actor.name} medicine check to stanch the wound vs DC {wounds[0].dc}: "
            f"{roll.breakdown}, {'success' if closed else 'failure'}",
            PASSED if closed else FAILED,
        )
        return line + self.close_wounds(target) if closed else line

    def close_wounds(self, target: Character) -> str:
        """Magical healing does it too."""
        wounds = self.suffering(target, "wound")
        for wound in wounds:
            self._free(wound)
        return ". " + self.record(f"{target.name} stops bleeding", PASSED) if wounds else ""

    # --- how it ends --------------------------------------------------------

    def cure(self, target: Character, *kinds: str, one: bool = False) -> list[str]:
        """End harm of these kinds, or the first of it."""
        lines = []
        for affliction in self.suffering(target, *kinds)[:1 if one else None]:
            self._free(affliction)
            lines.append(self.record(f"{target.name} is free of the {affliction.name}", PASSED))
        return lines

    def neutralize_poison(self, target: Character) -> bool:
        """End what poisons someone, unless it is a disease. Whether there was anything."""
        if "poisoned" not in target.conditions:
            return False
        ill = [a for a in self.suffering(target, "disease") if "poisoned" in a.conditions]
        others = [
            a for a in self.state.encounter.afflictions
            if a.target_id == target.id and "poisoned" in a.conditions and a not in ill
        ]
        for affliction in others:
            self._free(affliction)
        if not ill:
            target.set_condition("poisoned", False)
        return bool(others) or not ill

    def lay_hands(self, target: Character) -> None:
        """A paladin's touch ends one disease or one poison."""
        if not self.cure(target, "disease", one=True):
            if not self.neutralize_poison(target):
                raise RuleError(f"{target.name} has no disease or poison to cure")
            self.record(f"{target.name} is no longer poisoned", PASSED)

    def endure_night(self, resting: list[Character]) -> None:
        """After a long rest: diseases and curses are thrown off, or eat deeper."""
        for character in resting:
            for affliction in self.suffering(character, "disease", "curse"):
                if affliction.lasts != "cured" or character.status == "dead":
                    continue
                if self._withstand(character, "con", affliction.dc)[0]:
                    self._free(affliction)
                    self.record(f"{character.name} throws off the {affliction.name}", PASSED)
                elif affliction.dice:
                    lost = self._roll(affliction.dice).total
                    affliction.drained += lost
                    self.record(f"The {affliction.name} lowers {character.name}'s "
                                f"maximum HP by {lost}", FAILED)
                    self.settle_harm(character)
