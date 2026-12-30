"""The reply as it is shown while the model writes it."""

import pytest

from app.game.dm import HistoryEntry, send_prompt_to_dm
from app.game.draft import Draft
from app.llm.base import Step
from tests.conftest import FakeProvider, _FakeConversation
from tests.test_llm import STALE, dm_context, run


def drafting(clock=None):
    sent = []
    ticks = iter(range(1000))
    return Draft(sent.append, clock or (lambda: next(ticks))), sent


def test_drafts_are_cleaned_like_the_final_text():
    draft, sent = drafting()
    draft.writing("DM")  # too short to tell a label from a word
    draft.writing("**DM:** The wolf (id wolf-1) growls\x00 low.")
    draft.writing("DM: The wolf growls low. <game_state>{secret}")
    assert sent == ["The wolf growls low."]


@pytest.mark.parametrize("text, shown", [
    ("The wolf growls and steps <", "The wolf growls and steps"),
    ("The wolf growls and steps <story_so", "The wolf growls and steps"),
    ("The wolf growls and steps (id wol", "The wolf growls and steps"),
    ("The wolf growls (it is old", "The wolf growls (it is old"),
])
def test_an_unfinished_tag_is_held_back(text, shown):
    draft, sent = drafting()
    draft.writing(text)
    assert sent == [shown]


def test_drafts_are_sent_a_few_times_a_second_and_the_last_one_always():
    now = [0.0]
    draft, sent = drafting(lambda: now[0])
    words = "The wolf growls low and circles the fire".split()
    for count in range(5, len(words) + 1):
        now[0] += 0.1
        draft.writing(" ".join(words[:count]))
    assert len(sent) == 2
    draft.step_done(" ".join(words))
    assert sent[-1] == " ".join(words)


def test_text_before_a_tool_call_stays_and_a_rewrite_starts_over():
    draft, sent = drafting()
    draft.step_done("You reach for the lever.")
    draft.writing("It snaps off in your hand")
    assert sent[-1] == "You reach for the lever.\n\nIt snaps off in your hand"
    draft.restart()
    assert sent[-1] == ""
    draft.writing("Another telling of the story")
    assert sent[-1] == "Another telling of the story"


def test_a_repeated_reply_is_replaced_on_screen_too():
    provider = FakeProvider()
    provider.pieces = 0.001
    replies = [[Step(text=STALE)], [Step(text="A new thing happens in the hall at last.")]]
    provider.start = lambda *args, **more: _FakeConversation(provider, replies.pop(0))
    context = dm_context(provider)
    context.history = [HistoryEntry("Ada", "Tell me your name", STALE)] * 3
    context.draft, sent = drafting()
    outcome = run(send_prompt_to_dm(context, "I wait"))
    assert outcome.narrative == "A new thing happens in the hall at last." == sent[-1]
    assert "" in sent and sent.index("") > 0
