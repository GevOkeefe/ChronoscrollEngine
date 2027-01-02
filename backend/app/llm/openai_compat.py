"""Adapter for OpenAI-compatible servers: LM Studio, Ollama, OpenRouter, OpenAI."""

import json
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

import httpx

from app.llm.base import (
    CUT_SHORT_NOTICE, DEFAULT_REPLY_TOKENS, JsonReply, LLMError, ModelInfo, Step, ToolCall,
    ToolResult, ToolSpec,
)

MAX_TOKENS = 4096
LIST_TIMEOUT = 5.0
CHAT_TIMEOUT = 240.0  # local servers may need to load the model first
NO_TOOLS_NOTICE = (
    "This model endpoint does not support tools, so the DM could only narrate. "
    "Dice and your declared action were still resolved by the engine."
)
_THINK = re.compile(r"<think>.*?(</think>|$)", re.DOTALL | re.IGNORECASE)
# Only an explicit "no tools here" disables tools; other errors must surface.
_NO_TOOL_SUPPORT = re.compile(
    r"(tools?|function[ _]?call\w*)[^.\n]{0,40}?(not supported|unsupported|not available)"
    r"|(not support|unsupported)[^.\n]{0,40}?(tools?\b|function[ _]?call)"
)


def _clean(content: str | None) -> str:
    """Drop inline reasoning that some local models mix into their reply."""
    text = _THINK.sub("", content or "")
    return text.split("</think>")[-1].strip()


def _error_message(response: httpx.Response) -> str:
    """The server's own explanation, without the JSON envelope."""
    try:
        error = response.json()["error"]
        message = error if isinstance(error, str) else error["message"]
    except (ValueError, KeyError, TypeError):
        message = response.text
    return str(message)[:200]


def _add_calls(calls: list[dict], fragments: list[dict]) -> None:
    """Tool calls arrive in pieces: the name first, then the arguments bit by bit."""
    for piece in fragments:
        index, call_id = piece.get("index"), piece.get("id")
        # Some servers number every call 0, so a new id also means a new call.
        known = next((c for c in reversed(calls) if c["index"] == index
                      and (not call_id or not c["id"] or c["id"] == call_id)), None)
        if known is None:
            known = {"index": index, "id": call_id, "function": {"name": "", "arguments": ""}}
            calls.append(known)
        known["id"] = known["id"] or call_id
        function = piece.get("function") or {}
        known["function"]["name"] += function.get("name") or ""
        known["function"]["arguments"] += function.get("arguments") or ""


async def _gather(lines: AsyncIterator[str], on_text: Callable[[str], None]) -> dict:
    """A streamed reply, put together into the shape of an ordinary one."""
    content, calls, finish, usage, ended = "", [], None, None, False
    async for line in lines:
        if not line.startswith("data:"):
            continue  # comments, event names and the blank lines between events
        data = line.removeprefix("data:").strip()
        if data == "[DONE]":
            ended = True
            break
        chunk = json.loads(data)
        if error := chunk.get("error"):
            told = error.get("message") if isinstance(error, dict) else error
            raise LLMError(f"The model server failed while answering: {str(told)[:200]}")
        usage = chunk.get("usage") or usage
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            finish = choice.get("finish_reason") or finish
            _add_calls(calls, delta.get("tool_calls") or [])
            if delta.get("content"):
                content += delta["content"]
                on_text(_clean(content))
    if not ended and not finish:
        raise LLMError("The model server broke off in the middle of its answer")
    return {"usage": usage, "choices": [{
        "finish_reason": finish, "message": {"content": content, "tool_calls": calls},
    }]}


class _RanDry(LLMError):
    """The model reached its limit before it said or called anything."""


