"""What the Dungeon Master (AI or person) can do: checks, monsters, harm, items, gold."""

from app.game.state import (
    CROWD_FACTORS, ENEMY_XP_PER_LEVEL, FAILED, HINDERS_CHECKS, INCAPACITATING, LONE_FACTOR,
    LOOTING, MAX_CONDITION_CHANGES, MAX_DM_GOLD_CHANGE, MAX_GOLD_CHANGE, MAX_GRANT_QUANTITY, MAX_GRANTS_PER_TURN,
    MAX_ITEM_REMOVALS, MAX_LISTED_ENEMIES, MAX_LIVING_ENEMIES, NOT_THERE, ONLY_FROM_SEARCH,
    PASSED, Companion, Enemy, _combine,
)
from app.rules import gear, items
from app.rules.character import MAX_ITEM_QUANTITY, Character, RuleError
from app.rules.data import MONSTERS
from app.rules.dice import Advantage, roll_d20
from app.rules.monsters import ALL_MONSTERS, Breath, Monster, examples, find_monster, max_challenge

# What small models write when they have no name to give.
NO_NAME = {"n/a", "na", "none", "null", "unknown", "unnamed", "-", ""}


class DmActionsMixin:
    """Methods of TurnContext. They rely on its dice and lookup helpers."""

    def ability_check(
        self, character_id: str, name: str, dc: int, advantage: Advantage, save: bool
    ) -> str:
        if not 1 <= dc <= 30:
            raise RuleError("DC must be between 1 and 30")
        character = self.character(character_id)
        result = self.check(character, name, advantage, save=save, dc=dc)
        outcome = "success" if result.total >= dc else "failure"
        kind = "saving throw" if save else "check"
        line = self.record(
            f"{character.name} {name} {kind} vs DC {dc}: {result.breakdown}, {outcome}",
            PASSED if outcome == "success" else FAILED,
        )
        if not save:
            self.heed(character, name, result.total)
            if name == "stealth" and outcome == "failure":
                self.stop_sneaking(character)
        return line

    def party_check(
        self, name: str, dc: int | None, advantage: Advantage = "none", save: bool = False
    ) -> str:
        """Everyone rolls the same check or saving throw.

        A group check succeeds if at least half of those rolling succeed. Saving throws
        have no group result: each character suffers or escapes on their own roll.
        Without a DC it is only rolled: what it is worth shows later.
        """
        if dc is not None and not 1 <= dc <= 30:
            raise RuleError("DC must be between 1 and 30")
        if not save and self.living_enemies():
            raise RuleError("In a fight each character acts on their own turn")
        # Those who are down or incapacitated cannot attempt a task, but can be harmed.
        rolling = [
            c for c in self.state.characters.values()
            if c.hp > 0 and (save or not INCAPACITATING & set(c.conditions))
        ]
        if not rolling:
            raise RuleError("Nobody is able to make that roll")
        kind = "saving throw" if save else "check"
        self._spend_budget(
            f"party:{kind}:{name}", 1, f"The party already made that {kind} this turn"
        )
        lines, passed = [], 0
        for character in rolling:
            hindered = not save and HINDERS_CHECKS & set(character.conditions)
            mode = _combine(advantage, "disadvantage" if hindered else "none")
            result = self.check(character, name, mode, save=save, dc=dc)
            if dc is None:
                lines.append(self.record(f"{character.name} {name} {kind}: {result.breakdown}"))
                self.heed(character, name, result.total)
                continue
            success = result.total >= dc
            passed += success
            lines.append(self.record(
                f"{character.name} {name} {kind} vs DC {dc}: {result.breakdown}, "
                f"{'success' if success else 'failure'}", PASSED if success else FAILED,
            ))
            if not save:
                self.heed(character, name, result.total)
        if dc is not None and not save:
            won = passed * 2 >= len(rolling)
            lines.append(self.record(
                f"Group {name} check: {passed} of {len(rolling)} succeed, so the party "
                f"{'succeeds' if won else 'fails'}", PASSED if won else FAILED,
            ))
            if name == "stealth" and not won:
                self.stop_sneaking()
        return ". ".join(lines)

    def spawn_enemy(self, monster_key: str, name: str | None = None) -> str:
        level = max(c.level for c in self.state.characters.values())
        monster = find_monster(monster_key)
        if monster is None:
            raise RuleError(
                f"Unknown monster. Use a fifth-edition SRD creature such as: "
                f"{', '.join(examples(level, self.lone_limit()))}"
            )
        if monster.challenge > max_challenge(level) and not self.human_dm:
            raise RuleError(
                f"{monster.name} is too strong for this party (challenge "
                f"{monster.challenge:g}, limit {max_challenge(level)}). "
                f"Choose for example: {', '.join(examples(level, self.lone_limit()))}"
            )
        if len(self.living_enemies()) >= MAX_LIVING_ENEMIES:
            raise RuleError("The encounter is already full")
        return self.enter(monster, name)

    def enter(self, monster: Monster, name: str | None = None) -> str:
        """A creature is there: nobody asks any more whether the party can deal with it."""
        encounter = self.state.encounter
        if len(encounter.enemies) >= MAX_LISTED_ENEMIES:
            encounter.enemies = self.living_enemies()
        encounter.spawned += 1
        encounter.quiet = 0
        if name and name.strip().lower() in NO_NAME:
            name = None
        chosen = (name or f"{monster.called[0]} {encounter.spawned}")[:40]
        taken = {text.lower() for e in encounter.enemies for text in (e.id, e.name)}
        if chosen.lower() in taken:
            chosen = f"{chosen[:34]} ({encounter.spawned})"
        enemy = Enemy(
            id=f"{monster.poses_as or monster.key}-{encounter.spawned}",
            monster=monster.key,
            name=chosen,
            armor_class=monster.armor_class,
            hp=monster.hp,
            max_hp=monster.hp,
            invisible=monster.hiding.unseen,
        )
        encounter.enemies = [*encounter.enemies, enemy]
        return self.record(f"{enemy.name} (id {enemy.id}) joins the encounter")

    def _made_up(self, monster: Monster) -> bool:
        """Whether only the player spoke of such a creature."""
        words = {monster.key, *(name.lower().split()[-1] for name in monster.called)}
        return bool(words & self.imagined)

    def spawn_group(self, monster_key: str, name: str | None = None, count: int = 1) -> str:
        """Bring in several creatures of one kind, as many as the party can face.

        The experience value of everything standing is capped by the party's size and
        levels (this game's own limit, so that a story cannot bury the players). One
        creature alone may be worth half as much again.
        """
        if self.met_by_chance:
            raise RuleError("Creatures have just appeared. Tell of those, and add no others")
        if not 1 <= count <= MAX_LIVING_ENEMIES:
            raise RuleError(f"Choose between 1 and {MAX_LIVING_ENEMIES} creatures")
        monster = find_monster(monster_key)
        if monster and self._made_up(monster):
            raise RuleError(
                f"{monster.name} was only the player's idea: nothing has brought one here. "
                "Describe none."
            )
        if monster and name and name.strip().lower().rstrip("s") in (
            kind.lower() for kind in (monster.name, *monster.called)
        ):
            name = None  # "goblins" is the kind, not a name
        if monster and not self.living_enemies():
            self._allow_alone(monster)
        if monster is None or count == 1 and not self.living_enemies():
            return self.spawn_enemy(monster_key, name)  # which explains an unknown one
        affordable = self._room_for(monster.xp)
        if self.human_dm:
            affordable = MAX_LIVING_ENEMIES
        affordable = min(affordable, MAX_LIVING_ENEMIES - len(self.living_enemies()))
        if not self.living_enemies():
            affordable = max(1, affordable)
        if affordable < 1:
            raise RuleError("The fight is already as large as this party can face")
        joined = []
        for number in range(1, min(count, affordable) + 1):
            chosen = f"{name} {number}" if name and count > 1 else name
            joined.append(self.spawn_enemy(monster_key, chosen))
        if count > affordable:
            joined.append(f"Only {affordable} came: more would overwhelm the party")
        return ". ".join(joined)

    def lone_limit(self) -> int:
        """The experience value one creature may have when it comes alone."""
        return int(self.encounter_budget() * LONE_FACTOR)

    def _allow_alone(self, monster: Monster) -> None:
        level = max(c.level for c in self.state.characters.values())
        if self.human_dm or monster.xp <= self.lone_limit() or (
            monster.challenge > max_challenge(level)  # refused with its own reason
        ):
            return
        raise RuleError(
            f"{monster.name} is too strong for this party ({monster.xp} XP, limit "
            f"{self.lone_limit()} for one creature). Choose for example: "
            f"{', '.join(examples(level, self.lone_limit()))}"
        )

    def _room_for(self, xp: int, budget: int | None = None) -> int:
        """How many more creatures of this experience value the fight can hold."""
        present = [MONSTERS[e.monster].xp for e in self.living_enemies()]
        budget = self.encounter_budget() if budget is None else budget
        fits = 0
        for more in range(1, MAX_LIVING_ENEMIES - len(present) + 1):
            if self.adjusted([*present, *[xp] * more]) <= budget:
                fits = more
        return fits

    def adjusted(self, worth: list[int]) -> float:
        """What these creatures are worth together against a party of this size."""
        party = sum(c.status != "dead" for c in self.state.characters.values())
        shift = -1 if party < 3 else 1 if party > 5 else 0
        row = next(i for i, (least, _) in enumerate(CROWD_FACTORS) if len(worth) >= least)
        return sum(worth) * CROWD_FACTORS[row + shift][1]

    def encounter_budget(self) -> int:
        """The total experience value of enemies this party may face at once."""
        return sum(
            ENEMY_XP_PER_LEVEL[c.level] for c in self.state.characters.values()
            if c.status != "dead"
        )

    def enemy_attack(self, enemy_id: str, character_id: str, advantage: Advantage = "none") -> str:
        """A creature's action. Unless that is to vanish, it shows a hidden one."""
        enemy = self.enemy(enemy_id)
        if enemy.ethereal:  # coming back is no surprise attack
            self.show(enemy)
        away = bool(enemy.hidden or enemy.invisible)
        told = self._enemy_acts(enemy, character_id, advantage)
        if away:
            self.show(enemy)
        return told

    def _enemy_acts(self, enemy: Enemy, character_id: str, advantage: Advantage) -> str:
        if enemy.id in self._enemies_acted:
            raise RuleError(f"{enemy.name} has already attacked this turn")
        companion = next(
            (c for c in self.state.companions if c.id == character_id), None
        )
        target = companion or self.character(character_id)
        if companion is None and target.status == "dead":
            raise RuleError(f"{target.name} is dead")
        if self.under(enemy.id, "loses_turn"):
            raise RuleError(f"{enemy.name} is under a spell and cannot act")
        monster = MONSTERS[enemy.monster]
        if enemy.possesses:
            told = self.act_through(enemy, target, advantage)
            self._enemies_acted.add(enemy.id)
            return told
        self._enemies_acted.add(enemy.id)
        if (
            self.grow(enemy) or self.vanish(enemy) or self.change_shape(enemy)
            or self.call_spirit(enemy)
        ):
            return self.log[-1]
        if lured := self.lure(enemy, target):
            return " ".join(lured)
        if (cast := self.cast_as_enemy(enemy, target, advantage)) is not None:
            return cast
        told = self.use_power(enemy, target)
        if told and not monster.power.free:
            return " ".join(told)
        if taken := self.possess(enemy, target):
            return " ".join([*told, *taken])
        if monster.breath and self._breath_ready(enemy, monster.breath):
            return self._breathe(enemy, monster.breath)
        target = self.face(enemy, target)
        if target is None:
            return self.log[-1]
        if self.under(enemy.id, "lifts") and not monster.shots:
            return self.record(f"{enemy.name} hangs in the air and reaches nobody")
        if (webbed := self.throw_web(enemy, target, advantage)) is not None:
            return " ".join([*told, *webbed])
        closes_in = not enemy.engaged
        attacks, afar = self.choose_attacks(enemy, target)
        if closes_in and not afar:
            if self.cross_spikes(enemy):
                return self.log[-1]
            attacks = self.charge(enemy, attacks)
        if monster.traits.reckless and not afar:
            enemy.reckless = True
            self.record(f"{enemy.name} attacks recklessly")
        if self.under(enemy.id, "one_attack"):
            attacks = attacks[:1]
        # Eyes that turn to stone do so up close.
        stared = [] if afar else self.gaze(enemy, monster.gaze, target)
        messages, stood = [*told, *stared], target.hp > 0
        # A vampire bites once, and nobody it takes hold of only now.
        bites = not afar and self.can_bite(enemy, target)
        for index, attack in enumerate(attacks):
            # A creature turns away once its target is down, and may itself fall.
            if index and target.hp == 0 or enemy.hp == 0:
                break
            stone = not isinstance(target, Companion) and self.is_stone(target)
            if (stared or index) and stone:
                break
            if attack.instead and (
                isinstance(target, Companion) or stone or self.suffering(target, "curse")
            ):
                attack = attack.instead
            if bites:
                attack, bites = monster.bite, False
            how = " from afar" if afar else f" in a {attack.rushing}" if attack.rushing else ""
            using = f" ({attack.name})" if len(attacks) > 1 or how else ""
            messages += self.strike(
                enemy, attack, target, advantage, how + using,
                spell=afar and attack.spell,
            )
        if not afar:
            charged = bool(attacks and attacks[0].rushing)
            messages += self.press_on(enemy, target, charged, stood, advantage)
        return " ".join(messages)

    def _breath_ready(self, enemy: Enemy, breath: Breath) -> bool:
        if enemy.breath_spent and breath.recharge and self.die(6) >= breath.recharge:
            enemy.breath_spent = False
        return not enemy.breath_spent

    def _breathe(self, enemy: Enemy, breath: Breath) -> str:
        """Everyone still standing saves against it; one damage roll serves all."""
        enemy.breath_spent = True
        rolled = sum(self._roll(dice).total for dice, _ in breath.damage)
        messages = [self.record(f"{enemy.name} uses {breath.name}")]
        targets = self.present()
        if breath.rider:
            for target in targets:
                messages += self.sicken(enemy, breath.rider, target)
            return " ".join(messages)
        messages += self.blast(
            [*targets, *self.state.companions], breath.ability, breath.dc, rolled,
            breath.damage[0][1], breath.half_on_save, foe=enemy,
        )
        return " ".join(messages)

    def damage_character(self, character_id: str, notation: str, reason: str) -> str:
        target = self.character(character_id)
        self._spend_budget(
            f"hazard:{target.id}", 1, f"{target.name} was already harmed by a hazard this turn"
        )
        total = max(0, self._bounded_roll(notation).total)
        outcome, total = self.harm(target, [(total, "")])
        harm = self.record(f"{reason[:80]}: {outcome}")
        return ". ".join([harm, *self.aftermath(target, total)])

    def dm_heal(self, character_id: str, notation: str) -> str:
        target = self.character(character_id)
        if target.id in self._healed_by_dm:
            raise RuleError(f"{target.name} was already healed this turn")
        healed = target.heal_character(
            max(0, self.healing(target, self._bounded_roll(notation)))
        )
        self._healed_by_dm.add(target.id)
        line = self.record(f"{target.name} regains {healed} HP ({target.hp}/{target.max_hp})")
        return line + self.close_wounds(target)

    def damage_enemy(self, enemy_id: str, notation: str) -> str:
        enemy = self.enemy(enemy_id) if self.human_dm else self.foe(enemy_id)
        self._spend_budget(
            f"harm:{enemy.id}", 1, f"{enemy.name} was already harmed by a hazard this turn"
        )
        total = max(0, self._bounded_roll(notation).total)
        return self.record(self._hurt_enemy(enemy, total))

    def heal_enemy(self, enemy_id: str, amount: int) -> str:
        """Human Dungeon Master only: a creature recovers hit points (never beyond its max)."""
        if not self.human_dm:
            raise RuleError("Only a human Dungeon Master can heal monsters")
        enemy = self.enemy(enemy_id)
        if enemy.hp <= 0:
            raise RuleError(f"{enemy.name} is defeated and cannot be healed")
        before = enemy.hp
        enemy.hp = min(enemy.max_hp, enemy.hp + amount)
        return self.record(
            f"{enemy.name} recovers {enemy.hp - before} HP ({enemy.hp}/{enemy.max_hp})"
        )

    def grant_item(self, character_id: str, name: str, quantity: int, item_type: str) -> str:
        if self._grants >= MAX_GRANTS_PER_TURN:
            raise RuleError("No more items can be granted this turn")
        most = MAX_ITEM_QUANTITY if self.human_dm else MAX_GRANT_QUANTITY
        if not 1 <= quantity <= most:
            raise RuleError(f"Quantity must be between 1 and {most}")
        name = name.strip()[:60]
        if not name:
            raise RuleError("Item needs a name")
        defaults = {
            "potion": {"healing": "2d4+2"} if "heal" in name.lower() else {},
            "weapon": {"damage": "1d6", "ability": "str"},
        }
        target = self.character(character_id)
        loot = self.state.loot
        waiting = None
        if not self.shopping:
            waiting = next((i for i in loot.items if i.name.lower() == name.lower()), None)
        if waiting:  # handing it over empties the pile; it is never copied
            name, quantity = waiting.name, min(quantity, waiting.quantity)
            item_type, properties = waiting.item_type, dict(waiting.properties)
        elif name.lower() in loot.claimed and not (self.shopping or self.human_dm):
            raise RuleError(f"{name} was already collected from the loot")
        elif self.loot_only:
            raise RuleError(NOT_THERE if self.imagined else ONLY_FROM_SEARCH)
        elif stock := items.stock(name) or items.magic_item(name):
            # Real things keep their real statistics; of magic families one kind is found.
            stock = gear.concrete(stock, self.die, lambda dice: self.roll(dice).total)
            self._allow_magic(target, stock.name)
            name, item_type, properties = stock.name, stock.item_type, dict(stock.properties)
        else:
            properties = defaults.get(item_type, {})
        target.add_item(name, quantity, item_type, properties)
        self._grants += 1
        message = f"{target.name} receives {quantity} x {name}"
        if waiting:
            waiting.quantity -= quantity
            if not waiting.quantity:
                loot.items = [i for i in loot.items if i.id != waiting.id]
                loot.claim(name)
            message += " from the loot pile"
        return self.record(message)

    def _allow_magic(self, target: Character, name: str) -> None:
        """Magic items work, so the AI may hand out only what suits the character's level."""
        rarity = items.magic_rarity(name)
        needed = items.MAGIC_FROM_CHALLENGE.get(rarity, 99) if rarity else 0
        if target.level < needed and not self.human_dm:
            raise RuleError(
                f"{name} is {rarity} and too powerful for a level {target.level} character; "
                "give something humbler"
            )

    def take_item(self, character_id: str, item_ref: str, quantity: int) -> str:
        target = self.character(character_id)
        self._spend_budget("removals", MAX_ITEM_REMOVALS, "No more items can be taken this turn")
        item = target.remove_item(item_ref, quantity)
        return self.record(f"{target.name} loses {quantity} x {item.name}")

    def change_gold(self, character_id: str, amount_gp: int, reason: str) -> str:
        most = MAX_DM_GOLD_CHANGE if self.human_dm else MAX_GOLD_CHANGE
        if amount_gp == 0 or abs(amount_gp) > most:
            raise RuleError(f"Gold changes must be between 1 and {most} gp")
        target = self.character(character_id)
        if target.id in self._gold_changed:
            raise RuleError(f"{target.name}'s purse already changed this turn")
        loot, source, from_pile = self.state.loot, reason[:80], False
        if amount_gp > 0 and not (self.shopping or self.human_dm):
            # Coins count as loot when the player is looting, the reason says so, the
            # sum is exactly what lies there, or this turn already drew on the pile.
            looted = (
                self.loot_only or bool(LOOTING.search(reason))
                or amount_gp * 100 == loot.gold_cp
                or any("from the loot pile" in line for line in self.log)
            )
            if looted and loot.gold_cp >= 100:
                amount_gp = min(amount_gp, loot.gold_cp // 100)
                source, from_pile = "from the loot pile", True
            elif looted and "gold" in loot.claimed:
                raise RuleError("Those coins were already collected from the loot")
            elif self.loot_only:
                raise RuleError(NOT_THERE if self.imagined else ONLY_FROM_SEARCH)
        target.change_gold(amount_gp * 100)
        self._gold_changed.add(target.id)
        if from_pile:
            loot.gold_cp -= amount_gp * 100
            if loot.gold_cp < 100:
                loot.claim("gold")
        verb = "gains" if amount_gp > 0 else "pays"
        return self.record(f"{target.name} {verb} {abs(amount_gp)} gp ({source})")

    def set_condition(self, character_id: str, condition: str, active: bool) -> str:
        target = self.character(character_id)
        if condition == "unconscious":
            raise RuleError("Unconsciousness follows from hit points; deal damage instead")
        self._spend_budget(
            "conditions", MAX_CONDITION_CHANGES, "No more conditions can change this turn"
        )
        if active and condition == "frightened" and self.under(target.id, "fearless"):
            raise RuleError(f"{target.name} is under Heroism and cannot be frightened")
        if active:
            fresh = condition not in target.conditions
            target.set_condition(condition, True)
            if fresh and condition in INCAPACITATING and not self.human_dm:
                self.disable(target, condition)
        else:
            self.clear_condition(target, condition)
        verb = "is now" if active else "is no longer"
        change = self.record(f"{target.name} {verb} {condition}")
        return ". ".join([change, *self.test_concentration(target)])
