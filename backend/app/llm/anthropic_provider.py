"""Claude adapter built on the official SDK, with a manual tool loop."""

import json
from collections.abc import Callable

import anthropic

from app.llm.base import (
    CUT_SHORT_NOTICE, DEFAULT_REPLY_TOKENS, JsonReply, LLMError, ModelInfo, Step, ToolCall,
    ToolResult, ToolSpec,
)

PREFERRED_MODEL = "claude-opus-5-5"
MAX_TOKENS = 16_000
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that accept server-side refusal fallback with the "default" routing.
FALLBACK_MODELS = frozenset({
    "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5",
    "claude-sonnet-5-5",
})


def _translate(exc: anthropic.APIError) -> LLMError:
    """Map SDK errors, most specific first, to messages a player can act on."""
    if isinstance(exc, anthropic.AuthenticationError):
        return LLMError("The Anthropic API key was rejected", retryable=False)
    if isinstance(exc, anthropic.PermissionDeniedError):
        return LLMError("This API key may not use that model", retryable=False)
    if isinstance(exc, anthropic.NotFoundError):
        return LLMError("The selected Claude model was not found", retryable=False)
    if isinstance(exc, anthropic.RateLimitError):
        return LLMError("Anthropic rate limit reached; try again shortly")
    if isinstance(exc, anthropic.APIStatusError):
        return LLMError(
            f"Anthropic API error {exc.status_code}: {exc.message}"[:300],
            retryable=exc.status_code >= 500,
        )
    if isinstance(exc, anthropic.APIConnectionError):
        return LLMError("Could not reach the Anthropic API")
    return LLMError("The Anthropic request failed")


def _around_fallback(content: list) -> tuple[list, list]:
    """A streamed reply keeps what a model wrote before it declined and another took over.

    Its text stands, but its thinking and tool calls must be neither used nor sent back.
    The marker between the two stays where it is. Without one, everything is "after".
    """
    marks = [i for i, b in enumerate(content) if b.type == "fallback"]
    if not marks:
        return [], content
    return [b for b in content[:marks[-1]] if b.type in ("text", "fallback")], content[marks[-1]:]


