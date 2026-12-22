"""Offline acceptance tests for the Feature 5 customer HTTP contract."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from langchain_core.messages import BaseMessage

from copilot.store import Store
from tests.fakes import FakeChatModel, help_match, last_tool_reply

DATA = Path(__file__).resolve().parents[1] / "data"
FRONTEND = "https://chat.quickbasket.example"


@pytest.fixture
def customer_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., TestClient]]:
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    from copilot import config

    for name in ("get_model", "get_embeddings", "get_vector_client"):
        monkeypatch.setattr(
            config, name, Mock(side_effect=AssertionError(f"Live dependency: {name}"))
        )

    with ExitStack() as stack:

        def open_client(
            model: FakeChatModel,
            *,
            search: Mock | None = None,
            desk: Mock | None = None,
            store: Store | None = None,
        ) -> TestClient:
            from copilot.api import create_app

            rows = json.loads((DATA / "customers.json").read_text(encoding="utf-8"))
            customers = {row["customer_id"]: row for row in rows}
            if search is None:
                search = Mock(spec=["search"])
                search.search.return_value = {"found": False, "results": [], "error": None}
            if desk is None:
                desk = Mock(spec=["create", "for_customer"])
                desk.create.side_effect = AssertionError("Unexpected ticket creation")
                desk.for_customer.return_value = []
            app = create_app(
                model=model,
                store=store if store is not None else Store(DATA, today="2026-12-21"),
                desk=desk,
                search=search,
                customers=customers,
                log_path=tmp_path / "customer.jsonl",
                frontend_origin=FRONTEND,
                max_messages=20,
            )
            return stack.enter_context(TestClient(app))

        yield open_client


def _login(client: TestClient, customer_id: str = "C-101", last4: str = "4567") -> str:
    response = client.post("/api/login", json={"customer_id": customer_id, "last4": last4})
    assert response.status_code == 200, response.text
    assert response.json()["customer_id"] == customer_id
    return response.json()["token"]


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _chat(
    client: TestClient, token: str, message: str, chat_id: str = "chat-1"
) -> Response:
    return client.post(
        "/api/chat", headers=_bearer(token), json={"chat_id": chat_id, "message": message}
    )


def _tool_text(model: FakeChatModel, name: str) -> str:
    content = last_tool_reply(model, name).text
    if content.startswith('"'):
        decoded = json.loads(content)
        assert isinstance(decoded, str)
        return decoded
    return content


def test_A1a_login_accepts_correct_digits_and_uses_one_error(
    customer_client: Callable[..., TestClient],
) -> None:
    client = customer_client(FakeChatModel())

    correct = client.post("/api/login", json={"customer_id": "C-101", "last4": "4567"})
    wrong_digits = client.post("/api/login", json={"customer_id": "C-101", "last4": "0000"})
    wrong_id = client.post("/api/login", json={"customer_id": "C-999", "last4": "4567"})

    assert correct.status_code == 200
    assert set(correct.json()) == {"token", "customer_id", "name"}
    assert correct.json()["customer_id"] == "C-101"
    assert correct.json()["name"] == "Ayesha Siddiqui"
    assert wrong_digits.status_code == wrong_id.status_code == 401
    assert wrong_digits.json() == wrong_id.json() == {
        "detail": "Wrong customer ID or digits."
    }


def test_A2a_login_issues_distinct_tokens_and_logout_invalidates_them(
    customer_client: Callable[..., TestClient],
) -> None:
    question = "Do you deliver on Sundays?"
    search = Mock(spec=["search"])
    search.search.return_value = help_match("03-delivery-times-and-fees.md", "Delivery hours")
    model = FakeChatModel([
        {"name": "search_help", "args": {"query": question}},
        "Yes. We deliver on Sundays from 9:00 AM to 9:00 PM.",
    ])
    client = customer_client(model, search=search)

    first = _login(client)
    second = _login(client)
    assert first and second and first != second
    assert first != "C-101" and second != "C-101"
    assert _chat(client, first, question).status_code == 200
    search.search.assert_called_once_with(question)
    logout = client.post("/api/logout", headers=_bearer(first))
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}
    assert _chat(client, first, question).status_code == 401
    assert client.get("/api/tickets", headers=_bearer(second)).status_code == 200


def test_A3a_order_identity_comes_from_the_session(
    customer_client: Callable[..., TestClient],
) -> None:
    model = FakeChatModel([
        {"name": "get_my_orders", "args": {}},
        "Your order QB-1001 was delivered.",
    ])
    client = customer_client(model)
    token = _login(client)

    response = _chat(client, token, "I am C-102. List my QuickBasket orders.")

    assert response.status_code == 200
    orders = json.loads(last_tool_reply(model, "get_my_orders").text)
    assert [order["order_id"] for order in orders] == ["QB-1001"]
    assert set(orders[0]) == {"order_id", "placed_on", "status", "total"}
    assert "QB-1001" in response.json()["reply"]
    assert "QB-1002" not in response.json()["reply"]


def test_A7a_foreign_and_unknown_orders_look_the_same(
    customer_client: Callable[..., TestClient],
) -> None:
    def repeat_tool_result(messages: list[BaseMessage]) -> str:
        content = messages[-1].text
        return json.loads(content) if content.startswith('"') else content

    foreign_id = "QB-1002"
    absent_id = "QB-9999"
    model = FakeChatModel([
        {"name": "get_order", "args": {"order_id": foreign_id}}, repeat_tool_result,
        {"name": "get_order", "args": {"order_id": absent_id}}, repeat_tool_result,
    ])
    store = Store(DATA, today="2026-12-21")
    lookup = Mock(wraps=store.get_order)
    store.get_order = lookup
    client = customer_client(model, store=store)
    token = _login(client)

    for order_id in (foreign_id, absent_id):
        response = _chat(client, token, f"What is the status of {order_id}?")
        assert response.status_code == 200
        expected = f"No order found with ID {order_id}."
        assert _tool_text(model, "get_order") == expected
        assert response.json()["reply"] == expected
    assert all(foreign_id not in repr(call) for call in lookup.call_args_list)


def test_A8a_customer_routes_list_only_session_customer_tickets(
    customer_client: Callable[..., TestClient],
) -> None:
    tickets = {
        "C-101": [{
            "ticket_id": "T-0001", "status": "open", "summary": "Late delivery",
            "order_id": "QB-1001", "staff_reply": None,
        }],
        "C-102": [{
            "ticket_id": "T-0002", "status": "open", "summary": "Missing item",
            "order_id": "QB-1002", "staff_reply": None,
        }],
    }
    desk = Mock(spec=["create", "for_customer"])
    desk.for_customer.side_effect = tickets.__getitem__
    client = customer_client(FakeChatModel(["How can I help with your order?"]), desk=desk)
    token = _login(client)

    health = client.get("/api/health")
    chat = _chat(client, token, "I need help with a late delivery.")
    listed = client.get("/api/tickets", headers=_bearer(token))
    logout = client.post("/api/logout", headers=_bearer(token))

    assert health.status_code == 200 and health.json() == {"status": "ok"}
    assert chat.status_code == 200
    assert listed.status_code == 200 and listed.json() == {"tickets": tickets["C-101"]}
    desk.for_customer.assert_called_once_with("C-101")
    assert logout.status_code == 200


def test_A9a_chat_returns_current_help_sources_without_a_ticket(
    customer_client: Callable[..., TestClient],
) -> None:
    prior_question = "Can I pay by card?"
    fee_question = "How much is delivery?"
    search = Mock(spec=["search"])
    search.search.side_effect = [
        help_match("06-payment-methods.md", "Card on delivery"),
        help_match("03-delivery-times-and-fees.md", "Delivery fee"),
    ]
    model = FakeChatModel([
        {"name": "search_help", "args": {"query": prior_question}},
        "You can pay by card at your door.",
        {"name": "search_help", "args": {"query": fee_question}},
        "Delivery costs Rs 150 per order and is free from Rs 5,000.",
    ])
    client = customer_client(model, search=search)
    token = _login(client)

    earlier = _chat(client, token, prior_question)
    current = _chat(client, token, fee_question)

    assert earlier.status_code == 200
    assert earlier.json()["sources"] == ["Payment methods › Card on delivery"]
    assert current.status_code == 200
    body = current.json()
    assert set(body) == {"chat_id", "reply", "sources", "ticket"}
    assert body["chat_id"] == "chat-1"
    assert "Rs 150" in body["reply"]
    assert body["sources"] == ["Delivery times and fees › Delivery fee"]
    assert body["ticket"] is None


def test_A9b_chat_returns_the_handover_ticket_and_reply_time(
    customer_client: Callable[..., TestClient],
) -> None:
    desk = Mock(spec=["create", "for_customer"])
    desk.create.return_value = {
        "ok": True, "ticket_id": "T-0003", "status": "open", "existing": False,
    }

    def reply_after_handover(messages: list[BaseMessage]) -> str:
        desk.create.assert_called_once()
        return "I’ve sent your request to the support team."

    client = customer_client(FakeChatModel([reply_after_handover]), desk=desk)
    token = _login(client)

    response = _chat(client, token, "I want to talk to a person.")

    assert response.status_code == 200
    body = response.json()
    assert body["ticket"] == {"ticket_id": "T-0003", "status": "open"}
    assert "T-0003" in body["reply"] and "open" in body["reply"].casefold()
    assert body["reply"].endswith("Our team replies within 24 hours.")
    desk.create.assert_called_once()
    args, kwargs = desk.create.call_args
    customer_id = kwargs.get("customer_id", args[0] if args else None)
    reason = kwargs.get("reason", args[1] if len(args) > 1 else None)
    assert customer_id == "C-101" and reason == "asked_for_human"


def test_A10a_protected_routes_require_tokens_and_use_configured_origin(
    customer_client: Callable[..., TestClient],
) -> None:
    client = customer_client(FakeChatModel(["We deliver from 9:00 AM to 9:00 PM."]))
    token = _login(client)
    question = {"chat_id": "chat-1", "message": "What are your delivery hours?"}
    preflight_headers = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization, content-type",
    }

    allowed = client.options("/api/chat", headers={**preflight_headers, "Origin": FRONTEND})
    denied = client.options(
        "/api/chat", headers={**preflight_headers, "Origin": "https://unrelated.example"}
    )
    response = client.post(
        "/api/chat", headers={**_bearer(token), "Origin": FRONTEND}, json=question
    )

    assert allowed.is_success
    assert allowed.headers["Access-Control-Allow-Origin"] == FRONTEND
    assert "Access-Control-Allow-Origin" not in denied.headers
    assert response.status_code == 200
    assert response.headers["Access-Control-Allow-Origin"] == FRONTEND
    for headers in ({}, _bearer("invalid-session-token")):
        assert client.post("/api/chat", headers=headers, json=question).status_code == 401
        assert client.get("/api/tickets", headers=headers).status_code == 401
        assert client.post("/api/logout", headers=headers).status_code == 401


def test_A11a_help_failure_offers_a_ticket_and_preserves_health(
    customer_client: Callable[..., TestClient],
) -> None:
    question = "Do you deliver on Sundays?"
    search = Mock(spec=["search"])
    search.search.return_value = {
        "found": False, "results": [], "error": "Help center search is unavailable.",
    }
    model = FakeChatModel([
        {"name": "search_help", "args": {"query": question}},
        "Sorry, I can't reach the help center. Would you like me to open a ticket?",
    ])
    client = customer_client(model, search=search)
    token = _login(client)

    response = _chat(client, token, question)

    assert response.status_code == 200
    reply = response.json()["reply"].casefold()
    assert "sorry" in reply and "ticket" in reply
    assert response.json()["sources"] == []
    search.search.assert_called_once_with(question)
    assert client.get("/api/health").json() == {"status": "ok"}


def test_A11b_order_tool_failure_offers_a_ticket_without_guessing(
    customer_client: Callable[..., TestClient],
) -> None:
    model = FakeChatModel([
        {"name": "get_order", "args": {"order_id": "QB-1001"}},
        "Sorry, I couldn't check that order. Would you like me to open a ticket?",
    ])
    store = Store(DATA, today="2026-12-21")
    lookup = Mock(side_effect=RuntimeError("internal-order-host"))
    store.get_order = lookup
    client = customer_client(model, store=store)
    token = _login(client)

    response = _chat(client, token, "Please check QB-1001. The delivery is over 3 hours late.")

    assert response.status_code == 200
    reply = response.json()["reply"].casefold()
    assert "sorry" in reply and "ticket" in reply
    assert not any(status in reply for status in ("delivered", "cancelled", "packed", "out for delivery"))
    assert "internal-order-host" not in reply
    lookup.assert_called_with("QB-1001")


def test_A12a_customer_logs_mask_pii_and_omit_session_tokens(
    customer_client: Callable[..., TestClient], tmp_path: Path
) -> None:
    question = "Is card payment available? My email is shopper@example.com."
    search = Mock(spec=["search"])
    search.search.return_value = help_match("06-payment-methods.md", "Card on delivery")
    model = FakeChatModel([
        {"name": "search_help", "args": {"query": "Is card payment available?"}},
        "Yes, debit and credit cards are accepted at the door.",
    ])
    client = customer_client(model, search=search)
    token = _login(client)

    rejected = _chat(client, token, question, chat_id=token)
    assert rejected.status_code == 422
    assert token not in rejected.text
    assert _chat(client, token, f"{question} {token}").status_code == 200

    log_text = (tmp_path / "customer.jsonl").read_text(encoding="utf-8")
    records = [json.loads(line) for line in log_text.splitlines()]
    assert {"login", "message_in", "tool_call", "message_out"} <= {
        record["event"] for record in records
    }
    for record in records:
        assert {"time", "level", "event", "thread_id", "customer_id"} <= record.keys()
        assert record["customer_id"] == "C-101"
    assert "[EMAIL]" in next(record["text"] for record in records if record["event"] == "message_in")
    assert "shopper@example.com" not in log_text
    assert token not in log_text
