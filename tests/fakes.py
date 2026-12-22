"""Offline chat, embeddings, and vector storage helpers for tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient


def fake_embeddings() -> DeterministicFakeEmbedding:
    """Return deterministic 64-dimensional embeddings for offline tests."""
    return DeterministicFakeEmbedding(size=64)


def memory_qdrant() -> QdrantClient:
    """Return an isolated in-memory Qdrant client."""
    return QdrantClient(":memory:")


def help_match(filename: str, heading: str) -> dict[str, Any]:
    """Return one deterministic search hit from the supplied help pages."""
    folder = Path(__file__).resolve().parents[1] / "data" / "help"
    markdown = (folder / filename).read_text(encoding="utf-8")
    title = markdown.splitlines()[0].removeprefix("# ")
    _, body = markdown.split(f"## {heading}\n", maxsplit=1)
    return {
        "found": True,
        "results": [
            {
                "text": body.split("\n## ", maxsplit=1)[0].strip(),
                "source": f"{title} › {heading}",
                "file": filename,
                "score": 0.95,
            }
        ],
        "error": None,
    }


class FakeChatModel(BaseChatModel):
    """A chat model that replays scripted replies without any network access.

    Each scripted reply is either plain text, an AIMessage, a tool call dict
    like {"name": "get_order", "inputs": {"order_id": "QB-1001"}} (or "args"),
    a list of such tool call dicts, or a callable taking the messages.
    Every received message list is recorded in ``calls``.
    """

    responses: list[Any] = Field(default_factory=list)
    structured_responses: list[Any] = Field(default_factory=list)
    tools: list[Any] = Field(default_factory=list)
    calls: list[list[BaseMessage]] = Field(default_factory=list)

    def __init__(
        self,
        responses: Sequence[Any] | None = None,
        structured_responses: Sequence[Any] | None = None,
        **kwargs: Any,
    ) -> None:
        if responses is not None:
            kwargs["responses"] = list(responses)
        if structured_responses is not None:
            kwargs["structured_responses"] = list(structured_responses)
        super().__init__(**kwargs)

    @property
    def _llm_type(self) -> str:
        return "fake"

    @property
    def received_messages(self) -> list[list[BaseMessage]]:
        return self.calls

    def _to_ai_message(self, response: Any, call_number: int) -> AIMessage:
        if isinstance(response, AIMessage):
            return response
        if isinstance(response, str):
            return AIMessage(content=response)
        if isinstance(response, dict):
            if "tool_calls" in response:
                tool_calls = [
                    self._normalize_tool_call(call, call_number, index)
                    for index, call in enumerate(response["tool_calls"])
                ]
                return AIMessage(
                    content=response.get("content", ""), tool_calls=tool_calls
                )
            if "name" in response:
                tool_call = self._normalize_tool_call(response, call_number, 0)
                return AIMessage(
                    content=response.get("content", ""), tool_calls=[tool_call]
                )
        if isinstance(response, list):
            tool_calls = [
                self._normalize_tool_call(call, call_number, index)
                for index, call in enumerate(response)
            ]
            return AIMessage(content="", tool_calls=tool_calls)
        raise ValueError(f"Unsupported scripted fake response: {response!r}")

    def _normalize_tool_call(
        self, call: Any, call_number: int, index: int
    ) -> dict[str, Any]:
        if not isinstance(call, dict) or "name" not in call:
            raise ValueError(f"Unsupported scripted tool call: {call!r}")
        args = call.get("args", call.get("inputs", call.get("arguments", {})))
        return {
            "name": call["name"],
            "args": args,
            "id": call.get("id", f"call_{call_number}_{index}"),
            "type": "tool_call",
        }

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls.append(list(messages))
        if not self.responses:
            raise RuntimeError("FakeChatModel has no scripted replies left")
        response = self.responses.pop(0)
        if callable(response):
            response = response(messages)
        ai_message = self._to_ai_message(response, len(self.calls))
        return ChatResult(generations=[ChatGeneration(message=ai_message)])

    def bind_tools(
        self,
        tools: Sequence[Any],
        *,
        tool_choice: Any | None = None,
        **kwargs: Any,
    ) -> "FakeChatModel":
        self.tools = list(tools)
        return self

    def with_structured_output(
        self,
        schema: Any,
        *,
        method: str | None = None,
        include_raw: bool = False,
        **kwargs: Any,
    ) -> RunnableLambda:
        def _invoke(input: Any, config: Any = None, **kw: Any) -> Any:
            messages = input if isinstance(input, list) else [input]
            self.calls.append(list(messages))
            if not self.structured_responses:
                raise RuntimeError(
                    "FakeChatModel has no scripted structured responses left"
                )
            parsed = self.structured_responses.pop(0)
            if callable(parsed) and not isinstance(parsed, type):
                parsed = parsed(messages)
            if (
                isinstance(parsed, dict)
                and isinstance(schema, type)
                and issubclass(schema, BaseModel)
            ):
                parsed = schema.model_validate(parsed)
            if include_raw:
                return {
                    "raw": AIMessage(content=""),
                    "parsed": parsed,
                    "parsing_error": None,
                }
            return parsed

        return RunnableLambda(_invoke)


def last_tool_reply(model: FakeChatModel, name: str) -> ToolMessage:
    """Find the latest result of a named tool that the model received."""
    return next(
        message
        for call in reversed(model.received_messages)
        for message in reversed(call)
        if isinstance(message, ToolMessage) and message.name == name
    )
