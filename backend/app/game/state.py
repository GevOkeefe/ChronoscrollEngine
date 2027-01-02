"""The data a game turn works on: limits, the encounter, companions and the game state."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.rules import items
from app.rules.character import Character, RuleError
from app.rules.dice import Advantage
from app.rules.monsters import ALL_MONSTERS

MAX_GOLD_CHANGE = 100
MAX_DM_GOLD_CHANGE = 100_000
UNARMED = "unarmed"
# How a dice line went for the party, so the story need not guess from its wording.
PASSED, FAILED = "passed", "failed"
MAX_LIVING_ENEMIES = 8
MAX_LISTED_ENEMIES = 16
MAX_EFFECT_ROLL = 120
MAX_GRANTS_PER_TURN = 3
MAX_GRANT_QUANTITY = 10
INCAPACITATING = {"incapacitated", "paralyzed", "petrified", "stunned", "unconscious"}
# In these a character cannot even try to dodge: Strength and Dexterity saves fail.
HELPLESS = {"paralyzed", "petrified", "stunned", "unconscious"}
# Conditions that give disadvantage on attack rolls and on ability checks.
HINDERS_ATTACKS = {"blinded", "frightened", "poisoned", "prone", "restrained"}
HINDERS_CHECKS = {"frightened", "poisoned"}
MAX_ITEM_REMOVALS = 3
# How much enemy experience value each character of a level adds to what a fight may hold.
# Chosen by simulation, so that a party of four seldom loses the largest fight.
ENEMY_XP_PER_LEVEL = {1: 100, 2: 200, 3: 300, 4: 400, 5: 550}
# Several creatures are worth more than their sum (2014 Basic Rules, Encounter Multipliers).
# A row is (at least so many, factor). A party of one or two uses the row above its own, a
# party of six the row below.
CROWD_FACTORS = ((15, 4.0), (11, 3.0), (7, 2.5), (3, 2.0), (2, 1.5), (1, 1.0), (0, 0.5))
# One creature alone may be worth this many times what the party can face as a group.
LONE_FACTOR = 1.5
GROUP_DC = 12  # for a group check a player declares; the DM sets its own
CLAIM_MEMORY = 4  # counts down as each action starts: covers the next three
ONLY_FROM_SEARCH = "Loot is found only with Search for loot"
NOT_THERE = "Nothing like that has been established, so nothing changes hands"
LOOTING = re.compile(r"\b(loot|search|scaveng|rummag|ransack|pillag|plunder)\w*", re.I)
SHOPPING = re.compile(r"\b(buy|bought|pay|paid|purchas|sell|sold|trad|barter|reward)\w*", re.I)
MAX_CONDITION_CHANGES = 3
_PRINTABLE = r"^[^\x00-\x1f\x7f]*$"


class Enemy(BaseModel):
    id: str
    monster: str
    name: str
    armor_class: int
    hp: int
    max_hp: int
    breath_spent: bool = False  # its breath weapon has been used
    turned: bool = False  # loses its next turn
    sapped: bool = False  # disadvantage on its next attack
    prone: bool = False  # attacks against it have advantage
    relentless_spent: bool = False  # it has already refused to fall once
    seared: bool = False  # damage that stops its next regeneration
    slots_used: dict[str, int] = Field(default_factory=dict)  # by spell level
    casts_used: dict[str, int] = Field(default_factory=dict)  # innate spells with a daily limit
    opened: bool = False  # it has attacked in this fight; before that it may shoot
    engaged: bool = False  # it fights hand to hand and does not go back to its bow
    reacted: bool = False  # its reaction is spent until its next turn
    spent: list[str] = Field(default_factory=list)  # powers used up, or still recharging
    reckless: bool = False  # easy to hit until its next turn
    large: bool = False  # a duergar that has grown
    facing: str = ""  # the character it last exchanged blows with, hand to hand
    splits: int = 0  # how often this ooze has been cut in two
    offspring: bool = False  # it came from such a cut, and is worth no experience of its own
    stunned_by: str = ""  # the monk whose next turn must end before it can act again
    stunned_turns: int = 0  # how many of the monk's turns have still to end
    vexed_by: list[str] = Field(default_factory=list)  # their next attack has advantage
    hidden: int = 0  # its Stealth total while nobody knows where it is, see `game/hiding.py`
    invisible: bool = False  # until it attacks, even if it was found
    ethereal: bool = False  # on the Ethereal Plane: `hidden`, and no search finds it
    wounds: int = 0  # by a Sword of Wounding: each bleeds as its turn begins
    unhealing: int = 0  # the hit points that sword took: they do not come back in a fight
    fades: int = 0  # how many of its turns may still begin before it vanishes
    possesses: str = ""  # the character whose body it is in, see `game/possession.py`


def _combine(*modes: Advantage) -> Advantage:
    """Advantage and disadvantage cancel each other out."""
    up, down = "advantage" in modes, "disadvantage" in modes
    if up == down:
        return "none"
    return "advantage" if up else "disadvantage"


class Combatant(BaseModel):
    id: str
    side: Literal["party", "enemy"]
    initiative: int


class Affliction(BaseModel):
    """Why a character has some conditions, and what ends them."""

    target_id: str
    source_id: str = ""  # the creature, if one caused it
    source: str = ""  # its name
    spell: str = ""  # the spell it cast, with which this ends
    conditions: list[str] = Field(default_factory=list)
    ability: str = ""  # a new saving throw at the end of each turn
    dc: int = 0
    escape_dc: int = 0  # to break free of a grip
    clings: bool = False  # a web holds on without the creature that threw it
    torn: int = 0  # the damage that web has taken
    # How often its creature's turn may still begin or end before it is over; 0: no limit.
    beats: int = 0
    hard: bool = False  # the repeated saving throws have disadvantage
    lasts: Literal["fight", "hour", "day", "cured"] = "fight"
    # Harm that lasts, see `game/ailments.py`.
    harm: Literal["", "drain", "weaken", "stone", "wound", "disease", "curse", "poison"] = ""
    name: str = ""
    dice: str = ""  # hit points lost each turn, or maximum hit points each long rest
    drained: int = 0  # maximum hit points it has taken
    weakened: int = 0  # Strength it has taken
    unhealing: Literal["", "all", "natural"] = ""  # what cannot heal its victim
    hinders: bool = False  # disadvantage on checks and Wisdom saves
    # A charm: whether any harm allows a new saving throw, or only what others do.
    rouses: Literal["", "any", "others"] = ""


class Restless(BaseModel):
    """Someone who will not stay dead, see `game/rising.py`."""

    character_id: str
    monster: str
    slow: bool = False  # only in the course of a long rest


class Untold(BaseModel):
    """Something done in a turn that is still open: the Dungeon Master tells it at its end."""

    action: str
    log: list[str]


class Encounter(BaseModel):
    enemies: list[Enemy] = Field(default_factory=list)
    # Some outlast the fight, until a rest.
    afflictions: list[Affliction] = Field(default_factory=list)
    # A night hag still follows the party, for so many more nights, see `game/nightmares.py`.
    haunter: str = ""
    haunted: int = Field(default=0, ge=0)
    spawned: int = 0
    order: list[Combatant] = Field(default_factory=list)  # empty outside combat
    current: int = 0
    round: int = 0
    manual: bool = False  # a human DM plays the monsters' turns
    # Whose described action in a fight the human DM has yet to answer.
    awaiting: str | None = None
    bonus_used: bool = False  # by whoever's turn it is
    bonus_spell: bool = False  # it was a spell, so only a cantrip may follow
    extra_actions: int = 0  # from Action Surge
    # The action is taken, and the turn stays open for a bonus action, see `open_turn.py`.
    acted: bool = False
    big_spell: bool = False  # the action was a spell of level 1 or more: no bonus-action spell
    off_hand: str = ""  # the light weapon just attacked with: another one may strike too
    untold: list[Untold] = Field(default_factory=list)
    once: list[str] = Field(default_factory=list)  # what one hit of this turn has had already
    reacted: list[str] = Field(default_factory=list)  # characters, until their next turn
    braved: list[str] = Field(default_factory=list)  # "character:power" that no longer works
    # Before a fight, see `game/ambush.py`: who is sneaking, with the roll, and for how many
    # more story actions. Then the characters and creatures it took by surprise.
    stealth: dict[str, int] = Field(default_factory=dict)
    stealth_left: int = 0
    surprised: list[str] = Field(default_factory=list)
    light: str = ""  # of the place, filled in as the game is loaded; see `game/light.py`
    doused: bool = False  # the party has put out its light
    restless: list[Restless] = Field(default_factory=list)
    # Characters the Dungeon Master has lately given inspiration, and for how many actions
    # of the party they get no more.
    inspired: dict[str, int] = Field(default_factory=dict)
    # Travelling actions since creatures last appeared, see `game/wandering.py`.
    quiet: int = 0

    @property
    def active_id(self) -> str | None:
        if 0 <= self.current < len(self.order):
            return self.order[self.current].id
        return None

    def begin_turn(self) -> None:
        """Nothing of this turn has been used yet."""
        self.bonus_used = self.bonus_spell = self.acted = self.big_spell = False
        self.extra_actions, self.off_hand, self.untold, self.once = 0, "", [], []


class RestPlan(BaseModel):
    activity: str = "sleep"  # sleep | watch_1 | watch_2 | watch_3
    hit_dice: int = 0
    ready: bool = False


class RestProposal(BaseModel):
    """A decision the whole party agrees on: a rest, a trip, or a way out of a fight."""

    kind: Literal["short", "long", "flee", "surrender", "negotiate", "travel"]
    proposed_by: str  # character id
    plans: dict[str, RestPlan] = Field(default_factory=dict)
    approach: str = ""  # the skill used to negotiate
    place: str = ""  # the name of the known place to travel to
    hours: int = 0  # how long the trip will take
    teleport: bool = False  # by the magic of whoever proposed it


class Remains(BaseModel):
    """A fallen monster nobody has searched yet."""

    monster: str
    name: str


class LootItem(BaseModel):
    id: str
    name: str
    quantity: int
    item_type: str
    properties: dict = Field(default_factory=dict)


class Loot(BaseModel):
    """What the party has found but not taken, and what is still to be searched."""

    remains: list[Remains] = Field(default_factory=list)
    items: list[LootItem] = Field(default_factory=list)
    gold_cp: int = 0
    # Story actions since the area was last searched; starts ready.
    since_search: int = 5
    # Loot just collected (item names, or "gold"), with the actions left during which
    # the story may not hand the same thing out again.
    claimed: dict[str, int] = Field(default_factory=dict)

    def claim(self, what: str) -> None:
        self.claimed = {**self.claimed, what.lower(): CLAIM_MEMORY}

    def age_claims(self) -> None:
        self.claimed = {k: v - 1 for k, v in self.claimed.items() if v > 1}


class Command(BaseModel):
    """What an owner told a companion to do when their turn ends."""

    action: Literal["attack", "help", "hold"]
    target_id: str = ""


class Companion(BaseModel):
    """A familiar, steed, summoned creature or ally that belongs to a character."""

    id: str
    owner_id: str
    monster: str
    name: str
    kind: Literal["familiar", "steed", "undead", "conjured", "ally", "summoned", "elemental"]
    hp: int
    max_hp: int
    command: Command | None = None  # None: it acts as it sees fit
    item: str = ""  # the staff it is made of, lost if it dies

    @property
    def can_attack(self) -> bool:
        # A familiar cannot attack; some creatures have nothing to attack with.
        return self.kind != "familiar" and bool(ALL_MONSTERS[self.monster].attacks)

    @property
    def armor_class(self) -> int:
        return ALL_MONSTERS[self.monster].armor_class


class ActiveSpell(BaseModel):
    """A spell or potion that lasts. What it does is in `rules/spell_effects.py` and
    `rules/potions.py`."""

    spell: str
    choice: str = ""  # the effect its caster chose, see `spell_effects.CHOICES`
    caster_id: str
    targets: list[str] = Field(default_factory=list)  # characters or enemies
    dc: int = 0  # for repeated saving throws
    rounds: int = 10  # left in a fight, for spells of minutes
    actions: int = 3  # its caster's actions left outside one
    potion: str = ""  # its name, if it was drunk; `spell` is then the effect it stands for
    power: int = 0  # temporary hit points it lends, or images left (see `MagicMixin._power`)
    # For one that strikes again, see `game/sustained.py`.
    dice: str = ""
    to_hit: int = 0
    fresh: bool = False  # it has struck in this turn already
    # For a readied action, see `game/readied.py`: what sets it off, whom it guards, and the
    # weapon or the spell that waits. `power` is then the level of the spell.
    trigger: str = ""
    ward: str = ""
    waits: str = ""


class GameState(BaseModel):
    spells: list[ActiveSpell] = Field(default_factory=list)
    companions: list[Companion] = Field(default_factory=list)
    characters: dict[str, Character] = Field(default_factory=dict)
    encounter: Encounter = Field(default_factory=Encounter)
    rest: RestProposal | None = None
    loot: Loot = Field(default_factory=Loot)


class Intent(BaseModel):
    """What the player declared. Everything except "free" is resolved before the DM speaks."""

    model_config = ConfigDict(extra="forbid")

    type: Literal[
        "free", "check", "attack", "cast", "use_item", "death_save", "pass",
        "escape", "wake", "stanch", "cut", "again", "change", "ready", "end",
    ] = "free"
    trigger: Literal["attacks", "casts", "appears"] | None = None  # of a readied action
    skill: str | None = Field(default=None, max_length=40, pattern=_PRINTABLE)
    save: bool = False
    group: bool = False  # the whole party attempts the check together
    # Players do not choose advantage: the rules and the DM decide it.
    target_id: str | None = Field(default=None, max_length=60, pattern=_PRINTABLE)
    item: str | None = Field(default=None, max_length=80, pattern=_PRINTABLE)
    spell: str | None = Field(default=None, max_length=40, pattern=_PRINTABLE)
    choice: str | None = Field(default=None, max_length=40, pattern=_PRINTABLE)  # its effect
    slot_level: int = Field(default=0, ge=0, le=9)
    smite: int = Field(default=0, ge=0, le=3)  # spell slot spent on Divine Smite
    charges: int = Field(default=0, ge=0, le=50)  # of a magic item; 0 is as few as it takes
    arrow: str | None = Field(default=None, max_length=80, pattern=_PRINTABLE)  # a magic one
    reckless: bool = False  # a barbarian's Reckless Attack
    stunning: bool = False  # a monk's Stunning Strike, on the first hit
    metamagic: Literal["empowered", "heightened", "twinned"] | None = None
    second_target_id: str | None = Field(default=None, max_length=60, pattern=_PRINTABLE)


def _required(value: str | None, label: str) -> str:
    if not value:
        raise RuleError(f"This action needs a {label}")
    return value
