"""Searching for loot, and taking it from the party's shared pile.

The search is a Wisdom (Perception) check, as in the rules' Search action. What can
turn up comes from the reference data: the armor and weapons a fallen creature used,
ordinary gear, and magic items. Each candidate then has to pass a chance set by its
rarity. The data has no treasure tables, so the chances and coins are this game's own.
"""

from uuid import uuid4

from app.game.engine import HINDERS_CHECKS, INCAPACITATING, GameState, Loot, LootItem, TurnContext
from app.rules import gear, items
from app.rules.character import Character, RuleError
from app.rules.data import MONSTERS, Monster
from app.rules.equipment import ShopItem
from app.rules.items import MAGIC_FROM_CHALLENGE

SEARCH_DC = 12
RICH_DC = 17  # a search this good may also turn up the rarer magic
SEARCH_EVERY = Loot.model_fields["since_search"].default
MAX_PILE = 30

# The chance, out of 1000, that a candidate really is there.
CHANCE = {
    # Ordinary equipment, rated by its listed price.
    "cheap": 500,     # up to 2 gp
    "standard": 300,  # up to 20 gp
    "costly": 100,    # up to 100 gp
    "precious": 30,   # above that
    # Magic items, by the rarity in the data. Artifacts are never found.
    "common": 150,
    "uncommon": 80,
    "rare": 30,
    "very rare": 10,
    "legendary": 2,
    "artifact": 0,
}
_PRICE_BANDS = ((200, "cheap"), (2000, "standard"), (10000, "costly"))
CARRIERS = ("humanoid", "giant", "dragon", "fiend")  # these can own magic
COIN_CARRIERS = (*CARRIERS, "undead")
AREA_GOLD = (2, 6)
AREA_CANDIDATES = 3  # pieces of gear that might be lying about
SUPPLY_LIMIT_CP = 2500


def rarity_of(item: ShopItem) -> str:
    """The data's rarity for magic; for anything else, a band from its price."""
    magic = items.magic_rarity(item.name)
    if magic:
        return magic
    price = items.cost_cp(item.name)
    price = item.cost_cp if price is None else price
    return next((band for limit, band in _PRICE_BANDS if price <= limit), "precious")


def coin_dice(monster: Monster) -> tuple[int, int]:
    """(number, size) of the gold dice a fallen creature carried."""
    if monster.kind not in COIN_CARRIERS:
        return 0, 0
    if monster.challenge < 1:
        number, size = 1, 6
    elif monster.challenge < 3:
        number, size = 4, 6
    else:
        number, size = (6, 10) if monster.challenge < 5 else (10, 10)
    return number * (3 if monster.kind == "dragon" else 1), size


def carried(monster: Monster) -> tuple[ShopItem, ...]:
    """The real objects among what a creature wore and fought with."""
    found = {}
    for name in monster.gear:
        item = items.stock(name)
        if item and item.item_type in ("weapon", "armor"):
            found[item.name] = item
    return tuple(found.values())


def search_blocker(state: GameState) -> str | None:
    """Why nobody can search right now, or None."""
    if any(e.hp > 0 for e in state.encounter.enemies):
        return "Not while enemies are near."
    if state.loot.remains or state.loot.since_search >= SEARCH_EVERY:
        return None
    wait = SEARCH_EVERY - state.loot.since_search
    return (
        f"This area has been searched. Play {wait} more "
        f"{'action' if wait == 1 else 'actions'}, or win a fight."
    )


def _require_able(character: Character) -> None:
    if character.status != "ok" or INCAPACITATING & set(character.conditions):
        raise RuleError(f"{character.name} is in no state to do that")


def _add(turn: TurnContext, item: ShopItem) -> None:
    pile = turn.state.loot.items
    found = next((
        i for i in pile if i.name == item.name and i.properties == item.properties
    ), None)
    if found:
        found.quantity += 1
    elif len(pile) < MAX_PILE:
        pile.append(LootItem(
            id=uuid4().hex[:12], name=item.name, quantity=1,
            item_type=item.item_type, properties=dict(item.properties),
        ))
    else:
        return
    magic = items.magic_rarity(item.name)
    turn.record(f"Found: {item.name}{f' ({magic})' if magic else ''}")


