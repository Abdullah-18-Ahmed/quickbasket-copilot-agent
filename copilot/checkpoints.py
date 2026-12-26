"""Privacy masking for durable customer agent checkpoints."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain_core.messages import BaseMessage
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer


class MaskedCheckpointSerializer(JsonPlusSerializer):
    def __init__(self, redact: Callable[[str], str]) -> None:
        super().__init__(allowed_msgpack_modules=None)
        self._redact = redact

    def _mask(self, value: Any) -> Any:
        if isinstance(value, str):
            return self._redact(value)
        if isinstance(value, BaseMessage):
            return value.model_copy(update={
                key: self._mask(item) for key, item in value.__dict__.items()
                if key not in {"id", "name", "type", "tool_call_id"}
            })
        if isinstance(value, dict):
            return {self._mask(key): self._mask(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self._mask(item) for item in value]
        if isinstance(value, tuple):
            items = tuple(self._mask(item) for item in value)
            return type(value)(*items) if hasattr(value, "_fields") else items
        return value

    def dumps_typed(self, obj: Any) -> tuple[str, bytes]:
        return super().dumps_typed(self._mask(obj))
