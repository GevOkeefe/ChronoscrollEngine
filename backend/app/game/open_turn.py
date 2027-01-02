"""What is left of a turn in a fight once the action is taken: the bonus action.

The turn stays open while the character has a bonus action worth taking, and ends with it or
with "End turn". The Dungeon Master is asked only then, and tells the whole turn together
with the creatures' answer.
"""

from app.game.magic import concentration_of, effect_of, name_of
from app.game.state import INCAPACITATING, Untold
from app.rules.blows import second_weapon
from app.rules.character import Character, Item, RuleError
from app.rules.resources import ABILITIES, can_use, remaining
from app.rules.spell_effects import EFFECTS
from app.rules.spells import SPELLS

# Useful at other moments, or before the action: they do not keep a turn open.
_NOT_WAITED_FOR = {
    "flurry", "create_slot", "convert_slot", "magic_weapon", "shillelagh", "divine_favor"}


class OpenTurnMixin:
    """The part of TurnContext about the rest of a turn."""

    # What was done in this turn before and has still to be told, kept here as the turn ends.
    untold_before: list[Untold] = []
    before: list[str] = []  # the dice lines of it

    def bonus_options(self) -> list[str]:
        """What the acting character could still do with a bonus action, by name."""
        actor, encounter = self.actor, self.state.encounter
        if (
            encounter.bonus_used or actor.status != "ok" or not self.living_enemies()
            or INCAPACITATING & set(actor.conditions) or self.under(actor.id, "misty")
            or self.berserk_with(actor)
        ):
            return []
        return [
            *(a.name for a in ABILITIES.values()
              if a.action == "bonus" and a.key not in _NOT_WAITED_FOR and can_use(actor, a)
              and (not a.resource or remaining(actor, a.resource)) and self._is_of_use(a.key)),
            *self._bonus_spells(),
            *(name_of(s) for s in self.state.spells
              if s.caster_id == actor.id and effect_of(s).again == "bonus" and not s.fresh),
            *(["Fast Hands"] if actor.has("fast_hands") and actor.hp < actor.max_hp and any(
                i.item_type == "potion" for i in actor.items) else []),
        ]

    def _is_of_use(self, key: str) -> bool:
        """Whether an ability the character has would do anything now."""
        actor = self.actor
        if key == "off_hand":
            return self.off_hand_weapon() is not None
        if key == "rage":
            return "raging" not in actor.effects and not any(
                i.worn and i.properties.get("armor") == "heavy" for i in actor.items)
        if key == "frenzy":
            return "raging" in actor.effects and bool(self.foes())
        if key == "second_wind":
            return actor.hp < actor.max_hp
        if key == "inspire":
            return any(
                c.id != actor.id and c.status == "ok" and "inspired" not in c.effects
                for c in self.state.characters.values())
        if key == "hide":
            return "hidden" not in actor.effects
        return True

    def _bonus_spells(self) -> list[str]:
        actor = self.actor
        if self.state.encounter.big_spell or "raging" in actor.effects:
            return []
        at_work = {s.spell for s in self.state.spells if s.caster_id == actor.id}
        busy = concentration_of(self.state, actor.id) is not None
        names = []
        for key in dict.fromkeys([*actor.spells, *actor.feat_spells]):
            spell, effect = SPELLS[key], EFFECTS.get(key)
            free = key in actor.feat_spells and not actor.feat_cast_used
            if (
                not spell.bonus_action or key in at_work or key in _NOT_WAITED_FOR
                or key == "misty_step" and not self._hold_on(actor)
                or spell.level and not free and not actor.lowest_slot(spell.level)
                or busy and effect is not None and effect.concentration
                or spell.kind == "heal" and not any(
                    c.hp < c.max_hp and c.status != "dead"
                    for c in self.state.characters.values())
            ):
                continue
            names.append(spell.name)
        if actor.chose("metamagic", "quickened") and remaining(actor, "sorcery") >= 2:
            names.append("Quickened Spell")
        return names

    def stays_open(self) -> bool:
        """After the action: whether the turn goes on."""
        encounter = self.state.encounter
        if encounter.extra_actions:  # Action Surge
            encounter.extra_actions -= 1
            return True
        encounter.acted = bool(self.bonus_options())
        return encounter.acted

    def take_up(self) -> str:
        """What was done in this turn and not told yet is told now. Returns those actions in
        the players' words; the dice are in `before`."""
        encounter = self.state.encounter
        untold = self.untold_before or encounter.untold
        self.untold_before, encounter.untold = [], []
        self.before = [line for one in untold for line in one.log]
        return " ".join(one.action for one in untold)

    def leave_untold(self, action: str) -> None:
        """What happened so far is told when the turn ends."""
        encounter = self.state.encounter
        encounter.untold = [*encounter.untold, Untold(action=action, log=list(self.log))]

    # --- the off hand -------------------------------------------------------

    def off_hand_weapon(self) -> Item | None:
        """The second light weapon, once the first has been used in this turn."""
        first = next((
            i for i in self.actor.items if i.id == self.state.encounter.off_hand), None)
        return second_weapon(self.actor, first) if first else None

    def strike_off_hand(self, target_id: str) -> None:
        weapon = self.off_hand_weapon()
        if weapon is None:
            raise RuleError("First attack with a light weapon, and hold another one")
        self.record(f"{self.actor.name} strikes with the other hand")
        used, self.action_used = self.action_used, False
        self.attack(target_id, weapon.id, strikes_only=1, off_hand=True)
        self.action_used = used


def one_action(character: Character) -> RuleError:
    return RuleError(
        f"{character.name} has used the action of this turn: a bonus action is left, or end it")