def _consider(turn: TurnContext, item: ShopItem) -> None:
    """The probability check every candidate has to pass."""
    chance = CHANCE.get(rarity_of(item), 0)
    if chance and turn.die(1000) <= chance:
        _add(turn, gear.concrete(item, turn.die, lambda dice: turn.roll(dice).total))


def _consider_magic(turn: TurnContext, rarity: str) -> None:
    """Pick one magic item of this rarity and check whether it is there."""
    pool = items.magic_finds(rarity)
    if pool:
        _consider(turn, pool[turn.die(len(pool)) - 1])


def _gold(turn: TurnContext, dice: tuple[int, int], source: str) -> None:
    amount = sum(turn.die(dice[1]) for _ in range(dice[0]))
    if amount:
        turn.state.loot.gold_cp += amount * 100
        turn.record(f"Found {amount} gp {source}")


def _search_body(turn: TurnContext, monster: Monster, name: str) -> None:
    _gold(turn, coin_dice(monster), f"on {name}")
    for item in carried(monster):
        _consider(turn, item)
    if monster.kind == "humanoid":
        _consider(turn, items.stock("Potion of Healing"))
    if monster.kind in CARRIERS:
        for rarity, challenge in MAGIC_FROM_CHALLENGE.items():
            if monster.challenge >= challenge:
                _consider_magic(turn, rarity)


def _search_area(turn: TurnContext, actor: Character) -> None:
    """The surroundings give up their secrets only to a good enough eye."""
    mode = "disadvantage" if HINDERS_CHECKS & set(actor.conditions) else "none"
    roll = turn.check(actor, "perception", mode, dc=SEARCH_DC)
    passed = roll.total >= SEARCH_DC
    turn.record(
        f"{actor.name} perception vs DC {SEARCH_DC}: {roll.breakdown}, "
        f"{'success' if passed else 'failure'}"
    )
    if not passed:
        return
    _gold(turn, AREA_GOLD, "tucked away nearby")
    pool = list(items.supplies(SUPPLY_LIMIT_CP))
    for _ in range(min(AREA_CANDIDATES, len(pool))):
        _consider(turn, pool.pop(turn.die(len(pool)) - 1))
    rarities = MAGIC_FROM_CHALLENGE if roll.total >= RICH_DC else ("common",)
    for rarity in rarities:
        _consider_magic(turn, rarity)


def search(turn: TurnContext) -> str:
    """Play out one search by the acting character. Returns the scene to narrate."""
    actor, loot = turn.actor, turn.state.loot
    _require_able(actor)
    blocker = search_blocker(turn.state)
    if blocker:
        raise RuleError(blocker)
    before = len(turn.log)

    # What the dead carried needs no roll to find, only to have been there.
    for body in loot.remains:
        _search_body(turn, MONSTERS[body.monster], body.name)
    loot.remains = []
    if loot.since_search >= SEARCH_EVERY:
        _search_area(turn, actor)
        loot.since_search = 0

    if not any(line.startswith("Found") for line in turn.log[before:]):
        turn.record("The search turns up nothing")
        return f"{actor.name} searches for loot and finds nothing of value."
    return (
        f"{actor.name} searches for loot and makes some finds. They are set aside in "
        "the party's loot pile: nobody has taken or pocketed anything yet."
    )


def take(state: GameState, character: Character, what: str) -> None:
    """Move one thing from the shared pile: an item id, "gold" or "split-gold"."""
    _require_able(character)
    if any(e.hp > 0 for e in state.encounter.enemies):
        raise RuleError("Not while enemies are near")
    loot = state.loot
    if what in ("gold", "split-gold"):
        if not loot.gold_cp:
            raise RuleError("The coins have already been taken")
        sharers = [character]
        if what == "split-gold":
            sharers = [c for c in state.characters.values() if c.status != "dead"]
        share, left_over = divmod(loot.gold_cp, len(sharers))
        for member in sharers:
            amount = share + (left_over if member.id == character.id else 0)
            if amount:
                member.change_gold(amount)
        loot.gold_cp = 0
        loot.claim("gold")
        return
    item = next((i for i in loot.items if i.id == what), None)
    if item is None:
        raise RuleError("That has already been taken")
    # Adding first means a full pack leaves the item in the pile.
    character.add_item(item.name, item.quantity, item.item_type, dict(item.properties))
    loot.items = [i for i in loot.items if i.id != item.id]
    loot.claim(item.name)
