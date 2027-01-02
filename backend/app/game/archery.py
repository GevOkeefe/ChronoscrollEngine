"""Creatures that shoot, throw and spin webs, and how a web is cut.

There are no positions. Every creature that can does so once, while the sides close in.
After that up to half of those standing stay back with their bows, until somebody attacks
them hand to hand; the others, and all who throw, fight up close.
"""

from app.game.state import (
    FAILED, HINDERS_ATTACKS, PASSED, Affliction, Companion, Enemy, GameState, _combine,
)
from app.rules import items
from app.rules.blows import Blow, blow, strikes_per_action
from app.rules.character import Character, Item, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage
from app.rules.monsters import Attack
from app.rules.spells import SPELLS, Spell

WEB_AC, WEB_HP = 10, 5


def _has_bow(enemy: Enemy) -> bool:
    shots = MONSTERS[enemy.monster].shots
    return bool(shots) and not shots[0].thrown


def stays_back(state: GameState, enemy: Enemy) -> bool:
    """Whether it is one of those who keep shooting."""
    standing = [e for e in state.encounter.enemies if e.hp > 0]
    archers = [e.id for e in standing if _has_bow(e) and not e.engaged]
    return enemy.id in archers[:len(standing) // 2]


def _blade(actor: Character, weapon: Item) -> tuple[Blow, list[tuple[str, str]]]:
    """A strike with this weapon, and the part of its damage that a web feels."""
    strike = blow(actor, weapon)
    kind = strike.power.blade or items.damage_type(
        str(weapon.properties.get("weapon", weapon.name)).replace("_", " "))
    parts = []
    if kind != "bludgeoning":
        added = strike.modifier + strike.bonus
        parts.append((f"{strike.dice}{added:+d}" if added else strike.dice, kind or ""))
    if strike.power.extra and not strike.power.against:
        parts.append(strike.power.extra)
    return strike, parts


def _burns(spell: Spell | None) -> bool:
    """A cantrip that hurls fire: nobody spends a slot on a web."""
    return bool(spell) and not spell.level and spell.kind == "attack" and (
        spell.damage_type == "fire")


def web_cutters(actor: Character) -> list[dict]:
    """What this character could cut a web with, for the page."""
    return [
        {"name": i.name, "item": i.id} for i in actor.items
        if i.item_type == "weapon" and _blade(actor, i)[1]
    ] + [
        {"name": SPELLS[key].name, "spell": key} for key in [*actor.spells, *actor.feat_spells]
        if _burns(SPELLS.get(key))
    ]


class ArcheryMixin:
    """The part of TurnContext that decides who fights from afar."""

    def keeps_away(self, enemy: Enemy) -> bool:
        """Whether it will shoot rather than come close."""
        return (
            bool(MONSTERS[enemy.monster].shots) and not enemy.engaged
            and self.prey_of(enemy) is None
            and (not enemy.opened or stays_back(self.state, enemy))
        )

    def choose_attacks(
        self, enemy: Enemy, target: Character | Companion
    ) -> tuple[tuple[Attack, ...], bool]:
        """Its shots (and True), or its weapons for fighting hand to hand, from where there
        is no way back. It also shoots at whoever flies above it."""
        monster, afar = MONSTERS[enemy.monster], self.keeps_away(enemy)
        if monster.shots and (self.under(enemy.id, "lifts") or self.overhead(enemy, target)
                              and self.prey_of(enemy) is None):
            enemy.opened = True
            return monster.shots, True
        enemy.opened = True
        enemy.engaged = enemy.engaged or not afar
        return (monster.shots, True) if afar else (monster.attacks, False)

    def throw_web(
        self, enemy: Enemy, target: Character | Companion, advantage: Advantage
    ) -> list[str] | None:
        """A web instead of its attacks, for someone who can still move. None: it has none."""
        web = MONSTERS[enemy.monster].web
        if (
            web is None or isinstance(target, Companion) or self.prey_of(enemy)
            or "restrained" in target.conditions
            or not self.ready(enemy, web.attack.name, web.recharge)
        ):
            return None
        enemy.spent = [*enemy.spent, web.attack.name]
        enemy.opened = True
        # A shot is hard with an opponent at arm's length.
        mode = _combine(advantage, "disadvantage" if enemy.engaged else "none")
        return self.strike(enemy, web.attack, target, mode, f" from afar ({web.attack.name})")

    def ready(self, enemy: Enemy, name: str, recharge: int | None) -> bool:
        """Whether it can use this again; what recharges does so on a d6."""
        if name in enemy.spent and recharge and self.die(6) >= recharge:
            enemy.spent = [s for s in enemy.spent if s != name]
        return name not in enemy.spent

    # --- cutting a web ------------------------------------------------------

    def cut_web(self, target: Character, item_ref: str | None, spell_key: str | None) -> str:
        """Attacks on the web that holds someone: with a blade, or with fire."""
        actor = self.actor
        web = next((
            a for a in self.state.encounter.afflictions if a.target_id == target.id and a.clings
        ), None)
        if web is None:
            raise RuleError(f"No web holds {target.name}")
        self.act_freely()
        if spell_key:
            name, to_hit, parts, strikes = self._burning(spell_key)
        else:
            name, to_hit, parts, strikes = self._cutting(item_ref)
        self._use_action()
        self.action_used = True
        self.reveal(actor)
        mode = _combine(
            "disadvantage" if HINDERS_ATTACKS & set(actor.conditions) else "none",
            self.weary(actor),
        )
        start = len(self.log)
        for _ in range(strikes):
            hit, critical, rolled = self._attack_roll(
                to_hit, WEB_AC, mode, roller=actor.id, weapon=not spell_key,
                what=f"{actor.name} misses the web")
            line = f"{actor.name} cuts at the web around {target.name} with {name}: {rolled}"
            if not hit:
                self.record(f"{line}, miss", FAILED)
                continue
            harm = sum(
                max(0, self._damage_roll([dice], critical)) * (2 if kind == "fire" else 1)
                for dice, kind in parts
            )
            web.torn += harm
            if web.torn >= WEB_HP:
                self._cut_loose(web, target, f"{line}, hit")
                break
            self.record(f"{line}, hit, but it holds", FAILED)
        return " ".join(self.log[start:])

    def _cut_loose(self, web: Affliction, target: Character, line: str) -> None:
        self.record(f"{line}. The web comes apart", PASSED)
        self._free(web)
        held = "restrained" in target.conditions
        self.record(f"{target.name} is free of it{', but still held' if held else ''}", PASSED)

    def _burning(self, spell_key: str) -> tuple[str, int, list[tuple[str, str]], int]:
        actor, spell = self.actor, SPELLS.get(spell_key)
        if spell_key not in (*actor.spells, *actor.feat_spells):
            raise RuleError(f"{actor.name} does not know the spell {spell_key!r}")
        if not _burns(spell):
            raise RuleError("Only a cantrip that hurls fire burns a web")
        self.calm()
        ability = (
            actor.feat_ability if spell_key in actor.feat_spells else actor.rules.caster_ability)
        dice = self._spell_dice(spell, 0, actor.level)
        return spell.name, actor.spell_attack(ability), [(dice, "fire")], 1

    def _cutting(self, item_ref: str | None) -> tuple[str, int, list[tuple[str, str]], int]:
        actor, weapon = self.actor, self._chosen_weapon(item_ref)
        if weapon is None:
            raise RuleError("Fists do nothing to a web: use a blade or fire, or break free")
        strike, parts = _blade(actor, weapon)
        if not parts:
            raise RuleError(f"{weapon.name} does nothing to a web: use a blade or fire")
        return weapon.name, strike.to_hit, parts, strikes_per_action(actor, weapon)
