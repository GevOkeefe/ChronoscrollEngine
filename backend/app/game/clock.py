"""What time it is in the story, in minutes since midnight before the first day.

The server counts: an action in the story, a rest and a trip take their time, a fight takes
none. The story may say that dawn breaks, and then the clock follows it, but never backward.
"""

from app.rules.habitats import SETTLEMENT

DAY = 24 * 60
START = 8 * 60  # the first morning
ACTION, SHORT_REST, LONG_REST = 10, 60, 8 * 60

# When each part of the day begins, and the hour a story means by it.
_PARTS = (("night", 0, 22), ("dawn", 5, 6), ("morning", 7, 8), ("midday", 11, 12),
          ("afternoon", 14, 15), ("dusk", 18, 19), ("night", 21, 22))
PARTS = tuple(dict.fromkeys(name for name, _, _ in _PARTS))
_MEANT = {name: hour for name, _, hour in _PARTS}
# "Morning" a little after noon is a slip of the model, not the next day.
_MOST_AHEAD = 18 * 60


def part_of(clock: int) -> str:
    hour = clock % DAY // 60
    return next(name for name, begins, _ in reversed(_PARTS) if hour >= begins)


def follow(clock: int, part: str) -> int:
    """The clock once the story has said what part of the day it is."""
    if part not in PARTS or part == part_of(clock):
        return clock
    ahead = (_MEANT[part] * 60 - clock) % DAY
    return clock + ahead if ahead <= _MOST_AHEAD else clock


def light_at(clock: int, kind: str, otherwise: str = "") -> str:
    """How light it is there by the clock; `otherwise` below ground, where it does not count."""
    if kind in ("", "underground"):
        return otherwise
    if part_of(clock) != "night":
        return "sun"
    return "lit" if kind == SETTLEMENT else "dark"


def view(clock: int) -> dict:
    """For the players."""
    return {"day": clock // DAY + 1, "time": f"{clock % DAY // 60:02}:{clock % 60:02}",
            "part": part_of(clock)}


def prompt_line(clock: int) -> str:
    """For the Dungeon Master."""
    now = view(clock)
    return (f"It is day {now['day']} of the adventure, {now['part']} (about {now['time']}), "
            "unless the story so far has said otherwise.")
