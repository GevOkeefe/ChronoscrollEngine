"""Leaving a fight is an event in the story: the party flees, surrenders or talks.
The engine decides whether it works; the DM tells what happens.
"""

from app.game.engine import FAILED, PASSED, Enemy, RestProposal, TurnContext
from app.rules.character import Character, RuleError
from app.rules.data import MONSTERS

ENCOUNTER_KINDS = ("flee", "surrender", "negotiate")
SOCIAL_APPROACHES = ("persuasion", "intimidation", "deception")
BEAST_APPROACH = "animal_handling"
FLEE_DC = 12
NEGOTIATE_BASE_DC = 11
MAX_DC = 18


def conscious(turn: TurnContext) -> list[Character]:
    return [c for c in turn.state.characters.values() if c.hp > 0]


def _temperaments(enemies: list[Enemy]) -> set[str]:
    return {MONSTERS[e.monster].temperament for e in enemies}


def check_can_leave(turn: TurnContext, kind: str, approach: str) -> None:
    """Refuse attempts that could never work, before anyone pays for them."""
    enemies = turn.living_enemies()
    if not enemies:
        raise RuleError("There are no enemies to get away from")
    standing = conscious(turn)
    if kind != "surrender" and not standing:
        raise RuleError("Nobody is conscious; the party can only surrender")
    kinds = _temperaments(enemies)
    if kind == "surrender" and standing and kinds != {"talks"}:
        raise RuleError("These enemies will not accept a surrender")
    if kind == "negotiate":
        if "mindless" in kinds:
            raise RuleError("Some of these enemies cannot be reasoned with")
        if len(kinds) > 1:
            raise RuleError("One approach cannot work on beasts and talkers at once")
        if kinds == {"beast"} and approach != BEAST_APPROACH:
            raise RuleError("Only Animal Handling can calm beasts")
        if kinds == {"talks"} and approach not in SOCIAL_APPROACHES:
            raise RuleError("Choose Persuasion, Intimidation or Deception")


def _flee(turn: TurnContext, runners: list[Character]) -> bool:
    caught = []
    for character in runners:
        skill = max(("athletics", "acrobatics"), key=character.skill_modifier)
        roll = turn.check(character, skill, dc=FLEE_DC)
        passed = roll.total >= FLEE_DC
        if not passed:
            caught.append(character)
        turn.record(
            f"{character.name} {skill} to get away vs DC {FLEE_DC}: {roll.breakdown}, "
            f"{'clear' if passed else 'caught'}", PASSED if passed else FAILED,
        )
    turn.leave_party_openings(caught)
    if not turn.living_enemies():  # one of them met its end on a shield of ice, say
        turn.end_if_won()
        return True
    if len(caught) * 2 <= len(runners):  # a group check: half the party carries the rest
        turn.stay_haunted()
        turn.end_encounter("The party escapes; the encounter is over")
        return True
    turn.record("The party fails to break away", FAILED)
    return False


def _surrender(turn: TurnContext) -> bool:
    if "talks" not in _temperaments(turn.living_enemies()):
        turn.stay_haunted()
        turn.end_encounter("The creatures lose interest in the fallen and move on")
        return True
    for character in turn.state.characters.values():
        if character.gold_cp:
            turn.record(f"{character.name} is stripped of {character.gold_cp / 100:g} gp")
            character.gold_cp = 0
    turn.stay_haunted()
    turn.end_encounter("The surrender is accepted; the fighting is over")
    return True


def _negotiate(turn: TurnContext, proposal: RestProposal) -> bool:
    standing = conscious(turn)
    speaker = next((c for c in standing if c.id == proposal.proposed_by), standing[0])
    helped = any(
        c.id != speaker.id and c.id in proposal.plans and proposal.plans[c.id].ready
        for c in standing
    )
    dc = min(MAX_DC, NEGOTIATE_BASE_DC + len(turn.living_enemies()))
    roll = turn.check(speaker, proposal.approach, "advantage" if helped else "none", dc=dc)
    success = roll.total >= dc
    turn.record(
        f"{speaker.name} {proposal.approach} vs DC {dc}: {roll.breakdown}, "
        f"{'success' if success else 'failure'}", PASSED if success else FAILED,
    )
    if success:
        # Talking your way past monsters overcomes them as surely as fighting.
        turn.record(turn.award_xp(turn.living_enemies()))
        turn.end_encounter("The enemies stand down; the encounter is over")
    else:
        turn.record("The talks break down", FAILED)
    return success


def resolve_departure(turn: TurnContext, proposal: RestProposal) -> bool:
    """Play out the party's decision. Returns True if the encounter ended."""
    check_can_leave(turn, proposal.kind, proposal.approach)
    if proposal.kind == "negotiate":
        return _negotiate(turn, proposal)
    left = _flee(turn, conscious(turn)) if proposal.kind == "flee" else _surrender(turn)
    if left:  # whatever lay on that field is left behind
        turn.state.loot.remains, turn.state.loot.items = [], []
        turn.state.loot.gold_cp = 0
    return left
