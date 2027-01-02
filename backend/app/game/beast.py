"""Heroes with lycanthropy: the hybrid they can turn into, and what that may cost their friends.

The player keeps control. Below half their hit points, in a fight, a cursed hero may take the
shape of a beast as their action. Each time they have to hold on to themselves: if the saving
throw fails, their next turn belongs to the beast, which strikes at anybody.
"""

from app.game.magic import settle
from app.game.state import FAILED, PASSED, UNARMED, ActiveSpell, Companion, Enemy, GameState
from app.rules.blows import blow, strikes_per_action
from app.rules.character import Character, RuleError
from app.rules.dice import roll_d20

SHAPE = "beast"  # the key of the shape in `spell_effects.CHOICES`
WILD = "wild"  # in `Character.effects`: the next turn is the beast's
_CURSE = " lycanthropy"


def curse_of(state: GameState, character: Character) -> tuple[str, int]:
    """Which lycanthrope's curse is on someone, and how hard it is to resist."""
    return next((
        (a.name.removesuffix(_CURSE), a.dc) for a in state.encounter.afflictions
        if a.target_id == character.id and a.harm == "curse" and a.name.endswith(_CURSE)
    ), ("", 0))


def shape_of(state: GameState, character: Character) -> ActiveSpell | None:
    return next((s for s in state.spells if s.spell == SHAPE and character.id in s.targets), None)


def beast_view(state: GameState, character: Character) -> dict:
    """What the page needs to offer the change."""
    kind, _ = curse_of(state, character)
    if not kind:
        return {}
    able = character.status == "ok" and character.hp * 2 < character.max_hp
    return {"beast": {
        "kind": kind, "changed": shape_of(state, character) is not None, "ready": able}}


class BeastMixin:
    """The part of TurnContext about heroes who turn into beasts."""

    def change_form(self) -> str:
        actor, state = self.actor, self.state
        self._use_action()
        self.act_freely()
        kind, dc = curse_of(state, actor)
        if not kind:
            raise RuleError(f"{actor.name} is no lycanthrope")
        if shape_of(state, actor):
            raise RuleError(f"{actor.name} has changed already")
        if not self.living_enemies():
            raise RuleError("The beast comes out only in a fight")
        if actor.hp * 2 >= actor.max_hp:
            raise RuleError("The beast comes out only below half your hit points")
        state.spells = [*state.spells, ActiveSpell(
            spell=SHAPE, choice=kind, potion=f"Shape of the {kind}", caster_id=actor.id,
            targets=[actor.id])]
        settle(state)
        self.action_used = True
        told = self.record(f"{actor.name} changes shape: half human, half beast, a {kind}", PASSED)
        roll = self.check(actor, "wis", save=True, dc=dc)
        held = roll.total >= dc
        self.record(f"{actor.name} wis save vs DC {dc}: {roll.breakdown}, "
                    f"{'success' if held else 'failure'}", PASSED if held else FAILED)
        if not held:
            actor.effects = {**actor.effects, WILD: "yes"}
            self.record(f"The beast takes over {actor.name}: nobody is safe on their next turn",
                        FAILED)
        return told

    def lose_shape(self, character_id: str) -> None:
        """The curse is lifted, and the beast goes with it."""
        self.state.spells = [
            s for s in self.state.spells if s.spell != SHAPE or character_id not in s.targets]
        settle(self.state)

    def run_wild(self, character: Character) -> bool:
        """The beast's own turn, if it has taken over: it strikes at anybody near."""
        if WILD not in character.effects:
            return False
        character.effects = {k: v for k, v in character.effects.items() if k != WILD}
        near: list[Enemy | Character | Companion] = [
            *self.crowd(), *(c for c in self.present() if c.id != character.id),
            *self.state.companions,
        ]
        if not near:
            return False
        target = near[self.die(len(near)) - 1]
        self.record(f"The beast in {character.name} lashes out at {target.name}", FAILED)
        acting, self.actor_id = self.actor_id, character.id
        used, self.action_used = self.action_used, False
        try:
            if isinstance(target, Enemy):
                self.attack(target.id, UNARMED)
            else:
                self._maul(character, target)
        except RuleError as error:  # held fast, or a cloud of mist
            self.record(str(error))
        finally:
            self.actor_id, self.action_used = acting, used
        return True

    def _maul(self, beast: Character, friend: Character | Companion) -> None:
        strike = blow(beast, None)
        armor = (friend.armor_class if isinstance(friend, Companion) else self.armor_class(friend))
        for _ in range(strikes_per_action(beast, None)):
            if friend.hp <= 0:
                return
            roll = roll_d20(strike.to_hit, "none", self.rng)
            critical = roll.natural == 20
            hit = critical or roll.natural > 1 and roll.total >= armor
            told = (f"{beast.name} attacks {friend.name} with {strike.name}: "
                    f"{roll.breakdown} vs AC {armor}")
            if not hit:
                self.record(f"{told}, miss")
                continue
            amount = max(0, strike.modifier + strike.bonus + self._damage_roll(
                [strike.dice], critical))
            parts, how = [(amount, strike.kind)], "critical hit" if critical else "hit"
            if isinstance(friend, Companion):
                self.record(f"{told}, {how}. {self.hurt_companion(friend, parts)}", FAILED)
                continue
            harmed, damage = self.harm(friend, parts, critical)
            self.record(f"{told}, {how}. {harmed}", FAILED)
            self.aftermath(friend, damage)
