"""Travel to a place the party knows: a decision of the whole party, like a rest.

The engine plays the trip out and says where it ends; the DM only tells it. It follows the
quickest way over the known roads and takes its hours. On the way the usual chance meetings
happen (see `wandering`): the longer the trip, the more of them are possible. A Helm of
Teleportation takes everybody there at once, and nobody meets them.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.game import atlas, combat
from app.game.clock import START, light_at
from app.game.engine import TurnContext
from app.game.journal import name_key
from app.game.place import KINDS, Place
from app.rules.character import Character, Item, RuleError
from app.rules.habitats import ROAD, SETTLEMENT

TRAVEL = "travel"  # the kind of a RestProposal
A_DAY = 8  # the party camps after so many hours on the road
MOST_STAGES = 6


@dataclass(frozen=True)
class Trip:
    hours: int
    stages: tuple[str, ...]  # the country at each point where somebody may turn up


def check_can_travel(turn: TurnContext, here: Place, there: Place) -> None:
    if turn.living_enemies():
        raise RuleError("You cannot travel while enemies are present")
    party = turn.state.characters.values()
    dying = [c.name for c in party if c.status == "dying"]
    if dying:
        raise RuleError(f"{', '.join(dying)} must be stabilised or healed first")
    if not any(c.status == "ok" and not turn.is_stone(c) for c in party):
        raise RuleError("Nobody is able to lead the way")
    if here.name and name_key(here.name) == name_key(there.name):
        raise RuleError("The party is there already")


def meetings(hours: int) -> int:
    """How many times somebody may turn up on such a long way."""
    if hours <= 1:
        return 1
    return 3 if hours <= 6 else min(MOST_STAGES, 3 + -(-(hours - 6) // 4))


def stages(kinds: Iterable[str], hours: int) -> tuple[str, ...]:
    """The country the trip leads through, from place to place. None between two places among
    people that are close by: they are often in the same town, and the game cannot tell."""
    places = tuple(kinds)
    if set(places) == {SETTLEMENT} and hours <= 1:
        return ()
    way = [places[0]]
    for kind in places[1:]:
        way += [ROAD, kind]
    way = [ROAD if kind in ("", SETTLEMENT) else kind for kind in way]
    count = meetings(hours)
    if count == 1:  # the wilder end of a short walk
        return (next((kind for kind in reversed(way) if kind != ROAD), ROAD),)
    if len(way) > count:  # the wild country on the way rather than the road through it
        wild = [n for n, kind in enumerate(way) if kind != ROAD]
        rest = [n for n, kind in enumerate(way) if kind == ROAD]
        if len(wild) > count:
            wild = _spread(wild, count)
        way = [way[n] for n in sorted((wild + rest)[:count])]
    return tuple(_spread(way, count))


def _spread(things: list, count: int) -> list:
    """So many of them, evenly from the first to the last; some more than once if need be."""
    return [things[round(n * (len(things) - 1) / (count - 1))] for n in range(count)]


def plan(visited: list[dict], roads: list[dict], here: Place, there: Place) -> Trip:
    """The way from where the party is, or from the last place it knows."""
    start = here.name or (visited[0]["name"] if visited else "")
    if name_key(start) == name_key(there.name):  # it only just left
        return Trip(1, stages((here.kind, there.kind), 1))
    if found := atlas.shortest(roads, start, there.name):
        names, hours = found
        kinds = {name_key(one["name"]): one["kind"] for one in visited}
        return Trip(hours, stages(
            (here.kind, *(kinds.get(name, "") for name in names[1:-1]), there.kind), hours))
    hours = atlas.guess(here.kind, there.kind)
    return Trip(hours, stages((here.kind, there.kind), hours))


def helm_of(character: Character) -> Item | None:
    """What could take the party anywhere at once."""
    return next((
        i for i in character.items
        if i.gear.charges and i.gear.charges.teleports and i.charges_left
        and (i.worn or not i.place)), None)


def resolve_travel(
    turn: TurnContext, here: Place, there: Place, how_often: str, trip: Trip | None = None,
    now: int = START,
) -> tuple[Place, str]:
    """Play the trip out on the scratch state. Returns where it ends, and what happened.
    `turn.minutes` is how long it took; `now` is the clock as the party sets out."""
    check_can_travel(turn, here, there)
    trip = trip or plan([], [], here, there)
    turn.record(f"The party sets out for {there.name}")
    turn.end_lasting("minutes", *(["hour"] if trip.hours > 1 else []))
    if trip.hours > 1:
        turn.end_afflictions("hour")
    turn.stop_sneaking()
    for number, country in enumerate(trip.stages, 1):
        turn.minutes = trip.hours * 60 * number // (len(trip.stages) + 1)
        stop = Place(kind=country)
        stop.light = light_at(now + turn.minutes, country, stop.light)
        turn.state.encounter.light = stop.light
        if met := turn.met_on_the_way(country, how_often):
            turn.record("The journey is interrupted")
            combat.sync(turn)
            return stop, (
                f"On the way to {there.name}, {KINDS[country]}, the party runs into {met}. The "
                "journey stops here and the fight begins; the party has not arrived."
            )
    turn.minutes = trip.hours * 60
    there = _by_the_clock(there, now + turn.minutes)
    turn.state.encounter.light = there.light
    turn.record(f"The party reaches {there.name}")
    camped = ", camping on the way," if trip.hours > A_DAY else ""
    return there, (
        f"The party travels to {there.name}, {KINDS[there.kind]}{camped} and arrives without "
        f"trouble after {told(trip.hours)}. It has been there before."
    )


def _by_the_clock(place: Place, now: int) -> Place:
    return place.model_copy(update={"light": light_at(now, place.kind, place.light)})


def told(hours: int) -> str:
    """"Three days" says more than "58 hours"."""
    if hours > A_DAY + 4:
        days = max(2, round((hours - 10) / 24) + 1) if hours > 20 else 1
        return "about a day" if days == 1 else f"about {days} days"
    return "about an hour" if hours == 1 else f"about {hours} hours"


def resolve_teleport(
    turn: TurnContext, here: Place, there: Place, bearer: Character, now: int = START,
) -> tuple[Place, str]:
    """A charge of the helm takes the whole party there. The engine lets it work every time."""
    check_can_travel(turn, here, there)
    helm = helm_of(bearer)
    if helm is None or bearer.status != "ok":
        raise RuleError(f"{bearer.name} can no longer take the party there")
    turn.spend_charge_of(bearer, helm)
    turn.record(f"{bearer.name} uses {helm.name} and takes the party to {there.name}")
    turn.end_lasting("minutes")
    turn.stop_sneaking()
    there = _by_the_clock(there, now)
    turn.state.encounter.light = there.light
    return there, (
        f"{bearer.name} speaks a word, and the magic of {helm.name} takes the whole party to "
        f"{there.name}, {KINDS[there.kind]}, in the blink of an eye. It has been there before."
    )
