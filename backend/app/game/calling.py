"""Creatures that magic items call, and how any companion joins the party.

What each item calls is data in `rules/calling.py`.
"""

from uuid import uuid4

from app.game.magic import concentration_of, tidy
from app.game.state import (
    FAILED, MAX_LIVING_ENEMIES, PASSED, ActiveSpell, Command, Companion,
)
from app.rules.calling import obeyed
from app.rules.character import Character, Item, RuleError
from app.rules.data import MONSTERS
from app.rules.monsters import ALL_MONSTERS
from app.rules.spell_effects import COMMAND

ANGRY_FOR = 6  # an efreeti vanishes as its sixth turn would begin
MAX_COMPANIONS = 16  # in the whole party


class CallingMixin:
    """The part of TurnContext about companions that arrive and leave."""

    def join(
        self, owner: Character, monster: str, name: str, kind: str, item: str = "",
        quiet: bool = False,
    ) -> Companion:
        companions = self.state.companions
        if len(companions) >= MAX_COMPANIONS:
            raise RuleError("The party cannot manage any more companions")
        creature = ALL_MONSTERS[monster]
        taken = {c.name.lower() for c in companions}
        taken |= {c.name.lower() for c in self.state.characters.values()}
        base = (name.strip() or f"{owner.name}'s {creature.name}")[:40]
        chosen, number = base, 1
        while chosen.lower() in taken:
            number += 1
            chosen = f"{base[:35]} {number}"
        companion = Companion(
            id=f"companion-{uuid4().hex[:10]}", owner_id=owner.id, monster=monster,
            name=chosen, kind=kind, hp=creature.hp, max_hp=creature.hp, item=item,
        )
        self.state.companions = [*companions, companion]
        if not quiet:
            self.record(f"{companion.name} ({creature.name}) joins {owner.name}")
        return companion

    def dismiss_companions(self, *kinds: str) -> None:
        self.send_away([c for c in self.state.companions if c.kind in kinds])

    def send_away(self, gone: list[Companion]) -> None:
        if gone:
            self.state.companions = [c for c in self.state.companions if c not in gone]
            self.record(f"{', '.join(c.name for c in gone)} vanishes")
            tidy(self.state)  # nobody concentrates on an elemental that has left

    def lose_companion(self, companion: Companion) -> str:
        """It has no hit points left. A staff that was a snake is lost with it."""
        self.state.companions = [c for c in self.state.companions if c.id != companion.id]
        tidy(self.state)
        owner = self.state.characters.get(companion.owner_id)
        staff = next((i for i in owner.items if i.id == companion.item), None) if owner else None
        if staff is None:
            return ""
        owner.remove_item(staff.id)
        return f", and {staff.name} shatters"

    def _open_bottle(self, item: Item) -> str:
        """The first time, a d100 tells what the efreeti has in mind. "": it serves."""
        actor, rolled = self.actor, self.die(100)
        self.record(f"{item.name}: d100 [{rolled}]")
        if 10 < rolled <= 90:
            return ""
        actor.remove_item(item.id)
        self.action_used = True
        if rolled > 90:
            return self.record(
                f"{actor.name} opens {item.name}: the efreeti grants three wishes, which play "
                "out in the story, and is gone for good", PASSED)
        self.enter(MONSTERS["efreeti"])
        self.state.encounter.enemies[-1].fades = ANGRY_FOR
        return self.record(
            f"{actor.name} opens {item.name}: a furious efreeti attacks, and will be gone after "
            "five rounds", FAILED)

    def call_from(self, item: Item) -> str:
        """An item calls its creatures as an action. They act from the next turn on."""
        actor, call = self.actor, item.gear.charges.calls
        self._ready(item)
        if call.held:
            self.calm()
        if call.itself and any(c.item == item.id for c in self.state.companions):
            raise RuleError(f"{item.name} is a snake at the moment")
        loyal = obeyed(actor, call)
        room = (MAX_COMPANIONS - len(self.state.companions) if loyal
                else MAX_LIVING_ENEMIES - len(self.living_enemies()))
        if room <= 0:
            raise RuleError("The party cannot manage any more companions" if loyal
                            else "There is no room for anyone else in this fight")
        if call.moody and not item.charges_used and (told := self._open_bottle(item)):
            return told
        key = call.creatures[0]
        if len(call.creatures) > 1:
            rolled = self.die(len(call.creatures))
            key = call.creatures[rolled - 1]
            self.record(f"{item.name}: d{len(call.creatures)} [{rolled}]")
        wanted = int(call.count) if call.count.isdigit() else self._roll(call.count).total
        count, creature = min(room, wanted), ALL_MONSTERS[key]
        self.record(f"{actor.name} uses {item.name}")
        if not call.itself:
            item = self._spend_charges(item, 1)
        self.action_used = True
        if not loyal:
            for _ in range(count):
                self.enter(MONSTERS[key])
            return self.record(
                f"{actor.name} is not worthy of {item.name}: {count} {creature.name}s attack",
                FAILED)
        if call.held:
            if old := concentration_of(self.state, actor.id):
                self.end_spells([old])
            self.state.spells = [*self.state.spells, ActiveSpell(
                spell=COMMAND, potion=f"Hold over the {creature.name.lower()}",
                caster_id=actor.id, targets=[actor.id],
            )]
        kind = "elemental" if call.held else "summoned"
        made = [self.join(
            actor, key, "", kind, item=item.id if call.itself else "", quiet=count > 2,
        ) for _ in range(count)]
        if self.living_enemies():  # they arrive now and act from the owner's next turn
            for companion in made:
                companion.command = Command(action="hold")
        if count > 2:
            return self.record(f"{count} {creature.name}s join {actor.name}")
        return f"{' and '.join(c.name for c in made)} appears and fights for {actor.name}."
