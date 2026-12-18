"""Setup tests for S7."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain.agents import create_agent
from langchain_core.tools import tool

from copilot.config import get_model, store_today
from tests.fakes import FakeChatModel

ROOT = Path(__file__).resolve().parent.parent


def test_S7_data_files_load() -> None:
    orders = json.loads((ROOT / "data" / "orders.json").read_text(encoding="utf-8"))
    products = json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))
    assert len(orders) == 25
    assert len(products) == 20


def test_S7_fake_model_works_in_agent_with_one_tool() -> None:
    @tool
    def add(a: int, b: int) -> int:
        """Add two numbers."""
        return a + b

    model = FakeChatModel(
        responses=[
            {"name": "add", "inputs": {"a": 2, "b": 3}},
            "The answer is 5.",
        ]
    )
    agent = create_agent(model, [add])
    result = agent.invoke(
        {"messages": [{"role": "user", "content": "What is 2 + 3?"}]}
    )
    messages = result["messages"]
    assert any(getattr(message, "tool_calls", None) for message in messages)
    assert any(
        message.content == "The answer is 5." for message in messages
    )
    assert len(model.received_messages) == 2


def test_S7_settings_are_read_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STORE_TODAY", "2026-12-21")
    monkeypatch.setenv("MODEL", "openai:gpt-5.4-nano")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "6")

    assert store_today() == "2026-12-21"
    model = get_model()
    assert getattr(model, "model_name", None) == "gpt-5.4-nano"
    assert getattr(model, "temperature", None) is None


def test_S4_missing_key_or_model_stops_with_clear_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MODEL", "openai:gpt-5.4-nano")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
        get_model()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("MODEL", raising=False)
    with pytest.raises(RuntimeError, match="MODEL"):
        get_model()