class OpenAICompatConversation:
    def __init__(self, provider: "OpenAICompatProvider", model: str, system: str, user: str,
                 tools: list[ToolSpec], max_tokens: int | None = None):
        self._provider = provider
        self._max_tokens = max_tokens or provider.max_reply_tokens
        self._model = model
        self._tools = [
            {"type": "function", "function": {
                "name": t.name, "description": t.description, "parameters": t.schema}}
            for t in tools
        ]
        self._token_field = "max_tokens"
        self._notice: str | None = None
        self._streams = True  # until the server says it cannot
        self.messages: list[dict] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

    async def _post(self, allow_tools: bool, on_text: Callable[[str], None] | None) -> dict:
        for _ in range(4):  # at most one retry per unsupported feature
            payload = {"model": self._model, "messages": self.messages,
                       self._token_field: self._max_tokens, "stream": False}
            if self._tools:
                payload["tools"] = self._tools
                payload["tool_choice"] = "auto" if allow_tools else "none"
            if on_text and self._streams:
                payload |= {"stream": True, "stream_options": {"include_usage": True}}
                async with self._provider.stream(
                    "POST", "/chat/completions", json=payload, timeout=CHAT_TIMEOUT
                ) as response:
                    kind = response.headers.get("content-type", "")
                    if response.status_code == 200 and "text/event-stream" in kind:
                        return await _gather(response.aiter_lines(), on_text)
                    await response.aread()  # an error, or a server that ignored the wish
            else:
                response = await self._provider.request(
                    "POST", "/chat/completions", json=payload, timeout=CHAT_TIMEOUT
                )
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError as exc:
                    raise LLMError("The model server returned invalid JSON") from exc
            body = response.text.lower()
            if response.status_code in (400, 422) and payload["stream"] and "stream" in body:
                self._streams = False
            elif response.status_code == 400 and "max_completion_tokens" in body \
                    and self._token_field == "max_tokens":
                self._token_field = "max_completion_tokens"
            elif response.status_code == 400 and self._tools and len(self.messages) == 2 \
                    and _NO_TOOL_SUPPORT.search(body):
                self._tools = []
                self._notice = NO_TOOLS_NOTICE
            else:
                raise LLMError(
                    f"{self._provider.label} error {response.status_code}: "
                    f"{_error_message(response)}",
                    retryable=response.status_code >= 500 or response.status_code == 429,
                )
        raise LLMError(f"{self._provider.label} rejected the request", retryable=False)

    async def step(
        self, allow_tools: bool = True, on_text: Callable[[str], None] | None = None
    ) -> Step:
        try:
            try:
                return self._read(await self._post(allow_tools, on_text), allow_tools)
            except _RanDry:
                # Models that think first can use up the smaller limit of a short reply.
                if self._max_tokens >= self._provider.max_reply_tokens:
                    raise
                self._max_tokens = self._provider.max_reply_tokens
                return self._read(await self._post(allow_tools, on_text), allow_tools)
        except (AttributeError, TypeError, ValueError, KeyError) as exc:
            # Servers differ; an odd shape must be a retryable model error, not a crash.
            raise LLMError("The model server returned an unexpected response") from exc

    def _read(self, data: dict, allow_tools: bool) -> Step:
        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("The model server returned an unexpected response") from exc

        text = _clean(message.get("content"))
        raw_calls = []
        calls = []
        for raw in (message.get("tool_calls") or []) if allow_tools else []:
            function = raw.get("function") or {}
            call_id = raw.get("id") or f"call_{uuid4().hex[:12]}"
            arguments_text = function.get("arguments") or "{}"
            try:
                arguments = json.loads(arguments_text)
            except (ValueError, TypeError):
                arguments = None
            if not isinstance(arguments, dict):
                arguments = None
                arguments_text = "{}"
            name = str(function.get("name") or "")
            calls.append(ToolCall(call_id, name, arguments))
            raw_calls.append({"id": call_id, "type": "function",
                              "function": {"name": name, "arguments": arguments_text}})

        if not text and not calls and choice.get("finish_reason") == "length":
            raise _RanDry("The model used all its tokens before answering. Try another model.")
        assistant = {"role": "assistant", "content": text}
        if raw_calls:
            assistant["tool_calls"] = raw_calls
        self.messages = [*self.messages, assistant]
        cut_short = choice.get("finish_reason") == "length"
        notice = self._notice or (CUT_SHORT_NOTICE if cut_short else None)
        usage = data.get("usage") or {}
        details = usage.get("prompt_tokens_details") or {}
        cached = int(details.get("cached_tokens") or 0) if isinstance(details, dict) else 0
        return Step(text, calls, notice, int(usage.get("prompt_tokens") or 0),
                    int(usage.get("completion_tokens") or 0), cached)

    def add_tool_results(self, results: list[ToolResult]) -> None:
        self.messages = [*self.messages, *(
            {"role": "tool", "tool_call_id": r.call_id,
             "content": f"ERROR: {r.content}" if r.is_error else r.content}
            for r in results
        )]


