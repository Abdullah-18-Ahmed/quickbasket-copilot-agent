"""Phase 1 and Phase 2 setup tests."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
from langchain.agents import create_agent
from langchain_core.tools import tool

from copilot import config
from copilot.config import get_model, store_today
from tests.fakes import FakeChatModel, fake_embeddings, memory_qdrant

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


def test_P3_embedding_factory_uses_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("EMBEDDING_MODEL", "gemini-embedding-001")
    monkeypatch.setenv("EMBEDDING_DIM", "384")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-google-key")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    provider = Mock()
    monkeypatch.setattr(config, "GoogleGenerativeAIEmbeddings", provider)

    assert config.get_embeddings() is provider.return_value
    provider.assert_called_once_with(
        model="gemini-embedding-001", output_dimensionality=384, api_key="test-google-key"
    )

    monkeypatch.setenv("GOOGLE_API_KEY", "")
    monkeypatch.delenv("EMBEDDING_DIM", raising=False)
    config.get_embeddings()
    provider.assert_called_with(
        model="gemini-embedding-001", output_dimensionality=768, api_key="test-gemini-key"
    )

    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        config.get_embeddings()

    monkeypatch.setenv("EMBEDDING_DIM", "0")
    with pytest.raises(RuntimeError, match="EMBEDDING_DIM"):
        config.get_embeddings()


def test_P3_vector_client_selects_cloud_or_local(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    factory = Mock()
    monkeypatch.setattr(config, "QdrantClient", factory)
    monkeypatch.setenv("QDRANT_URL", "https://qdrant.example.com:6333")
    monkeypatch.setenv("QDRANT_API_KEY", "test-qdrant-key")
    monkeypatch.setenv("QDRANT_PATH", str(tmp_path))

    assert config.get_vector_client() is factory.return_value
    factory.assert_called_once_with(
        url="https://qdrant.example.com:6333", api_key="test-qdrant-key"
    )

    monkeypatch.setenv("QDRANT_URL", "")
    assert config.get_vector_client() is factory.return_value
    factory.assert_called_with(path=str(tmp_path))


def test_P3_P4_rag_check_works_offline_with_fakes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    embeddings = fake_embeddings()
    assert embeddings.embed_query("sample") == fake_embeddings().embed_query("sample")
    monkeypatch.setattr(config, "get_embeddings", lambda: embeddings)
    monkeypatch.setattr(config, "get_vector_client", memory_qdrant)
    monkeypatch.setattr(sys, "argv", ["copilot.config", "rag"])

    config._main()

    assert capsys.readouterr().out.splitlines() == ["64", "Qdrant OK"]
