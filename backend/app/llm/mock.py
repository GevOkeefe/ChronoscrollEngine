"""A scripted, offline Dungeon Master for tests and for playing without a model."""

import json
import re

from app.llm.base import JsonReply, ModelInfo, Step, ToolCall, ToolResult, ToolSpec

_TRIGGERS = re.compile(r"attack|fight|goblin|ambush|explore|search|enter|forward|open", re.I)


def _section(text: str, tag: str) -> str:
    match = re.search(rf"<{tag}>\n(.*?)\n</{tag}>", text, re.DOTALL)
    return match.group(1) if match else ""


class MockConversation:
    def __init__(self, user: str):
        self._state = json.loads(_section(user, "game_state") or "{}")
        self._action = _section(user, "player_action")
        self._engine = _section(user, "engine_results")
        self._results: list[ToolResult] = []
        self._called = False

    def _pick_call(self) -> ToolCall | None:
        if any(e["hp"] > 0 for e in self._state.get("enemies", [])):
            return None  # the engine plays the monsters' turns
        if _TRIGGERS.search(self._action) and "is defeated" not in self._engine:
            return ToolCall("mock-1", "spawn_enemy", {"monster": "goblin", "name": ""})
        return None

    async def step(self, allow_tools: bool = True, on_text=None) -> Step:
        if allow_tools and not self._called:
            self._called = True
            call = self._pick_call()
            if call:
                return Step(tool_calls=[call])
        outcomes = [
            line for line in self._engine.splitlines() if line.strip("- ") not in ("", "none")
        ]
        outcomes += [r.content for r in self._results if not r.is_error]
        story = "The dungeon answers your move."
        if outcomes:
            story += " " + " ".join(o.lstrip("- ").rstrip(".") + "." for o in outcomes)
        else:
            story += " Torchlight flickers across old stone, and the passage waits."
        return Step(text=f"{story}\n\nWhat do you do?")

    def add_tool_results(self, results: list[ToolResult]) -> None:
        self._results = [*self._results, *results]


class MockProvider:
    id = "mock"
    label = "Offline scripted DM"

    async def list_models(self) -> list[ModelInfo]:
        return [ModelInfo("scripted", "Scripted DM (no AI)")]

    def start(self, model: str, system: str, user: str, tools: list[ToolSpec],
              *, max_tokens: int | None = None):
        return MockConversation(user)

    async def read_json(
        self, model: str, system: str, turns: list[tuple[str, str]], schema: dict
    ) -> JsonReply:
        return JsonReply({"entries": []})  # the script never hands anything over

    async def aclose(self) -> None:
        return None
