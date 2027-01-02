"""Resting is an event in the story: time passes, someone may keep watch, and
something may come out of the dark. The engine decides what happens; the DM tells it.
"""

from app.game import combat, companions
from app.game.clock import LONG_REST, SHORT_REST
from app.game.engine import RestProposal, TurnContext
from app.game.instants import BERRY
from app.rules.character import Character, RuleError
from app.rules.habitats import SETTLEMENT, residents

WATCH_DC = 12
# Per watch shift, a d20 roll at or below this brings an encounter.
ENCOUNTER_ON = {"long": 3, "short": 2}
SHIFTS = {"long": 3, "short": 1}
SHIFT_NAMES = ("first watch", "second watch", "third watch")
# Who comes while nobody knows where the party is. Elsewhere it is whoever lives there and is
# no stronger than these.
NIGHT_PROWLERS = ("wolf", "goblin", "bandit", "skeleton", "orc")
PROWLER_XP, STRONG_PROWLER_XP = 50, 100  # from level 3 on
MAX_ATTACKERS = 4


def activities(kind: str) -> list[str]:
    return ["sleep", *(f"watch_{n}" for n in range(1, SHIFTS[kind] + 1))]


def participants(turn: TurnContext) -> list[Character]:
    return [c for c in turn.state.characters.values() if c.status != "dead"]


def check_can_rest(turn: TurnContext) -> None:
    if turn.living_enemies():
        raise RuleError("You cannot rest while enemies are present")
    dying = [c.name for c in turn.state.characters.values() if c.status == "dying"]
    if dying:
        raise RuleError(f"{', '.join(dying)} must be stabilised or healed first")


def _spawn_attackers(turn: TurnContext, resting: list[Character], place: str) -> None:
    level = max(c.level for c in resting)
    pool = NIGHT_PROWLERS if level >= 3 else NIGHT_PROWLERS[:4]
    if place:
        pool = residents(place, level, STRONG_PROWLER_XP if level >= 3 else PROWLER_XP)
    monster = pool[turn.die(len(pool)) - 1]
    count = min(MAX_ATTACKERS, (len(resting) + 1) // 2 + (1 if level >= 3 else 0))
    for _ in range(count):
        turn.spawn_enemy(monster)


def _raise_alarm(turn: TurnContext, watchers: list[Character], trancers: list[Character]) -> bool:
    """Watchers listen normally; a trancing elf is only half aware."""
    alerted = False
    for character, advantage in (
        *((c, "none") for c in watchers), *((c, "disadvantage") for c in trancers)
    ):
        bonus = character.proficiency_bonus if character.feat == "alert" else 0
        roll = turn.check(character, "perception", advantage, bonus=bonus, dc=WATCH_DC)
        heard = roll.total >= WATCH_DC
        turn.record(
            f"{character.name} perception vs DC {WATCH_DC}: {roll.breakdown}, "
            f"{'hears them coming' if heard else 'notices nothing'}"
        )
        alerted = alerted or heard
    return alerted


def _hit_dice(proposal: RestProposal, character: Character) -> int:
    plan = proposal.plans.get(character.id)
    return min(plan.hit_dice if plan else 0, character.hit_dice_remaining)


def _song(turn: TurnContext, resting: list[Character]) -> bool:
    """Whether a bard among them is awake enough to play a Song of Rest."""
    return any(c.has("song_of_rest") and c.hp > 0 and not turn.is_stone(c) for c in resting)


def resolve_night(turn: TurnContext, proposal: RestProposal, place: str = "") -> bool:
    """Play the rest out on the scratch state. Returns False if it was interrupted.

    Among people (`place` is a settlement) only the risen dead come for the party.
    """
    check_can_rest(turn)
    kind = proposal.kind
    resting = participants(turn)
    if not resting:
        raise RuleError("There is nobody left to rest")

    def activity(character: Character) -> str:
        plan = proposal.plans.get(character.id)
        chosen = plan.activity if plan else "sleep"
        # The unconscious cannot stand guard, and neither can a statue.
        awake = character.hp > 0 and not turn.is_stone(character)
        return chosen if awake and chosen in activities(kind) else "sleep"

    turn.record(f"The party begins a {kind} rest")
    whole = LONG_REST if kind == "long" else SHORT_REST
    turn.minutes = whole
    turn.dismiss_companions("conjured", "summoned", "elemental")  # they do not last through a rest
    sheltered = turn.sheltered()
    turn.end_lasting("minutes")
    turn.stop_sneaking()
    risen = turn.who_rises(kind)
    rise_at = turn.die(SHIFTS[kind]) if risen else 0
    for shift in range(1, SHIFTS[kind] + 1):
        watchers = [c for c in resting if activity(c) == f"watch_{shift}"]
        names = ", ".join(c.name for c in watchers) or "nobody"
        label = SHIFT_NAMES[shift - 1] if kind == "long" else "watch"
        turn.record(f"{label.capitalize()}: {names} on guard")
        if shift == rise_at:
            turn.rise(risen)
        elif place == SETTLEMENT or turn.die(20) > ENCOUNTER_ON[kind]:
            continue
        else:
            _spawn_attackers(turn, resting, place)
        sleepers = [c for c in resting if c not in watchers]
        trancers = [c for c in sleepers if c.race == "elf" and c.hp > 0]
        if _raise_alarm(turn, watchers, trancers):
            turn.record("The alarm is raised and the party is on its feet before the attack")
        else:
            turn.record("The attackers take the party by surprise")
            turn.state.encounter.surprised = [c.id for c in sleepers or resting]
        if kind == "long" and shift > 1:
            # Rules: an interrupted long rest of an hour or more still counts as short.
            turn.record(
                "The long rest is interrupted; the hours already slept count as a short rest"
            )
            turn.end_lasting("hour")
            turn.end_afflictions("hour")
            song = _song(turn, resting)
            for character in resting:
                if character.hp > 0:
                    for line in character.short_rest(
                        _hit_dice(proposal, character), turn.rng, song
                    ):
                        turn.record(line)
        else:
            turn.record(f"The {kind} rest is interrupted; no one gains its benefits")
        turn.minutes = whole * shift // (SHIFTS[kind] + 1)
        # Surprise means disadvantage on initiative; faster monsters strike first.
        combat.sync(turn)
        return False

    turn.end_lasting("hour", *(["day"] if kind == "long" else []))
    restless = turn.visited(
        [c for c in resting if activity(c) == "sleep"], sheltered) if kind == "long" else None
    turn.end_afflictions("fight", "hour")
    if kind == "long":
        turn.end_afflictions("day", but=restless)
        turn.endure_night(resting)
        if restless and restless.status != "dead":
            turn.give_nightmares(restless)
    for character in participants(turn):  # a disease may have taken someone
        if character is restless:
            continue
        if character.hp == 0:
            character.heal_character(1, "luck")
            turn.record(f"{character.name} comes round with 1 HP")
        if kind == "long":
            for berries in [i for i in character.items if i.name == BERRY]:
                character.remove_item(berries.id, berries.quantity)
            lines = character.long_rest()
            turn.recharge(character)
        else:
            lines = character.short_rest(
                _hit_dice(proposal, character), turn.rng, _song(turn, resting))
        for line in lines:
            turn.record(line)
    companions.after_rest(turn, kind == "long")
    turn.record("The rest passes without further trouble")
    return True
