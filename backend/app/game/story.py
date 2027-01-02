"""What the DM is reminded of from earlier turns, and the cleaning all story text gets."""

import re
from dataclasses import dataclass

HISTORY_TURNS = 8  # how many past turns the model hears about
FULL_HISTORY = 2  # of those, how many include the DM's reply
REPLY_SENTENCES = 2  # the last sentences of a reply are what the story continues from
REPLY_EXCERPT = 350  # characters, at most
ACTION_EXCERPT = 100
EVENT_HISTORY = 2  # an event turn only needs to know roughly where the party is
_UNSTORABLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")
# Small models sometimes continue with an invented copy of a prompt section.
_LEAKED_SECTION = re.compile(
    r"</?(?:journal|story_so_far|game_state|player_action|engine_results)>")
_INTERNAL = re.compile(r"^\s*(?:\*\*)?(?:DM|Dungeon Master)(?:\*\*)?:(?:\*\*)?\s*| \(id [\w-]+\)")
# A sentence ends at . ! ? or an ellipsis, plus any closing quote or bracket after it.
SENTENCE_END = re.compile(r"[.!?…][\"'”’)\]*]*(?=\s|$)")

_SENTENCE = re.compile(r".+?(?:[.!?\u2026][\"'\u201d\u2019)\]*]*(?=\s|$)\s*|$)")
_NUMBER = (
    r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty)")
_FIGURES = re.compile(
    rf"\b{_NUMBER} (?:(?:more|remaining|temporary) )?(?:hit points?|hp\b|"
    r"points? of (?:\w+ )?damage|damage\b)|"
    r"\b\d+ ?/ ?\d+ (?:hit points|hp)\b|\b(?:AC|DC|armor class) \d+|\b\d*d(?:4|6|8|10|12|20)\b",
    re.IGNORECASE)


@dataclass(frozen=True)
class HistoryEntry:
    actor: str
    action: str
    narrative: str


def clean(text: str) -> str:
    """Strip what the database cannot store from model output: control characters
    (other than newlines and tabs) and unpaired surrogates."""
    return _UNSTORABLE.sub("", text)


def without_leaks(text: str) -> str:
    """The model's text up to where it starts copying the prompt."""
    return _LEAKED_SECTION.split(clean(text))[0].strip()


def polish(narrative: str) -> str:
    """Remove the speaker label and internal ids that models sometimes copy."""
    return _INTERNAL.sub("", narrative).strip()


def without_figures(narrative: str) -> str:
    """The story without damage, hit points and dice that a model copied into it.

    "The ghoul cries out, dropping from 22 hit points to 17." loses what follows the comma. If
    the sentence is about nothing else it goes, unless it is all there is.
    """
    if not _FIGURES.search(narrative):
        return narrative
    paragraphs = []
    for paragraph in narrative.split("\n"):
        kept = []
        for sentence in _SENTENCE.findall(paragraph):
            if _FIGURES.search(sentence):
                clauses = re.split(r"(?=[,;] | [\u2013\u2014] |\u2014)", sentence.rstrip())
                clean_ones = [c for c in clauses if not _FIGURES.search(c)]
                if _FIGURES.search(clauses[0]):
                    continue
                end = "" if clean_ones[-1][-1] in ".!?\u2026\"\u201d" else "."
                sentence = f"{''.join(clean_ones).rstrip()}{end} "
            kept.append(sentence)
        paragraphs.append("".join(kept).rstrip())
    told = re.sub(r"\n{3,}", "\n\n", "\n".join(paragraphs)).strip()
    return told or narrative


def tidy(text: str) -> str:
    """Model text as players may see it."""
    return polish(without_leaks(text))


def fence(text: str) -> str:
    """Stop player-controlled text from closing or opening prompt sections."""
    return text.replace("<", "‹").replace(">", "›")


def _tail(text: str) -> str:
    """The end of a reply: its last sentences, which say where the story stands."""
    text = " ".join(text.split())  # paragraph breaks cost tokens and mean nothing here
    ends = [m.end() for m in SENTENCE_END.finditer(text)]
    start = ends[-(REPLY_SENTENCES + 1)] if len(ends) > REPLY_SENTENCES else 0
    excerpt = text[start:].strip()
    if len(excerpt) > REPLY_EXCERPT:
        excerpt = "…" + excerpt[-REPLY_EXCERPT:].lstrip()
    return excerpt


def story(history: list[HistoryEntry], event: bool) -> str:
    """Recent turns: the latest with an excerpt of the reply, older ones as one line."""
    recent = history[-(EVENT_HISTORY if event else HISTORY_TURNS):]
    entries = []
    for index, turn in enumerate(recent):
        line = f"{fence(turn.actor)}: {fence(turn.action[:ACTION_EXCERPT])}"
        # Events get no earlier replies: small models copy whatever they were shown.
        if not event and index >= len(recent) - FULL_HISTORY:
            line += f"\nDM: {fence(_tail(turn.narrative))}"
        entries.append(line)
    return "\n".join(entries) or "The adventure is just beginning. Set the scene."
