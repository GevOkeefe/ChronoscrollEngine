"""Provider-neutral interface to a language model, plus the runtime registry.

A Conversation lasts one turn and keeps the provider's native message history,
so switching provider or model between turns is always safe.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol


# Output cap for one model step. A reply is at most three short paragraphs (about 250
# tokens) and a tool call is smaller still, so this leaves room without letting a
# rambling model run for thousands of tokens.
DEFAULT_REPLY_TOKENS = 1200
# Shown when a model stopped at its cap; the DM loop then trims the dangling fragment.
CUT_SHORT_NOTICE = "The narration was cut short."


class LLMError(Exception):
    def __init__(self, message: str, *, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    schema: dict


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict | None  # None when the model produced unparseable arguments


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class Step:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    notice: str | None = None
    input_tokens: int = 0  # as reported by the provider; 0 if it does not say
    output_tokens: int = 0
    cached_tokens: int = 0  # of input_tokens, how many were read from the prompt cache


@dataclass(frozen=True)
class JsonReply:
    data: dict
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class ModelInfo:
    id: str
    label: str


class Conversation(Protocol):
    async def step(
        self, allow_tools: bool = True, on_text: Callable[[str], None] | None = None
    ) -> Step:
        """The model's next reply. With on_text it is streamed: on_text is called with the
        text of this reply so far, each time more has arrived."""
        ...

    def add_tool_results(self, results: list[ToolResult]) -> None: ...


class Provider(Protocol):
    id: str
    label: str

    async def list_models(self) -> list[ModelInfo]: ...

    def start(
        self, model: str, system: str, user: str, tools: list[ToolSpec],
        *, max_tokens: int | None = None,
    ) -> Conversation:
        """Begin a conversation. max_tokens overrides the provider's reply cap for it."""
        ...

    async def read_json(
        self, model: str, system: str, turns: list[tuple[str, str]], schema: dict
    ) -> JsonReply:
        """One reply constrained to a JSON schema. Turns are (role, text) pairs."""
        ...

    async def aclose(self) -> None: ...


class ProviderRegistry:
    def __init__(self, providers: list[Provider]):
        self._providers = {p.id: p for p in providers}

    def get(self, provider_id: str) -> Provider:
        provider = self._providers.get(provider_id)
        if provider is None:
            raise LLMError(f"Provider {provider_id!r} is not configured", retryable=False)
        return provider

    async def _describe(self, provider: Provider) -> dict:
        entry = {"id": provider.id, "label": provider.label, "available": False,
                 "error": None, "models": []}
        try:
            models = await provider.list_models()
        except LLMError as exc:
            entry["error"] = str(exc)
            return entry
        entry["models"] = [{"id": m.id, "label": m.label} for m in models]
        entry["available"] = bool(models)
        if not models:
            entry["error"] = "No models are available"
        return entry

    async def catalog(self) -> list[dict]:
        """Live list of providers and their models; unreachable ones are flagged."""
        return list(await asyncio.gather(*(self._describe(p) for p in self._providers.values())))

    async def validate(self, provider_id: str, model_id: str) -> None:
        models = await self.get(provider_id).list_models()
        if model_id not in {m.id for m in models}:
            raise LLMError(f"Model {model_id!r} is not offered by {provider_id}", retryable=False)

    async def default_selection(self, provider_id: str = "", model_id: str = "") -> tuple[str, str]:
        """Configured default if usable, else the first provider that has a model."""
        order = list(self._providers)
        if provider_id in self._providers:
            order = [provider_id, *[p for p in order if p != provider_id]]
        for candidate in order:
            try:
                models = await self._providers[candidate].list_models()
            except LLMError:
                continue
            if models:
                ids = [m.id for m in models]
                return candidate, model_id if model_id in ids else ids[0]
        raise LLMError("No language model is available", retryable=True)

    async def aclose(self) -> None:
        for provider in self._providers.values():
            await provider.aclose()
