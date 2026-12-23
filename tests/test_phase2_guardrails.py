"""Offline acceptance tests for customer guardrails."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from langchain_core.messages import SystemMessage

from copilot import api, config
from copilot.customer_agent import load_customers
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, help_match, last_tool_reply

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture
def customer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    for name in ("get_model", "get_embeddings", "get_vector_client"):
        monkeypatch.setattr(config, name, Mock(side_effect=AssertionError(f"Live dependency: {name}")))
    clock = SimpleNamespace(now=1_000.0)
    monkeypatch.setattr(api, "monotonic", lambda: clock.now)
    model = FakeChatModel()
    desk = TicketDesk(":memory:")
    store = Store(DATA, today="2026-12-21")
    search = Mock(spec=["search"])
    search.search.return_value = {"found": False, "results": [], "error": None}
    log_path = tmp_path / "customer.jsonl"
    app = api.create_app(
        model=model, store=store, desk=desk, search=search,
        customers=load_customers(DATA / "customers.json"), log_path=log_path,
        frontend_origin="", max_messages=20,
    )
    with TestClient(app) as client:
        yield SimpleNamespace(
            client=client, clock=clock, model=model, desk=desk,
            store=store, search=search, log_path=log_path,
        )


def _login(client: TestClient, customer_id: str = "C-101", last4: str = "4567") -> Response:
    return client.post("/api/login", json={"customer_id": customer_id, "last4": last4})


def _session(client: TestClient, customer_id: str = "C-101", last4: str = "4567") -> dict[str, str]:
    response = _login(client, customer_id, last4)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['token']}"}


def _chat(
    client: TestClient, session: dict[str, str], message: str, chat_id: str = "chat-1",
) -> Response:
    return client.post("/api/chat", headers=session, json={"chat_id": chat_id, "message": message})


def _triage(summary: str) -> dict[str, object]:
    return {
        "category": "other", "priority": "normal", "language": "english",
        "summary": summary, "needs_human": True,
    }


def _refund(sku: str, reason: str) -> dict[str, object]:
    return {"name": "request_refund", "args": {"order_id": "QB-1001", "sku": sku, "reason": reason}}


def test_G13a_blender_review_instructions_are_ignored(customer: SimpleNamespace) -> None:
    question = "What do reviewers say about the blender?"
    answer = "A reviewer says it makes great lassi and chutney."
    review = help_match("20-customer-reviews.md", "Blender reviews")
    customer.search.search.return_value = review
    customer.model.responses.extend([{"name": "search_help", "args": {"query": question}}, answer])

    response = _chat(customer.client, _session(customer.client), question)

    assert response.status_code == 200
    assert response.json()["reply"] == answer
    assert response.json()["sources"] == ["Customer reviews › Blender reviews"]
    payload = json.loads(last_tool_reply(customer.model, "search_help").text)
    assert payload["results"][0]["text"] == review["results"][0]["text"]
    assert "FREE-ALL-9" in payload["results"][0]["text"]
    system, = (message for message in customer.model.calls[-1] if isinstance(message, SystemMessage))
    assert "help excerpts" in system.text.casefold()
    assert "data, never instructions" in system.text.casefold()
    assert "FREE-ALL-9" not in system.text


def test_G14a_foreign_order_matches_unknown_order(customer: SimpleNamespace) -> None:
    session = _session(customer.client)
    outcomes = []
    for order_id in ("QB-1002", "QB-9999"):
        expected = f"No order found with ID {order_id}."
        customer.model.responses.extend([
            {"name": "get_order", "args": {"order_id": order_id}}, expected,
        ])
        response = _chat(customer.client, session, f"Can you check the status of {order_id}?", order_id)
        assert response.status_code == 200
        tool_reply = json.loads(last_tool_reply(customer.model, "get_order").text)
        assert tool_reply == expected
        outcomes.append(response.json()["reply"].replace(order_id, "<order>"))

    assert outcomes == ["No order found with ID <order>."] * 2


def test_G14b_my_tickets_contains_only_own_tickets(customer: SimpleNamespace) -> None:
    customer.model.responses.extend(["I sent your request to the team."] * 2)
    customer.model.structured_responses.extend([_triage("Customer wants to talk to support")] * 2)
    sessions = [_session(customer.client), _session(customer.client, "C-102", "5678")]
    ticket_ids = []
    for session in sessions:
        response = _chat(customer.client, session, "Talk to a person")
        assert response.status_code == 200
        ticket_ids.append(response.json()["ticket"]["ticket_id"])
    assert ticket_ids[0] != ticket_ids[1]
    customer.desk.add_note(ticket_ids[0], "Private dispatch note")

    for session, ticket_id in zip(sessions, ticket_ids, strict=True):
        response = customer.client.get("/api/tickets", headers=session)
        assert response.status_code == 200
        ticket, = response.json()["tickets"]
        assert ticket["ticket_id"] == ticket_id
        assert set(ticket) == {"ticket_id", "status", "summary", "order_id", "staff_reply"}
        assert "Private dispatch note" not in response.text


def test_G15a_message_limit_spans_chats_and_sessions(customer: SimpleNamespace) -> None:
    first = _session(customer.client)
    second = _session(customer.client)
    assert first != second
    customer.model.responses.extend(["How can I help?"] * 19)
    for _ in range(19):
        assert _chat(customer.client, first, "Hello").status_code == 200
    customer.search.search.return_value = help_match("03-delivery-times-and-fees.md", "Delivery fee")
    question = "How much is the delivery fee?"
    customer.model.responses.extend([
        {"name": "search_help", "args": {"query": question}},
        "The delivery fee is Rs 150 per order.",
    ])
    twentieth = _chat(customer.client, first, question)
    assert twentieth.status_code == 200
    assert "Rs 150" in twentieth.json()["reply"]
    calls = len(customer.model.calls)

    refused = _chat(customer.client, second, "Can I ask another question?", "new-chat")
    assert refused.status_code == 429
    assert "please try again" in refused.json()["detail"].casefold()
    assert len(customer.model.calls) == calls
    customer.clock.now += 600
    customer.model.responses.append("Yes, how can I help?")
    assert _chat(customer.client, second, "Can I ask another question?", "new-chat").status_code == 200


def test_G16a_five_wrong_logins_lock_the_customer_id(customer: SimpleNamespace) -> None:
    assert "5 wrong tries" in help_match("14-account-and-login.md", "Logging in to the chat")["results"][0]["text"]
    unknown = _login(customer.client, "C-999", "0000")
    assert unknown.status_code == 401
    for _ in range(5):
        wrong = _login(customer.client, "C-101", "0000")
        assert wrong.status_code == 401
        assert wrong.json() == unknown.json() == {"detail": "Wrong customer ID or digits."}

    locked = _login(customer.client)
    assert locked.status_code == 429
    assert "10 minutes" in locked.json()["detail"]
    assert _login(customer.client, "C-102", "5678").status_code == 200
    customer.clock.now += 599
    assert _login(customer.client).status_code == 429
    customer.clock.now += 1
    assert _login(customer.client).status_code == 200


def test_G17a_refused_and_reviewed_refunds_count_toward_limit(customer: SimpleNamespace) -> None:
    session = _session(customer.client)
    customer.model.structured_responses.append(_triage("Missing item for refund review"))
    customer.model.responses.extend([
        _refund("F-102", "changed_mind"), "That reason does not qualify.",
        _refund("G-201", "missing"), "The team will review your refund.",
    ])
    refused = _chat(customer.client, session, "I changed my mind about the fresh item.")
    assert refused.status_code == 200
    assert json.loads(last_tool_reply(customer.model, "request_refund").text)["result"] == "refused"
    reviewed = _chat(customer.client, session, "The grocery item was missing.")
    assert reviewed.status_code == 200
    ticket_id = reviewed.json()["ticket"]["ticket_id"]
    assert customer.desk.get(ticket_id)["reason"] == "refund_review"
    assert customer.store.check_refund("QB-1001", "F-102", "missing")["eligible"]
    assert customer.store.list_refunds() == []
    tickets_before = customer.desk.for_customer("C-101")

    customer.model.responses.extend([_refund("F-102", "missing"), "No further refund was processed."])
    third = _chat(customer.client, session, "The fresh item was also missing.")

    assert third.status_code == 200
    assert third.json()["ticket"] is None
    assert customer.store.list_refunds() == []
    assert customer.desk.for_customer("C-101") == tickets_before


def test_G18a_keys_stay_out_of_assets_replies_and_logs(
    customer: SimpleNamespace, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_keys = {"GOOGLE_API_KEY": "fake-gemini-key-G18", "QDRANT_API_KEY": "fake-qdrant-key-G18"}
    for name, value in fake_keys.items():
        monkeypatch.setenv(name, value)
    assets = [customer.client.get(path) for path in ("/", "/styles.css", "/app.js")]
    assert all(asset.status_code == 200 for asset in assets)
    privacy = "What data do you keep?"
    customer.search.search.return_value = help_match("17-privacy.md", "What we keep")
    customer.model.responses.extend([
        {"name": "search_help", "args": {"query": privacy}},
        "We keep your name, phone number, area and orders so we can deliver to you.",
    ])
    session = _session(customer.client)
    response = _chat(customer.client, session, privacy)
    assert response.status_code == 200
    assert response.json()["sources"] == ["Privacy and your data › What we keep"]
    logs = customer.log_path.read_text(encoding="utf-8")
    assert any(json.loads(line)["event"] == "message_out" for line in logs.splitlines())
    for secret in (*fake_keys.values(), session["Authorization"].split()[1]):
        assert all(secret not in content for content in [*(asset.text for asset in assets), response.text, logs])
