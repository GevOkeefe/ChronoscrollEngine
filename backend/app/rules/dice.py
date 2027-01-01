"""Dice notation parsing and rolling. The server is the only place dice are rolled."""

import random
import re
from dataclasses import asdict, dataclass
from typing import Literal, Protocol

MAX_DICE = 100
MAX_SIDES = 1000
MAX_TERMS = 10
MAX_MODIFIER = 10_000
MAX_NOTATION_LENGTH = 60

Advantage = Literal["none", "advantage", "disadvantage"]

_TERM = re.compile(r"([+-])(?:(\d{0,4})d(\d{1,5})|(\d{1,6}))")


class RandomSource(Protocol):
    def randint(self, a: int, b: int) -> int: ...


_system_rng = random.SystemRandom()


class DiceError(ValueError):
    pass


@dataclass(frozen=True)
class TermResult:
    term: str
    sign: int
    rolls: list[int]
    subtotal: int


@dataclass(frozen=True)
class RollResult:
    notation: str
    total: int
    terms: list[TermResult]
    modifier: int
    breakdown: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Again:
    """Low dice that may be rolled once more, the lowest first. Used up as they are."""

    left: int
    most: int = 0  # the highest number that still counts as low; 0: half the die's sides

    def over(self, rolls: list[int], sides: int, rng: RandomSource) -> None:
        for index in sorted(range(len(rolls)), key=lambda i: rolls[i]):
            if self.left and rolls[index] <= (self.most or sides // 2):
                rolls[index] = rng.randint(1, sides)
                self.left -= 1


def roll_dice(
    notation: str, rng: RandomSource | None = None, again: Again | None = None
) -> RollResult:
    """Roll notation such as "2d6+3" or "1d20-1+1d4".

    Returns the integer total together with every individual die.
    """
    rng = rng or _system_rng
    text = notation.replace(" ", "").lower()
    if not text or len(text) > MAX_NOTATION_LENGTH:
        raise DiceError("Dice notation is empty or too long")
    if text[0] not in "+-":
        text = "+" + text

    matches = list(_TERM.finditer(text))
    if "".join(m.group(0) for m in matches) != text or len(matches) > MAX_TERMS:
        raise DiceError(f"Invalid dice notation: {notation!r}")

    terms: list[TermResult] = []
    modifier = 0
    dice_count = 0
    parts: list[str] = []
    for match in matches:
        sign_text, count_text, sides_text, flat_text = match.groups()
        sign = 1 if sign_text == "+" else -1
        if flat_text is not None:
            value = int(flat_text)
            if value > MAX_MODIFIER:
                raise DiceError("Modifier is too large")
            modifier += sign * value
            parts.append(f"{sign_text} {value}")
            continue
        count = int(count_text or 1)
        sides = int(sides_text)
        dice_count += count
        if count < 1 or dice_count > MAX_DICE:
            raise DiceError(f"Dice count must be between 1 and {MAX_DICE}")
        if not 2 <= sides <= MAX_SIDES:
            raise DiceError(f"Die sides must be between 2 and {MAX_SIDES}")
        rolls = [rng.randint(1, sides) for _ in range(count)]
        if again:
            again.over(rolls, sides, rng)
        term = f"{count}d{sides}"
        terms.append(TermResult(term, sign, rolls, sign * sum(rolls)))
        parts.append(f"{sign_text} {term} {rolls}")

    total = sum(t.subtotal for t in terms) + modifier
    summary = " ".join(parts).removeprefix("+ ")
    return RollResult(
        notation=notation.strip(),
        total=total,
        terms=terms,
        modifier=modifier,
        breakdown=f"{summary} = {total}",
    )


@dataclass(frozen=True)
class D20Result:
    total: int
    natural: int
    rolls: list[int]
    modifier: int
    advantage: Advantage
    breakdown: str


def roll_d20(
    modifier: int = 0, advantage: Advantage = "none", rng: RandomSource | None = None
) -> D20Result:
    rng = rng or _system_rng
    rolls = [rng.randint(1, 20) for _ in range(1 if advantage == "none" else 2)]
    natural = min(rolls) if advantage == "disadvantage" else max(rolls)
    total = natural + modifier
    label = "" if advantage == "none" else f" ({advantage})"
    breakdown = f"d20 {rolls}{label} {modifier:+d} = {total}"
    return D20Result(total, natural, rolls, modifier, advantage, breakdown)
