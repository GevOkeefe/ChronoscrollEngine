"""The map: how far the known places are from each other, and where each one is drawn.

A road is two places and the hours between them on foot. Positions are only for the eye: the
server sets each one once, so that the map never jumps. Everything here is pure; the lists
live in a row of `sessions`.
"""

import heapq
import math
from zlib import crc32

from app.game.journal import name_key
from app.game.place import MOST_HOURS, Place, remember
from app.rules.habitats import SETTLEMENT

# The hours to or from such a place when the story has not said how far it is.
_FAR = {SETTLEMENT: 1, "road": 2, "forest": 3, "underground": 2, "ruins": 3, "mountains": 5,
        "swamp": 5, "water": 3, "desert": 8, "snow": 8}
_ROOM = 1.1  # the least distance between two places on the map


def guess(here: str, there: str) -> int:
    """Hours between two kinds of place."""
    return max(_FAR.get(here, 1), _FAR.get(there, 1))


def is_hours(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MOST_HOURS


def _ends(road: dict) -> frozenset[str]:
    return frozenset(name_key(name) for name in road["between"])


def set_road(roads: list[dict], one: str, other: str, hours: int) -> list[dict]:
    """The roads with this one on them, at its new length if it was there before."""
    ends = frozenset((name_key(one), name_key(other)))
    return [*(r for r in roads if _ends(r) != ends), {"between": [one, other], "hours": hours}]


def has_road(roads: list[dict], one: str, other: str) -> bool:
    return frozenset((name_key(one), name_key(other))) in map(_ends, roads)


def shortest(roads: list[dict], start: str, goal: str) -> tuple[list[str], int] | None:
    """The places on the quickest way, both ends included, and its hours."""
    near: dict[str, list[tuple[str, int]]] = {}
    for road in roads:
        one, other = (name_key(name) for name in road["between"])
        near.setdefault(one, []).append((other, road["hours"]))
        near.setdefault(other, []).append((one, road["hours"]))
    start, goal = name_key(start), name_key(goal)
    queue, seen = [(0, [start])], set()
    while queue:
        hours, way = heapq.heappop(queue)
        if way[-1] == goal:
            return way, hours
        if way[-1] in seen:
            continue
        seen.add(way[-1])
        for place, more in near.get(way[-1], []):
            heapq.heappush(queue, (hours + more, [*way, place]))
    return None


def arrive(
    visited: list[dict], roads: list[dict], place: Place, hours: int | None = None,
) -> tuple[list[dict], list[dict]]:
    """Both lists once the party is at this place. A road is added from the last place it
    was at, unless the map knows a way already or the party came without one (0 hours)."""
    before = visited[0] if visited else None
    now = remember(visited, place)
    if now is visited or now == visited:
        return drawn(now, roads), roads
    known = {name_key(one["name"]) for one in now}
    roads = [r for r in roads if _ends(r) <= known]
    if before and hours != 0 and name_key(before["name"]) in known - {name_key(place.name)} and (
        shortest(roads, before["name"], place.name) is None
    ):
        if not is_hours(hours):
            hours = guess(before["kind"], place.kind)
        roads = set_road(roads, before["name"], place.name, hours)
    return drawn(now, roads), roads


def without(roads: list[dict], name: str) -> list[dict]:
    """The roads once a place is taken off the map. Its neighbours stay connected."""
    gone = name_key(name)
    cut = [r for r in roads if gone in _ends(r)]
    kept = [r for r in roads if gone not in _ends(r)]
    ends = [(next((n for n in r["between"] if name_key(n) != gone), ""), r["hours"]) for r in cut]
    for (one, near), (other, far) in zip(ends, ends[1:]):
        if shortest(kept, one, other) is None:
            kept = set_road(kept, one, other, min(MOST_HOURS, near + far))
    return kept


def drawn(visited: list[dict], roads: list[dict]) -> list[dict]:
    """The places with a position each. Those that have one keep it."""
    spots = {name_key(p["name"]): (p["x"], p["y"]) for p in visited if "x" in p}
    for place in reversed(visited):  # the oldest first
        key = name_key(place["name"])
        if key in spots:
            continue
        ties = [(next(iter(_ends(r) - {key}), ""), r["hours"]) for r in roads if key in _ends(r)]
        anchor, hours = next(((spots[end], h) for end, h in ties if end in spots), (None, 4))
        if anchor is None:
            anchor = next(reversed(spots.values()), None)
        spots[key] = _spot(key, anchor, hours, list(spots.values())) if anchor else (0.0, 0.0)
    return [
        {**p, "x": spots[name_key(p["name"])][0], "y": spots[name_key(p["name"])][1]}
        for p in visited
    ]


def _spot(
    key: str, anchor: tuple[float, float], hours: int, taken: list[tuple[float, float]],
) -> tuple[float, float]:
    """A free spot as far from its neighbour as the hours ask for, in some direction that
    depends on the name."""
    far = 1.3 + 0.45 * math.log2(hours)
    turned = crc32(key.encode()) % 360
    for step in range(12):
        best, room = None, 0.0
        for n in range(16):
            angle = math.radians(turned + n * 22.5)
            # Flatter than wide: names need room beside each other.
            spot = (round(anchor[0] + far * math.cos(angle), 2),
                    round(anchor[1] + 0.8 * far * math.sin(angle), 2))
            free = min(math.dist(spot, other) for other in taken)
            if free > room + 0.01:
                best, room = spot, free
        if best and (room >= _ROOM or step == 11):
            return best
        far += 0.5
    return anchor
