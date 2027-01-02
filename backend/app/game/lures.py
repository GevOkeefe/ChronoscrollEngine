"""Creatures that charm a character, sing to several, kiss, or stare the life out of them.

A charm is an `Affliction` with `rouses` set: it names the creature its victim will not harm.
It ends with a saving throw after each turn or after harm, when an ally shakes its victim, or
once the creature falls or cannot act. Where the official power would end a fight by itself
it is milder here; docs/guide/monsters.md lists every difference.
"""

from app.game.deeds import mend
from app.game.state import (
    FAILED, INCAPACITATING, PASSED, Affliction, Companion, Enemy, _combine,
)
from app.rules.character import Character, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage
from app.rules.lures import Lure
from app.rules.riders import Rider

CHARM_PROOF = {"elf", "half_elf"}  # Fey Ancestry: advantage against being charmed
SONG_CHARMS = ["charmed", "incapacitated"]


class LuresMixin:
    """The part of TurnContext about charms, and whom the charmed will not harm."""

    # --- whom the charmed spare ---------------------------------------------

    def charms_on(self, target: Character) -> list[Affliction]:
        return [
            a for a in self.state.encounter.afflictions
            if a.target_id == target.id and a.rouses
        ]

    def spares(self, character: Character, enemy: Enemy) -> bool:
        return any(a.source_id == enemy.id for a in self.charms_on(character))

    def foe(self, ref: str) -> Enemy:
        """The enemy the acting character goes for, unless it hides or has charmed them."""
        enemy = self.enemy(ref)
        if enemy.ethereal:
            raise RuleError(
                f"{enemy.name} is on the Ethereal Plane, out of reach until it comes back")
        if enemy.hidden:
            raise RuleError(
                f"{enemy.name} is out of sight: search for it with a Perception check")
        if self.spares(self.actor, enemy):
            raise RuleError(f"{self.actor.name} is charmed by {enemy.name} and will not harm it")
        return enemy

    def foes(self) -> list[Enemy]:
        """Every enemy in sight that the acting character is willing to harm."""
        return [e for e in self.in_sight() if not self.spares(self.actor, e)]

    # --- what a creature does -----------------------------------------------

    def whom(self, enemy_id: str, chosen: str) -> str:
        """Whom a creature goes for by itself: the one in its power, or just not them."""
        enemy = self.enemy(enemy_id)
        lures, prey = MONSTERS[enemy.monster].lures, self.prey()
        mine = [
            a.target_id for a in self.state.encounter.afflictions
            if a.source_id == enemy.id and a.rouses and a.target_id in prey
        ]
        if mine and (lures.kiss or lures.charm.willing):
            return mine[0]
        if chosen in mine and not lures.charm.song:
            others = [i for i in prey if i not in mine]
            return others[self.die(len(others)) - 1] if others else chosen
        if lures.glare:
            return next((
                c.id for c in self.state.characters.values()
                if self._can_glare(enemy, lures.glare, c)
            ), chosen)
        return chosen

    def lure(self, enemy: Enemy, target: Character | Companion) -> list[str]:
        """Spend its turn on such a power: what happened, or nothing if it has no use for it."""
        lures = MONSTERS[enemy.monster].lures
        if isinstance(target, Character):
            if lures.kiss and self.spares(target, enemy):
                return self._kiss(enemy, lures.kiss, target)
            if lures.glare and self._can_glare(enemy, lures.glare, target):
                return self._glare(enemy, lures.glare, target)
        if lures.charm is None:
            return []
        if lures.charm.song:
            return self._sing(enemy, lures.charm, target)
        busy = any(a.source_id == enemy.id and a.rouses for a in self.state.encounter.afflictions)
        if busy or not self._open_to_lure(enemy, lures.charm, target):
            return []
        self.record(f"{enemy.name} uses {lures.charm.name} on {target.name}")
        return [self.log[-1], *self._charm(enemy, lures.charm, target)]

    def _open_to_lure(self, enemy: Enemy, lure: Lure, target: Character | Companion) -> bool:
        """Companions are left alone; some characters are safe or under a charm already."""
        kind = MONSTERS[enemy.monster].kind
        return (
            not isinstance(target, Companion) and target.hp > 0 and not self.is_stone(target)
            and "charmed" not in target.conditions
            and _proof(target, enemy, lure.name) not in self.state.encounter.braved
            and not (lure.seen and "blinded" in target.conditions)
            and not (lure.song and "deafened" in target.conditions)
            # Protection from Evil and Good keeps such creatures out of one's mind.
            and not any(kind in e.veiled_from for _, e in self.spells_on(target.id))
        )

    def _brave(self, target: Character, enemy: Enemy, name: str) -> None:
        encounter = self.state.encounter
        encounter.braved = [*encounter.braved, _proof(target, enemy, name)]

    def _resist_lure(
        self, target: Character, enemy: Enemy | None, ability: str, dc: int, charm: bool = True
    ) -> bool:
        """The saving throw, with what helps against charms."""
        modes: list[Advantage] = []
        if charm and target.race in CHARM_PROOF:
            modes.append("advantage")
        # Cast on someone charmed already, Protection from Evil and Good helps to resist.
        if charm and enemy and any(
            MONSTERS[enemy.monster].kind in e.veiled_from for _, e in self.spells_on(target.id)
        ):
            modes.append("advantage")
        roll = self.check(
            target, ability, _combine(*modes), save=True, spell=True, foe=enemy, dc=dc)
        saved = roll.total >= dc
        self.record(
            f"{target.name} {ability} save vs DC {dc}: {roll.breakdown}, "
            f"{'success' if saved else 'failure'}", PASSED if saved else FAILED,
        )
        return saved

    def _charm(self, enemy: Enemy, lure: Lure, target: Character) -> list[str]:
        start = len(self.log)
        if self._resist_lure(target, enemy, lure.ability, lure.dc):
            self._brave(target, enemy, lure.name)
            return self.log[start:]
        conditions = SONG_CHARMS if lure.song else ["charmed"]
        for condition in conditions:
            target.set_condition(condition, True)
        self._keep(Affliction(
            target_id=target.id, source_id=enemy.id, source=enemy.name, name=lure.name,
            conditions=list(conditions), ability=lure.ability, dc=lure.dc,
            rouses="others" if lure.song else "any",
        ))
        what = "listens spellbound to" if lure.song else "is charmed by"
        self.record(f"{target.name} {what} {enemy.name}", FAILED)
        self.test_concentration(target)
        return self.log[start:]

    def _sing(
        self, enemy: Enemy, lure: Lure, target: Character | Companion
    ) -> list[str]:
        """A harpy's song, once a fight. It never holds more than half of the party, rounded
        up, however many harpies sing."""
        if lure.name in enemy.spent or self.under(enemy.id, "silenced"):
            return []
        standing = [
            c for c in self.present() if not self.is_stone(c)
        ]
        enthralled = [c for c in standing if any(a.rouses == "others" for a in self.charms_on(c))]
        room = (len(standing) + 1) // 2 - len(enthralled)
        around = [c for c in standing if self._open_to_lure(enemy, lure, c)]
        if room < 1 or not around:
            return []
        enemy.spent = [*enemy.spent, lure.name]
        start = len(self.log)
        self.record(f"{enemy.name} sings: {lure.name}")
        # Whoever it was about to attack hears it, and of the others whoever chance picks.
        reached = [c for c in around if c is target]
        others = [c for c in around if c is not target]
        while others and len(reached) < room:
            reached.append(others.pop(self.die(len(others)) - 1))
        for character in reached:
            self._charm(enemy, lure, character)
        return self.log[start:]

    def _kiss(self, enemy: Enemy, lure: Lure, target: Character) -> list[str]:
        """Damage that also lowers the maximum. Nobody falls from a single kiss: above half
        of their hit points, it leaves them with 1. And nobody is killed outright, which the
        lowered maximum would make all too easy."""
        start = len(self.log)
        self.record(f"{enemy.name} uses {lure.name} on {target.name}")
        saved = self._resist_lure(target, enemy, lure.ability, lure.dc, charm=False)
        amount = self._roll(lure.dice).total // (2 if saved else 1)
        spared = 2 * target.hp > target.max_hp + target.drained
        amount = min(amount, target.hp + target.temp_hp - spared)
        before = target.hp
        outcome, amount = self.harm(target, [(amount, lure.damage_type)], magical=True)
        self.record(f"{lure.name}: {outcome}", FAILED)
        if target.hp:
            self.sicken(enemy, Rider(harm="drain", name="drained life", lasts="day"), target,
                        before - target.hp)
        self.aftermath(target, amount, enemy.id)
        return self.log[start:]

    def _can_glare(self, enemy: Enemy, lure: Lure, target: Character) -> bool:
        return (
            target.hp > 1 and "frightened" in target.conditions
            and "blinded" not in target.conditions and not self.is_stone(target)
            and _proof(target, enemy, lure.name) not in self.state.encounter.braved
        )

    def _glare(self, enemy: Enemy, lure: Lure, target: Character) -> list[str]:
        """Half of what is left, and only once for each character."""
        start = len(self.log)
        self.record(f"{enemy.name} uses {lure.name} on {target.name}")
        self._brave(target, enemy, lure.name)
        if not self._resist_lure(target, enemy, lure.ability, lure.dc, charm=False):
            amount = target.hp // 2
            self.record(f"{lure.name}: {target.take_damage(amount)}", FAILED)
            self.aftermath(target, amount, enemy.id)
        return self.log[start:]

    # --- a vampire's grip and bite ------------------------------------------

    def can_bite(self, enemy: Enemy, target: Character | Companion) -> bool:
        """It bites only those who cannot resist, or under its charm do not want to."""
        monster = MONSTERS[enemy.monster]
        if monster.bite is None or isinstance(target, Companion) or self.is_stone(target):
            return False
        willing = monster.lures.charm and self.spares(target, enemy)
        helpless = {"restrained", *INCAPACITATING} & set(target.conditions)
        return bool(willing or helpless or self.prey_of(enemy) == target.id)

    def would_grab(self, enemy: Enemy, rider: Rider | None, target: Character | Companion) -> bool:
        """Whether a hit takes hold of its victim instead of hurting them."""
        return bool(
            rider and rider.grabs and isinstance(target, Character) and target.hp > 0
            and not self.is_stone(target) and not self.can_bite(enemy, target)
            and self.prey_of(enemy) is None
        )

    def feed(self, enemy: Enemy, target: Character, amount: int) -> list[str]:
        """A bite heals the vampire by half of the life it drains. Then it lets go."""
        lines = []
        if enemy.hp and (healed := mend(enemy, amount // 2)):
            lines.append(self.record(f"{enemy.name} drinks and regains {healed} HP", FAILED))
        for grip in list(self.state.encounter.afflictions):
            if grip.source_id == enemy.id and grip.target_id == target.id and grip.escape_dc:
                self._free(grip)
                lines.append(self.record(f"{enemy.name} lets go of {target.name}", PASSED))
        return lines

    # --- the ways out -------------------------------------------------------

    def shake_off(self, target: Character, charm: Affliction) -> bool:
        """One more saving throw against a charm. Whoever makes it is safe from then on."""
        enemy = next(
            (e for e in self.state.encounter.enemies if e.id == charm.source_id), None)
        if not self._resist_lure(target, enemy, charm.ability, charm.dc):
            # Said outright: small models read a bare "failure" as the charm breaking.
            self.record(f"{target.name} is still charmed by {charm.source}", FAILED)
            return False
        self._free(charm)
        if enemy:
            self._brave(target, enemy, charm.name)
        self.record(f"{target.name} is no longer charmed by {charm.source}", PASSED)
        return True

    def startle(self, target: Character, by: str = "") -> list[str]:
        """Harm brings the charmed to their senses; a harpy's own claws do not."""
        start = len(self.log)
        for charm in self.charms_on(target):
            if target.hp and not (charm.rouses == "others" and by == charm.source_id):
                self.shake_off(target, charm)
        return self.log[start:]


def _proof(target: Character, enemy: Enemy, name: str) -> str:
    return f"{target.id}:{enemy.monster}:{name}"
