"""Opportunity attacks. There are no positions, so "it was fighting hand to hand and gets
away" stands for leaving somebody's reach: a creature that slips off to hide or runs in
fear, and a party member who is caught while the party flees."""

from app.game.state import INCAPACITATING, UNARMED, Enemy
from app.game.talents import close_weapon
from app.rules.blows import blow
from app.rules.character import Character
from app.rules.data import MONSTERS


class OpeningsMixin:
    """The part of TurnContext about strikes at those who turn their backs."""

    def as_it_leaves(self, enemy: Enemy) -> None:
        """Whoever it was fighting hand to hand may strike at it once."""
        foe = self.state.characters.get(enemy.facing)
        if not (enemy.engaged and foe and self.may_answer(foe, enemy)):
            return
        weapon = self.berserk_with(foe) or close_weapon(foe)
        fist = blow(foe, None)
        if (
            weapon is not None and blow(foe, weapon).ranged
            or weapon is None and not (fist.monk or fist.claws)  # a bare fist is not worth it
            # Nobody gives up a hiding place, or burns themselves, without being asked.
            or self.unseen(foe) or self.under(foe.id, "turns_away")
            or MONSTERS[enemy.monster].traits.searing
            or not self.reacts(foe, "opportunity", f"{enemy.name} turns away from {foe.name}")
        ):
            return
        self.react(foe)
        self.record(f"{foe.name} strikes at {enemy.name} as it turns away")
        self.strike_out_of_turn(foe, enemy, weapon.id if weapon else UNARMED)

    def leave_party_openings(self, caught: list[Character]) -> None:
        """The party runs: each creature that fights hand to hand strikes once at somebody
        who did not get clear."""
        for enemy in list(self.living_enemies()):
            around = [c for c in caught if c.hp > 0 and c.status == "ok"]
            reach = [a for a in MONSTERS[enemy.monster].attacks if a.melee]
            if not around:
                return
            if (
                not enemy.engaged or enemy.reacted or not reach or enemy.hidden
                or enemy.possesses or enemy.turned or self.under(enemy.id, "loses_turn")
                or self.under(enemy.id, "lifts")
            ):
                continue
            target = next((c for c in around if c.id == enemy.facing), None) or (
                around[self.die(len(around)) - 1])
            if INCAPACITATING & set(target.conditions) and self.is_stone(target):
                continue
            enemy.reacted = True
            self.strike(enemy, reach[0], target, "none", " on the run")
