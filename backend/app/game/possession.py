"""A ghost that slips into a character and fights with their body.

While it is inside, the ghost cannot be reached: blows at it strike the body, with the
body's Armor Class and hit points. It leaves when the body drops, when a cleric turns it or
when nobody else is left to fight. Whoever resisted or was freed is safe from it from then on.

Simplified: friends hold back enough that the body is knocked out and stable, never killed.
Spells that catch an area pass it by, and only damage reaches it, no lasting spell. A ghost
never takes the last character who can act, since nobody would be left to play.
"""

import re

from app.game.state import (
    FAILED, HINDERS_ATTACKS, INCAPACITATING, PASSED, Affliction, Companion, Enemy, GameState,
)
from app.rules import items
from app.rules.blows import blow
from app.rules.character import Character, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage
from app.rules.monsters import Attack

POSSESSION = "Possession"
_INSIDE = re.compile(r" \(in .*\)$")


def possessor(state: GameState, character_id: str) -> Enemy | None:
    """The ghost that has this character's body, if one has."""
    return next((
        e for e in state.encounter.enemies if e.hp > 0 and e.possesses == character_id
    ), None)


def host_of(state: GameState, enemy: Enemy) -> Character | None:
    return state.characters.get(enemy.possesses) if enemy.possesses else None


class PossessionMixin:
    """The part of TurnContext about bodies that are not their owner's for a while."""

    def host(self, enemy: Enemy) -> Character | None:
        return host_of(self.state, enemy)

    def crowd(self) -> list[Enemy]:
        """Whom a spell over an area catches: not a friend with a ghost inside."""
        around = [e for e in self.foes() if not e.possesses]
        return [e for e in around if not self.at_peace(e)] or around

    def _proof_against(self, enemy: Enemy, target: Character) -> str:
        return f"{target.id}:{enemy.id}:{POSSESSION}"

    def _others_able(self, but: Character) -> bool:
        return any(
            c.id != but.id and c.status == "ok" and not INCAPACITATING & set(c.conditions)
            and possessor(self.state, c.id) is None for c in self.state.characters.values()
        )

    # --- going in -----------------------------------------------------------

    def possess(self, enemy: Enemy, target: Character | Companion) -> list[str]:
        """Spend its turn on slipping into someone; nothing if it cannot or has no use for it."""
        rule = MONSTERS[enemy.monster].possession
        if (
            rule is None or isinstance(target, Companion) or target.status != "ok"
            or self.is_stone(target) or possessor(self.state, target.id)
            or self._proof_against(enemy, target) in self.state.encounter.braved
            # Protection from Evil and Good keeps such creatures out.
            or any(MONSTERS[enemy.monster].kind in e.veiled_from
                   for _, e in self.spells_on(target.id))
            or not self._others_able(target)
            or POSSESSION in enemy.spent  # once a fight: with its recharge two ghosts were too much
        ):
            return []
        enemy.spent = [*enemy.spent, POSSESSION]
        start = len(self.log)
        self.record(f"{enemy.name} reaches into {target.name} to take their body")
        roll = self.check(target, rule.ability, save=True, foe=enemy, dc=rule.dc)
        saved = roll.total >= rule.dc
        self.record(
            f"{target.name} {rule.ability} save vs DC {rule.dc}: {roll.breakdown}, "
            f"{'success' if saved else 'failure'}", PASSED if saved else FAILED,
        )
        if saved:
            self._make_proof(enemy, target)
            return self.log[start:]
        target.set_condition("incapacitated", True)
        self._keep(Affliction(
            target_id=target.id, source_id=enemy.id, source=enemy.name, name=POSSESSION,
            conditions=["incapacitated"],
        ))
        self.record(f"{enemy.name} vanishes into {target.name} and controls their body", FAILED)
        enemy.possesses, enemy.prone = target.id, False
        enemy.name = f"{enemy.name} (in {target.name})"
        self.test_concentration(target)
        return self.log[start:]

    def _make_proof(self, enemy: Enemy, target: Character) -> None:
        encounter = self.state.encounter
        encounter.braved = [*encounter.braved, self._proof_against(enemy, target)]

    # --- inside -------------------------------------------------------------

    def act_through(
        self, enemy: Enemy, target: Character | Companion, advantage: Advantage
    ) -> str:
        """It strikes with the body's own strength and weapon, but without the training."""
        host = self.host(enemy)
        if target is host:
            raise RuleError(f"{enemy.name} does not attack the body it is in")
        weapon = next((i for i in host.items if i.item_type == "weapon"), None)
        strike = blow(host, weapon)
        ability = strike.ability if weapon else "str"
        bonus = host.modifier(ability) + strike.power.bonus
        kind = strike.power.blade or items.damage_type(
            str(weapon.properties.get("weapon", weapon.name)).replace("_", " ")
        ) if weapon else "bludgeoning"
        dice = str(weapon.properties.get("damage", "1d4")) if weapon else "1"
        added = max(bonus, 0 if dice == "1" else -1)
        damage = [(f"{dice}{added:+d}" if added else dice, kind or "")]
        if strike.power.extra and not strike.power.against:
            damage.append((strike.power.extra[0], strike.power.extra[1] or kind or ""))
        self.record(f"{enemy.name} turns {host.name}'s body against {target.name}")
        return " ".join(self.strike(
            enemy, Attack(strike.name, bonus, tuple(damage), melee=not strike.ranged,
                          ranged=strike.ranged), target,
            "disadvantage" if HINDERS_ATTACKS & set(host.conditions) else advantage,
            f" with {strike.name}",
        ))

    def hurt_host(
        self, host: Character, amount: int, damage_type: str | None, magical: bool
    ) -> str:
        """Friends stop in time: nobody dies of this, or even has to fight for their life."""
        if not host.hp:
            return f"{host.name} is down already"
        amount, _ = self.lessened(host, [(amount, damage_type or "")], magical)
        amount = min(amount, host.hp + host.temp_hp)
        told = host.take_damage(amount)
        if host.hp:
            return told
        host.stabilize()
        return f"{host.name} takes {amount} damage and is knocked out, but not dying"

    # --- and out again ------------------------------------------------------

    def leave_body(self, enemy: Enemy) -> None:
        host, name = self.host(enemy), _INSIDE.sub("", enemy.name)
        enemy.possesses, enemy.name = "", name
        for affliction in list(self.state.encounter.afflictions):
            if affliction.name == POSSESSION and affliction.source_id == enemy.id:
                self._free(affliction)
        if host:
            self._make_proof(enemy, host)
            self.record(f"{name} leaves {host.name}'s body", PASSED)

    def drive_out(self) -> None:
        """A body that dropped is of no more use to a ghost, and a ghost that is gone holds
        nobody."""
        for enemy in self.living_enemies():
            host = self.host(enemy)
            if enemy.possesses and (host is None or not host.hp or enemy.turned):
                self.leave_body(enemy)
        inside = {e.id for e in self.living_enemies() if e.possesses}
        for affliction in list(self.state.encounter.afflictions):
            if affliction.name == POSSESSION and affliction.source_id not in inside:
                self._free(affliction)

    def tire_of_body(self, enemy: Enemy) -> None:
        """As its turn begins: nobody else is left whom it could fight with this body."""
        host = self.host(enemy)
        if host and not self._others_able(host):
            self.leave_body(enemy)
