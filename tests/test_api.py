"""Offline startup checks that do not require any chat or refund routes."""

from collections.abc import Callable
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from tests.fakes import FakeChatModel


@pytest.fixture
def make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], FastAPI]:
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    for key in ("MODEL", "GOOGLE_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)

    from copilot import config
    from copilot.store import Store

    monkeypatch.setattr(config, "get_model", Mock(side_effect=AssertionError("Real model")))

    def build(name: str) -> FastAPI:
        from copilot.api import create_staff_app

        return create_staff_app(
            model=FakeChatModel(),
            store=Store(data_dir="data", today="2026-12-21"),
            checkpointer=InMemorySaver(),
            log_path=tmp_path / name / "copilot.jsonl",
        )

    return build


def test_T1_startup_without_credentials(make_app: Callable[[str], FastAPI]) -> None:
    first = make_app("first")
    second = make_app("second")
    assert isinstance(first, FastAPI) and isinstance(second, FastAPI)
    assert first is not second
    with TestClient(first) as a, TestClient(second) as b:
        assert a.app is first
        assert b.app is second