class OpenAICompatProvider:
    def __init__(self, provider_id: str, label: str, base_url: str, api_key: str = "",
                 client: httpx.AsyncClient | None = None,
                 max_reply_tokens: int = DEFAULT_REPLY_TOKENS):
        self.max_reply_tokens = max_reply_tokens
        self.id = provider_id
        self.label = label
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = client or httpx.AsyncClient()

    async def request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            return await self._client.request(
                method, self._base_url + path, headers=self._headers, **kwargs
            )
        except httpx.TimeoutException as exc:
            raise LLMError(f"{self.label} timed out") from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise LLMError(f"Cannot reach {self.label}. Is the server running?") from exc

    @asynccontextmanager
    async def stream(self, method: str, path: str, **kwargs) -> AsyncIterator[httpx.Response]:
        """Like request, but the reply can be read as it arrives."""
        try:
            async with self._client.stream(
                method, self._base_url + path, headers=self._headers, **kwargs
            ) as response:
                yield response
        except httpx.TimeoutException as exc:
            raise LLMError(f"{self.label} timed out") from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise LLMError(f"Lost the connection to {self.label}. Is the server running?") from exc

    async def list_models(self) -> list[ModelInfo]:
        response = await self.request("GET", "/models", timeout=LIST_TIMEOUT)
        if response.status_code != 200:
            raise LLMError(f"{self.label} error {response.status_code} while listing models")
        try:
            ids = [str(m["id"]) for m in response.json()["data"]]
        except (ValueError, KeyError, TypeError) as exc:
            raise LLMError(f"{self.label} returned an unexpected model list") from exc
        return [ModelInfo(i, i) for i in ids if "embed" not in i.lower()]

    def start(self, model: str, system: str, user: str, tools: list[ToolSpec],
              *, max_tokens: int | None = None):
        return OpenAICompatConversation(self, model, system, user, tools, max_tokens)

    async def read_json(
        self, model: str, system: str, turns: list[tuple[str, str]], schema: dict
    ) -> JsonReply:
        payload = {
            "model": model, "temperature": 0, "stream": False,
            "messages": [
                {"role": "system", "content": system},
                *({"role": role, "content": text} for role, text in turns),
            ],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "reply", "strict": True, "schema": schema}},
        }
        token_field = "max_tokens"
        for _ in range(2):  # newer servers renamed the token limit
            response = await self.request(
                "POST", "/chat/completions",
                json={**payload, token_field: MAX_TOKENS}, timeout=CHAT_TIMEOUT,
            )
            if response.status_code != 400 or "max_completion_tokens" not in response.text:
                break
            token_field = "max_completion_tokens"
        if response.status_code != 200:
            raise LLMError(
                f"{self.label} error {response.status_code}: {_error_message(response)}")
        try:
            body = response.json()
            data = json.loads(_clean(body["choices"][0]["message"]["content"]))
            usage = body.get("usage") or {}
            if not isinstance(data, dict):
                raise ValueError("not an object")
            return JsonReply(data, int(usage.get("prompt_tokens") or 0),
                             int(usage.get("completion_tokens") or 0))
        except (AttributeError, TypeError, ValueError, KeyError, IndexError) as exc:
            raise LLMError("The model server returned an unexpected response") from exc

    async def aclose(self) -> None:
        await self._client.aclose()
