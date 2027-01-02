"""Questions to a player in the middle of a turn: use this reaction? roll again?

The engine is plain code that runs from start to finish, so a turn that may have to wait
is played in a thread of its own (`playing.py`). There it puts a question with
`AskerMixin.put_to` and sleeps until the player answers, the time is up or nobody is there to
ask. The session keeps its place in the queue meanwhile, no database lock is held, and
nothing is saved before the whole turn is over: if the server stops, the turn never happened.
"""

import asyncio
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, InvalidStateError
from dataclasses import dataclass, field

from app.game.state import GameState
from app.models import new_id
from app.rules.character import Character
from app.rules.reactions import REACTIONS, mode

SECONDS = 20.0  # to answer one question
PATIENCE = 120.0  # for all the questions of one turn; then the rest is not asked
SPARE = 5.0  # the engine waits this much longer, should the event loop be gone
SHOWN_LINES = 6  # of the dice log, so the player sees what led to the question

YES, NO = "yes", "no"


@dataclass(frozen=True)
class Question:
    """What one player has to decide. `default` is the answer when nobody can be asked."""

    character_id: str
    player_id: str
    character: str  # the name
    kind: str  # "reaction" or "inspiration"
    title: str
    text: str  # what is at stake
    cost: str = ""
    options: tuple[tuple[str, str], ...] = ((YES, "Yes"),)  # besides "no": key and label
    default: str = NO
    refusal: str = "No"  # the label of "no"
    log: tuple[str, ...] = ()
    id: str = field(default_factory=new_id)


class Asker:
    """Puts the questions of one turn to the players. Made on the event loop, and called
    from the thread in which the engine plays the turn."""

    def __init__(
        self, show: Callable[[dict | None], None], present: Callable[[str], bool],
    ) -> None:
        self._loop = asyncio.get_running_loop()
        self._loop_thread = threading.get_ident()
        self._show, self._present = show, present
        self._left = PATIENCE
        self._closed = False
        self._answer: Future[str] | None = None
        self._until = 0.0
        self.question: Question | None = None  # the one that is open
        self.waited = 0.0  # seconds, all together

    # --- in the engine's thread ---------------------------------------------

    def put(self, question: Question) -> str:
        """Ask and wait. No answer in time means no."""
        seconds = min(SECONDS, self._left)
        # Waiting on the event loop itself would stop the server.
        if self._closed or seconds <= 0 or threading.get_ident() == self._loop_thread:
            return question.default
        answer: Future[str] = Future()
        started = time.monotonic()
        try:
            self._loop.call_soon_threadsafe(self._open, question, answer, seconds)
        except RuntimeError:  # the server has stopped
            return question.default
        try:
            given = answer.result(seconds + SPARE)
        except TimeoutError:
            given = NO
        spent = time.monotonic() - started
        self._left -= spent
        self.waited += spent
        return given

    # --- on the event loop ----------------------------------------------------

    def _open(self, question: Question, answer: "Future[str]", seconds: float) -> None:
        if self._closed or not self._present(question.player_id):
            answer.set_result(question.default)
            return
        self.question, self._answer = question, answer
        self._until = time.monotonic() + seconds
        self._loop.call_later(seconds, self.settle, question.id, NO)
        self._show(self.view())

    def settle(self, question_id: str, answer: str) -> bool:
        """Whether the question was still open."""
        if self.question is None or self.question.id != question_id:
            return False
        waiting, self.question, self._answer = self._answer, None, None
        self._show(None)
        try:
            waiting.set_result(answer)
        except InvalidStateError:
            return False
        return True

    def close(self) -> None:
        """Nobody waits for this turn any more: everything still to come gets its default."""
        self._closed = True
        if self.question:
            self.settle(self.question.id, NO)

    def view(self) -> dict | None:
        question = self.question
        if question is None:
            return None
        return {
            "id": question.id, "player_id": question.player_id,
            "character_id": question.character_id, "character": question.character,
            "kind": question.kind, "title": question.title, "text": question.text,
            "cost": question.cost, "log": list(question.log),
            "options": [
                *({"key": key, "label": label} for key, label in question.options),
                {"key": NO, "label": question.refusal},
            ],
            "seconds": SECONDS, "left": round(max(0.0, self._until - time.monotonic()), 1),
        }


class AskerMixin:
    """The part of TurnContext that puts questions to players."""

    state: GameState
    asker: Asker | None = None  # without one (tests, simulations) the default counts

    def put_to(self, character: Character, kind: str, title: str, text: str, **more) -> str:
        """The player's answer: the key of an option, or "no"."""
        question = Question(
            character_id=character.id, player_id=character.player_id, character=character.name,
            kind=kind, title=title, text=text, log=tuple(self.log[-SHOWN_LINES:]), **more,
        )
        return self.asker.put(question) if self.asker else question.default

    def reacts(
        self, character: Character, key: str, what: str, cost: str = "",
        options: tuple[tuple[str, str], ...] = (),
    ) -> str:
        """Whether a character takes a reaction they could take now: "" or the chosen option.
        The first option is the one taken without asking."""
        reaction, how = REACTIONS[key], mode(character, key)
        options = options or ((YES, f"Use {reaction.name}"),)
        if how != "ask":
            return options[0][0] if how == "auto" else ""
        # With nobody to ask, what costs nothing is taken and what costs something is not.
        answer = self.put_to(
            character, "reaction", reaction.name, what, cost=cost, options=options,
            default=NO if reaction.cost else options[0][0],
        )
        return "" if answer == NO else answer
