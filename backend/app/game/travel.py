"""Travel to a place the party knows: a decision of the whole party, like a rest.

The engine plays the trip out and says where it ends; the DM only tells it. On the way the
usual chance meetings happen (see `wandering`): a trip counts as three travelling actions.
"""

from app.game import combat
from app.game.engine import TurnContext
from app.game.journal import name_key
from app.game.place import KINDS, Place
from app.rules.character import RuleError
from app.rules.habitats import ROAD, SETTLEMENT

TRAVEL = "travel"  # the kind of a RestProposal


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


def stages(here: Place, there: Place) -> tuple[str, ...]:
    """The country the trip leads through. None between two places among people: they are
    often in the same town, and the game cannot tell."""
    if here.kind == there.kind == SETTLEMENT:
        return ()
    return tuple(
        ROAD if kind in ("", SETTLEMENT) else kind for kind in (here.kind, ROAD, there.kind))


def resolve_travel(
    turn: TurnContext, here: Place, there: Place, how_often: str
) -> tuple[Place, str]:
    """Play the trip out on the scratch state. Returns where it ends, and what happened."""
    check_can_travel(turn, here, there)
    turn.record(f"The party sets out for {there.name}")
    turn.end_lasting("minutes")
    turn.stop_sneaking()
    for country in stages(here, there):
        turn.state.encounter.light = Place(kind=country).light
        if met := turn.met_on_the_way(country, how_often):
            turn.record("The journey is interrupted")
            combat.sync(turn)
            return Place(kind=country), (
                f"On the way to {there.name}, {KINDS[country]}, the party runs into {met}. The "
                "journey stops here and the fight begins; the party has not arrived."
            )
    turn.state.encounter.light = there.light
    turn.record(f"The party reaches {there.name}")
    return there, (
        f"The party travels to {there.name}, {KINDS[there.kind]}, and arrives without trouble. "
        "It has been there before."
    )
