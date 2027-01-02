"""What some magic weapons do to a creature besides damage: they topple giants, destroy or
frighten the undead, leave bleeding wounds, steal life, or slay. Which weapon does what is
`Power.deed` in `rules/gear.py`.
"""

from app.game.state import FAILED, PASSED, ActiveSpell, Enemy
from app.rules.character import Item, RuleError
from app.rules.data import MONSTERS
from app.rules.gear import SLAYING, Power, slays
from app.rules.spell_effects import DEEDS

DEED_DC = 15  # the same in all these texts
FRAIL = 25  # hit points at which a Mace of Disruption destroys
DOOMED = 100  # below this the Nine Lives Stealer slays
SOULLESS = frozenset({"construct", "undead"})


def mend(enemy: Enemy, amount: int) -> int:
    """A creature regains hit points, but not those a Sword of Wounding took."""
    top = max(enemy.hp, enemy.max_hp - enemy.unhealing)
    before, enemy.hp = enemy.hp, min(top, enemy.hp + amount)
    return enemy.hp - before


class DeedsMixin:
    """The part of TurnContext about the deeds of magic weapons."""

    def leave(self, target: Enemy, key: str, source: str) -> str:
        """Put something lasting on a creature that an item did to it ("" if immune)."""
        effect, monster = DEEDS[key], MONSTERS[target.monster]
        if effect.condition in monster.condition_immunities:
            return ""
        self.replace_effect(key, [target.id])
        self.state.spells = [*self.state.spells, ActiveSpell(
            spell=key, potion=source, caster_id=self.actor_id, targets=[target.id],
            rounds=effect.rounds,
        )]
        return self.record(f"{target.name} is {effect.tag}", PASSED)

    def withstands(self, target: Enemy, ability: str) -> bool:
        saved, total, note = self.enemy_save(target, ability, DEED_DC)
        self.record(
            f"{target.name} {ability} save vs DC {DEED_DC}: {total}{note}, "
            f"{'success' if saved else 'failure'}", FAILED if saved else PASSED)
        return saved

    def do_deed(
        self, target: Enemy, weapon: Item, power: Power, critical: bool, before: int
    ) -> None:
        """After a hit and its extra damage. `before`: the target's hit points ahead of it."""
        if not power.deed or self.host(target):  # a friend's body, with a ghost in it
            return
        kind = MONSTERS[target.monster].kind
        if power.against and kind not in power.against:
            return
        if power.deed == "wound":
            self._wound(target, weapon, before)
        elif power.deed == "steal":
            self._steal_life(target, weapon, kind)
        elif target.hp <= 0:
            return
        elif power.deed == "topple":
            if (not target.prone
                    and "prone" not in MONSTERS[target.monster].condition_immunities
                    and not self.withstands(target, "str")):
                target.prone = True
                self.record(f"{target.name} falls prone", PASSED)
        elif power.deed == "disrupt" and target.hp <= FRAIL:
            if self.withstands(target, "wis"):
                self.leave(target, "dread", weapon.name)
            else:
                self.slay(target, "is destroyed")
        elif power.deed == "slay" and critical and before < DOOMED and kind not in SOULLESS:
            if weapon.charges_left and not self.withstands(target, "con"):
                self._spend_charges(weapon, 1)
                self.slay(target, "is slain: the sword tears its life away")

    def slay(self, target: Enemy, how: str) -> None:
        target.hp = 0
        self.record(f"{target.name} {how}{self.fallen(target)}", PASSED)

    def _wound(self, target: Enemy, weapon: Item, before: int) -> None:
        target.unhealing += max(0, before - target.hp)
        if target.hp > 0 and not self.wounded:  # once a turn
            self.wounded = True
            target.wounds += 1
            self.record(f"{weapon.name} leaves a bleeding wound", PASSED)

    def _steal_life(self, target: Enemy, weapon: Item, kind: str) -> None:
        if self.natural != 20 or kind in SOULLESS:
            return
        drained = self._damage_roll(["3d6"], False)
        defence = MONSTERS[target.monster].defence("necrotic", True)
        dealt = {"immune": 0, "resistant": drained // 2, "vulnerable": drained * 2}.get(
            defence, drained)
        if target.hp > 0:
            hurt = self._hurt_enemy(target, drained, "necrotic", magical=True, critical=True)
            self.record(f"{weapon.name}: {hurt}", PASSED)
        if self.actor.gain_temp_hp(dealt):
            self.record(f"{self.actor.name} has {dealt} temporary HP", PASSED)

    def lose_blood(self, enemy: Enemy) -> None:
        """As a creature's turn begins: every wound costs 1d4, and a save closes them all."""
        if not enemy.wounds or enemy.hp <= 0:
            return
        before = enemy.hp
        lost = self._damage_roll([f"{enemy.wounds}d4"], False)
        self.record(
            f"{enemy.name} bleeds: {self._hurt_enemy(enemy, lost, 'necrotic', magical=True)}",
            PASSED)
        enemy.unhealing += max(0, before - enemy.hp)
        if enemy.hp > 0 and self.withstands(enemy, "con"):
            enemy.wounds = 0
            self.record(f"{enemy.name}'s wounds close")

    # --- arrows of slaying --------------------------------------------------

    def nock(self, arrow_ref: str, weapon: Item | None, target: Enemy) -> Item:
        """Check that this arrow fits the bow and the target, before anything is spent."""
        arrow = self.actor.find_item(arrow_ref)
        kind, bow = slays(arrow.name), str(weapon.properties.get("weapon", "")) if weapon else ""
        if not kind:
            raise RuleError(f"{arrow.name} is no arrow of slaying for a known kind of creature")
        if bow not in ("longbow", "shortbow"):
            raise RuleError(f"{arrow.name} needs a longbow or a shortbow")
        if self.host(target) or MONSTERS[target.monster].kind != kind:
            raise RuleError(f"{arrow.name} is not meant for {target.name}")
        return arrow

    def slay_with(self, arrow: Item, target: Enemy) -> list[str]:
        """Its extra damage uses the arrow up. One that misses is picked up again."""
        self.actor.remove_item(arrow.id)
        saved, total, note = self.enemy_save(target, "con", SLAYING.dc)
        damage = self._roll(SLAYING.dice).total // (2 if saved else 1)
        harmed = self._hurt_enemy(target, damage, SLAYING.kind, magical=True)
        return [self.record(
            f"{target.name} con save {total} vs DC {SLAYING.dc}: "
            f"{'success' if saved else 'failure'}{note}. Arrow of Slaying: {harmed}", PASSED)]