class AnthropicConversation:
    def __init__(self, client, model: str, system: str, user: str, tools: list[ToolSpec],
                 max_tokens: int = DEFAULT_REPLY_TOKENS):
        self._client = client
        self._model = model
        self._max_tokens = max_tokens
        self._system = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        self._tools = [
            {"name": t.name, "description": t.description, "input_schema": t.schema, "strict": True}
            for t in tools
        ]
        self.messages: list[dict] = [{"role": "user", "content": user}]

    async def _ask(self, params: dict, on_text: Callable[[str], None] | None):
        messages = self._client.messages
        if self._model in FALLBACK_MODELS:
            messages = self._client.beta.messages
            params = {**params, "betas": [FALLBACK_BETA], "fallbacks": "default"}
        if on_text is None:
            return await messages.create(**params)
        text = ""
        async with messages.stream(**params) as stream:
            async for piece in stream.text_stream:
                text += piece
                on_text(text)
            return await stream.get_final_message()

    async def step(
        self, allow_tools: bool = True, on_text: Callable[[str], None] | None = None
    ) -> Step:
        params = {
            "model": self._model,
            "max_tokens": self._max_tokens,
            "system": self._system,
            "messages": self.messages,
        }
        if self._tools:  # narration-only turns send no tool settings at all
            params["tools"] = self._tools
            params["tool_choice"] = {"type": "auto" if allow_tools else "none"}
        try:
            response = await self._ask(params, on_text)
        except anthropic.APIError as exc:
            raise _translate(exc) from exc
        except ValueError as exc:  # a tool call cut off in the middle of its arguments
            raise LLMError("Claude's answer arrived incomplete") from exc

        # Check the stop reason before trusting any content.
        if response.stop_reason == "refusal":
            raise LLMError(
                "The model declined this action. Rephrase it or switch model.", retryable=False
            )
        if response.stop_reason == "model_context_window_exceeded":
            raise LLMError("The story is too long for this model", retryable=False)

        before, after = _around_fallback(response.content)
        # The model that took over goes on in the middle of the other one's sentence.
        text = "".join(
            "\n".join(b.text for b in blocks if b.type == "text") for blocks in (before, after)
        ).strip()
        calls = [
            ToolCall(b.id, b.name, b.input if isinstance(b.input, dict) else None)
            for b in after
            if b.type == "tool_use"
        ]
        notice = None
        if response.stop_reason == "max_tokens":
            if calls:
                raise LLMError("The model ran out of output tokens mid-action")
            notice = CUT_SHORT_NOTICE
        # Content goes back unchanged so thinking blocks stay valid within the turn.
        self.messages = [*self.messages, {"role": "assistant", "content": [*before, *after]}]
        usage = getattr(response, "usage", None)
        sent = sum(getattr(usage, name, 0) or 0 for name in (
            "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
        return Step(
            text, calls, notice, sent, getattr(usage, "output_tokens", 0) or 0,
            getattr(usage, "cache_read_input_tokens", 0) or 0,
        )

    def add_tool_results(self, results: list[ToolResult]) -> None:
        blocks = [
            {"type": "tool_result", "tool_use_id": r.call_id, "content": r.content,
             "is_error": r.is_error}
            for r in results
        ]
        self.messages = [*self.messages, {"role": "user", "content": blocks}]


class AnthropicProvider:
    id = "anthropic"
    label = "Claude (Anthropic API)"
    # The tools and system prompt are cached as one prefix (tools render before system), so
    # the DM keeps the tool list identical from turn to turn instead of trimming it per actor.
    caches_prompt = True

    def __init__(self, api_key: str = "", client=None,
                 max_reply_tokens: int = DEFAULT_REPLY_TOKENS):
        if client is None and api_key:
            client = anthropic.AsyncAnthropic(api_key=api_key, timeout=180.0, max_retries=2)
        self._client = client
        self.max_reply_tokens = max_reply_tokens

    async def list_models(self) -> list[ModelInfo]:
        if self._client is None:
            raise LLMError("Set ANTHROPIC_API_KEY in .env to enable Claude", retryable=False)
        try:
            models = [
                ModelInfo(m.id, m.display_name or m.id)
                async for m in self._client.models.list()
            ]
        except anthropic.APIError as exc:
            raise _translate(exc) from exc
        return sorted(models, key=lambda m: m.id != PREFERRED_MODEL)

    def start(self, model: str, system: str, user: str, tools: list[ToolSpec],
              *, max_tokens: int | None = None):
        if self._client is None:
            raise LLMError("Claude is not configured", retryable=False)
        return AnthropicConversation(
            self._client, model, system, user, tools, max_tokens or self.max_reply_tokens
        )

    async def read_json(
        self, model: str, system: str, turns: list[tuple[str, str]], schema: dict
    ) -> JsonReply:
        if self._client is None:
            raise LLMError("Claude is not configured", retryable=False)
        try:
            response = await self._client.messages.create(
                model=model, max_tokens=MAX_TOKENS, system=system,
                messages=[{"role": role, "content": text} for role, text in turns],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            )
        except anthropic.APIError as exc:
            raise _translate(exc) from exc
        if response.stop_reason != "end_turn":
            raise LLMError(f"Claude stopped early ({response.stop_reason})")
        text = "".join(b.text for b in response.content if b.type == "text")
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise LLMError("Claude returned invalid JSON") from exc
        if not isinstance(data, dict):
            raise LLMError("Claude returned an unexpected reply")
        usage = getattr(response, "usage", None)
        return JsonReply(data, getattr(usage, "input_tokens", 0) or 0,
                         getattr(usage, "output_tokens", 0) or 0)

    async def aclose(self) -> None:
        if self._client is not None and hasattr(self._client, "close"):
            await self._client.close()
