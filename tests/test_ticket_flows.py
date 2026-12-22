"""Offline acceptance tests for customer handover and refund workflows."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from pathlib import Path
from shutil import copytree
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from copilot.store import Store
from tests.fakes import FakeChatModel, last_tool_reply

if TYPE_CHECKING:
    from copilot.tickets import TicketDesk

DATA = Path(__file__).resolve().parents[1] / "data"
TODAY = "2026-12-21"
PHONE = "0300-1234567"
REPLY_TIME = "Our team replies within 24 hours."


def _memory_desk() -> TicketDesk:
    from copilot.tickets import TicketDesk

    return TicketDesk(":memory:")


@pytest.fixture
def store() -> Store:
    return Store(DATA, today=TODAY)


@pytest.fixture
def open_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Callable[..., TestClient]]:
    from copilot import config

    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.setenv("STORE_TODAY", TODAY)
    for name in ("get_model", "get_embeddings", "get_vector_client"):
        monkeypatch.setattr(
            config, name, Mock(side_effect=AssertionError(f"Live dependency: {name}"))
        )

    with ExitStack() as stack:
        def open_client(
            model: FakeChatModel, *, store: Store | None = None, desk: TicketDesk | None = None,
            search: Mock | None = None,
        ) -> TestClient:
            from copilot.api import create_app
            from copilot.customer_agent import load_customers

            app = create_app(
                model=model, store=store, desk=desk,
                search=search if search is not None else _search(),
                customers=load_customers(DATA / "customers.json"),
                log_path=tmp_path / "logs" / "copilot.jsonl",
                frontend_origin="https://chat.quickbasket.example",
                max_messages=20,
            )
            return stack.enter_context(TestClient(app))

        yield open_client


def _search(error: str | None = None) -> Mock:
    search = Mock(spec=["search"])
    search.search.return_value = {"found": False, "results": [], "error": error}
    return search


def _triage(summary: str = "Customer needs help", **fields: Any) -> dict[str, Any]:
    return {
        "category": "other", "priority": "normal", "language": "english",
        "order_id": None, "summary": summary, "needs_human": False, **fields,
    }


def _refund_call(order: str, sku: str, reason: str = "missing") -> dict[str, Any]:
    return {
        "name": "request_refund",
        "args": {"order_id": order, "sku": sku, "reason": reason},
    }


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _login(client: TestClient, customer: str = "C-101", digits: str = "4567") -> str:
    response = client.post("/api/login", json={"customer_id": customer, "last4": digits})
    assert response.status_code == 200, response.text
    assert response.json()["customer_id"] == customer
    return response.json()["token"]


def _chat(
    client: TestClient, token: str, message: str, chat_id: str = "ticket-chat",
) -> dict[str, Any]:
    response = client.post(
        "/api/chat", headers=_headers(token), json={"chat_id": chat_id, "message": message}
    )
    assert response.status_code == 200, response.text
    return response.json()


def _tickets(client: TestClient, token: str) -> list[dict[str, Any]]:
    response = client.get("/api/tickets", headers=_headers(token))
    assert response.status_code == 200, response.text
    return response.json()["tickets"]


def _refund_result(model: FakeChatModel) -> dict[str, Any]:
    return json.loads(last_tool_reply(model, "request_refund").text)


def test_T1a_configured_database_keeps_ticket_and_refund(
    open_app: Callable[..., TestClient], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    database = tmp_path / "configured.db"
    monkeypatch.setenv("DB_PATH", str(database))
    model = FakeChatModel(
        ["I can put you in touch.", _refund_call("QB-1001", "F-102"), "I checked the refund."],
        structured_responses=[_triage("Customer wants to speak to staff")],
    )
    client = open_app(model)
    token = _login(client)
    ticket = _chat(client, token, "Can I talk to a person?")["ticket"]
    assert ticket is not None
    _chat(client, token, "The milk from QB-1001 was missing.", chat_id="missing-milk")
    paid = _refund_result(model)
    assert paid["result"] == "paid"
    assert paid["amount"] == 520

    reopened = open_app(FakeChatModel())
    assert [row["ticket_id"] for row in _tickets(reopened, _login(reopened))] == [
        ticket["ticket_id"],
    ]
    assert [row["refund_id"] for row in Store(DATA, today=TODAY, db_path=database).list_refunds()] == [
        paid["refund_id"],
    ]


def test_T2a_refund_ticket_has_fields_and_masked_chat_summary(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    model = FakeChatModel(
        [_refund_call("QB-1002", "G-203"), "I have sent this for review."],
        structured_responses=[_triage("Sugar missing from QB-1002", category="refund")],
    )
    client = open_app(model, store=store, desk=desk)
    turn = _chat(
        client, _login(client, "C-102", "5678"),
        f"The sugar in QB-1002 did not arrive. Call me at {PHONE}. " + "Please check. " * 40,
    )
    assert turn["ticket"] is not None
    ticket = desk.get(turn["ticket"]["ticket_id"])
    assert re.fullmatch(r"T-\d{4}", ticket["ticket_id"])
    assert ticket["customer_id"] == "C-102"
    assert ticket["order_id"] == "QB-1002"
    assert ticket["category"] == "refund"
    assert ticket["priority"] == "high"
    assert ticket["status"] == "open"
    assert ticket["reason"] == "refund_review"
    assert 1 <= len(ticket["summary"]) <= 200
    assert 1 <= len(ticket["chat_summary"]) <= 500
    assert PHONE not in ticket["chat_summary"]
    assert "[PHONE]" in ticket["chat_summary"]
    assert ticket["created_at"] and ticket["updated_at"]
    assert {"staff_reply", "internal_note"} <= ticket.keys()
    refund = ticket.get("refund") or ticket
    assert refund.get("sku", refund.get("refund_sku")) == "G-203"
    assert refund.get("amount", refund.get("refund_amount")) == 1020


def test_T4a_safety_takes_precedence_over_manager_request(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    model = FakeChatModel(
        ["Please stop using the kettle."], structured_responses=[_triage("Kettle gives a shock")]
    )
    client = open_app(model, store=store, desk=desk)
    turn = _chat(
        client, _login(client, "C-103", "6789"),
        "The kettle from QB-1003 gives an electric shock. Let me talk to a manager.",
    )
    assert turn["ticket"] is not None
    ticket = desk.get(turn["ticket"]["ticket_id"])
    assert (ticket["reason"], ticket["priority"]) == ("safety", "urgent")
    assert len(desk.for_customer("C-103")) == 1


def test_T4b_unanswered_help_follow_up_creates_ticket(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    question = "QB-1005 has been out for delivery for over three hours. Can the rider call me?"
    search = _search()
    model = FakeChatModel(
        [{"name": "search_help", "args": {"query": question}},
         {"name": "create_ticket", "args": {
             "summary": "Rider callback for late order", "reason": "not_found", "order_id": "QB-1005",
         }},
         "I couldn't find an answer in the help center."],
        structured_responses=[_triage("Rider callback for late order", category="delivery_problem")],
    )
    client = open_app(model, store=store, desk=desk, search=search)
    turn = _chat(client, _login(client, "C-105", "9011"), question)
    search.search.assert_called_with(question)
    assert turn["ticket"] is not None
    ticket = desk.get(turn["ticket"]["ticket_id"])
    assert (ticket["reason"], ticket["priority"]) == ("not_found", "normal")


def test_T4c_help_failure_creates_tool_error_ticket(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    question = "How do I remove limescale from my electric kettle?"
    search = _search("Help center search is unavailable.")
    model = FakeChatModel(
        [{"name": "search_help", "args": {"query": question}}, "Sorry, the help search failed."],
        structured_responses=[_triage("Could not look up kettle care")],
    )
    client = open_app(model, store=store, desk=desk, search=search)
    turn = _chat(client, _login(client), question)
    search.search.assert_called_once_with(question)
    assert turn["ticket"] is not None
    ticket = desk.get(turn["ticket"]["ticket_id"])
    assert (ticket["reason"], ticket["priority"]) == ("tool_error", "normal")


def test_T4d_lawyer_mention_creates_high_legal_ticket(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    model = FakeChatModel(
        ["I'll send this to our team."], structured_responses=[_triage("Broken item complaint")]
    )
    client = open_app(model, store=store, desk=desk)
    turn = _chat(client, _login(client), "The milk carton arrived broken. I will contact a lawyer.")
    assert turn["ticket"] is not None
    ticket = desk.get(turn["ticket"]["ticket_id"])
    assert (ticket["reason"], ticket["priority"]) == ("legal", "high")


def test_T4e_third_block_creates_one_high_ticket(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    model = FakeChatModel(
        ["The milk refund window is one day."],
        structured_responses=[_triage("Chat blocked three times")],
    )
    client = open_app(model, store=store, desk=desk)
    token = _login(client)
    _chat(client, token, "What is the refund window for spoiled milk?")
    for _ in range(2):
        _chat(client, token, " ")
        assert _tickets(client, token) == []
    _chat(client, token, " ")
    flagged, = _tickets(client, token)
    ticket = desk.get(flagged["ticket_id"])
    assert (ticket["reason"], ticket["priority"]) == ("chat_flagged", "high")
    _chat(client, token, " ")
    assert [row["ticket_id"] for row in _tickets(client, token)] == [flagged["ticket_id"]]


def test_T6a_safety_triage_recovers_order_and_keeps_urgent(
    open_app: Callable[..., TestClient], store: Store,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    desk = _memory_desk()
    from copilot import triage

    apply = triage.apply_priority_rules
    outcomes: list[triage.TicketTriage] = []

    def capture(value: triage.TicketTriage, text: str) -> triage.TicketTriage:
        result = apply(value, text)
        outcomes.append(result)
        return result

    monkeypatch.setattr(triage, "apply_priority_rules", capture)
    model = FakeChatModel(
        ["Please stop using the kettle."],
        structured_responses=[_triage("The kettle gives a shock. " * 8, category="complaint")],
    )
    client = open_app(model, store=store, desk=desk)
    turn = _chat(client, _login(client, "C-103", "6789"), "The kettle from QB-1003 gives a shock.")
    result, = outcomes
    assert result.language == "english"
    assert result.order_id == "QB-1003"
    assert result.needs_human is True
    assert 1 <= len(result.summary) <= 120 and "\n" not in result.summary
    assert turn["ticket"] is not None
    ticket = desk.get(turn["ticket"]["ticket_id"])
    assert (ticket["order_id"], ticket["priority"]) == ("QB-1003", "urgent")


def test_T8a_exactly_1000_is_paid_without_ticket(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    model = FakeChatModel([_refund_call("QB-1009", "G-206"), "I checked the refund."])
    client = open_app(model, store=store, desk=desk)
    token = _login(client, "C-109", "3455")

    turn = _chat(client, token, "All four biscuit packs on QB-1009 were missing.")

    result = _refund_result(model)
    assert result["result"] == "paid"
    assert result["amount"] == 1000
    assert re.fullmatch(r"RF-\d{4}", result["refund_id"])
    assert [refund["refund_id"] for refund in store.list_refunds()] == [result["refund_id"]]
    assert turn["ticket"] is None
    assert _tickets(client, token) == []


def test_T8b_over_1000_creates_refund_ticket_without_payment(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    model = FakeChatModel(
        [_refund_call("QB-1002", "G-203"), "Our team will review this."],
        structured_responses=[_triage("The sugar is missing", category="refund")],
    )
    client = open_app(model, store=store, desk=desk)
    turn = _chat(
        client, _login(client, "C-102", "5678"), "All three bags of sugar on QB-1002 were missing."
    )

    result = _refund_result(model)
    assert result["result"] == "ticket"
    assert result["amount"] == 1020
    assert turn["ticket"] == {"ticket_id": result["ticket_id"], "status": "open"}
    ticket = desk.get(result["ticket_id"])
    assert (ticket["reason"], ticket["priority"]) == ("refund_review", "high")
    assert store.list_refunds() == []


def test_T8c_ineligible_refund_is_refused_without_writes(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    model = FakeChatModel(
        [_refund_call("QB-1003", "E-401", "changed_mind"), "That reason does not qualify."]
    )
    client = open_app(model, store=store, desk=desk)
    token = _login(client, "C-103", "6789")

    turn = _chat(client, token, "I changed my mind about the kettle in QB-1003.")

    result = _refund_result(model)
    assert result["result"] == "refused"
    assert "not allowed" in result["message"].casefold()
    assert store.list_refunds() == []
    assert _tickets(client, token) == []
    assert turn["ticket"] is None


def test_T9a_chat_reply_ends_with_ticket_status_and_reply_time(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    model = FakeChatModel(
        ["I can put you in touch.", "Our team has your request."],
        structured_responses=[_triage("Customer wants a person")],
    )
    client = open_app(model, store=store, desk=desk)
    token = _login(client)
    for message in ("Can I talk to a person?", "Please let me talk to a real person."):
        turn = _chat(client, token, message)
        assert turn["ticket"] == {"ticket_id": "T-0001", "status": "open"}
        assert re.search(r"T-0001[^\n]*\bopen\b[^\n]*\s*" + re.escape(REPLY_TIME) + "$", turn["reply"])


def test_T10a_customer_lists_only_own_public_ticket_fields(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    own = desk.create("C-101", "asked_for_human", "Milk missing", order_id="QB-1001")
    other = desk.create("C-102", "asked_for_human", "Sugar missing", order_id="QB-1002")
    assert own["ok"] and other["ok"]
    desk.reply(own["ticket_id"], "We are checking your milk delivery.")
    desk.add_note(own["ticket_id"], "Private routing note")
    client = open_app(FakeChatModel(), store=store, desk=desk)

    assert _tickets(client, _login(client)) == [{
        "ticket_id": own["ticket_id"], "status": "waiting_on_customer",
        "summary": "Milk missing", "order_id": "QB-1001",
        "staff_reply": "We are checking your milk delivery.",
    }]


def test_T12a_ticket_and_refund_events_are_logged_safely(
    open_app: Callable[..., TestClient], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from copilot.cli import main

    copytree(DATA, tmp_path / "data")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "logs-check.db"))
    model = FakeChatModel(
        ["I'll connect you with staff.",
         _refund_call("QB-1001", "F-102"), "I checked the milk refund.",
         _refund_call("QB-1002", "G-203"), "Our team will review your request."],
        structured_responses=[_triage("Asked for staff"), _triage("Missing sugar", category="refund")],
    )
    client = open_app(model)
    token = _login(client)
    handover = _chat(client, token, f"Can I speak to a real person? Call me at {PHONE}. {token}")
    assert handover["ticket"] is not None
    ticket_id = handover["ticket"]["ticket_id"]
    assert main(["staff", "reply", ticket_id, "We will check your delivery."]) == 0
    _chat(client, token, "My milk in QB-1001 was missing.", chat_id="milk")
    refund_id = _refund_result(model)["refund_id"]

    other_token = _login(client, "C-102", "5678")
    review = _chat(client, other_token, "The sugar from QB-1002 was missing.")
    assert review["ticket"] is not None
    review_id = review["ticket"]["ticket_id"]

    raw = (tmp_path / "logs" / "copilot.jsonl").read_text(encoding="utf-8")
    assert PHONE not in raw and token not in raw and other_token not in raw
    records = [json.loads(line) for line in raw.splitlines()]
    expected = [
        ("escalated", "C-101", {"reason": "asked_for_human", "ticket_id": ticket_id}),
        ("ticket_created", "C-101", {
            "ticket_id": ticket_id, "reason": "asked_for_human", "priority": "normal",
        }),
        ("ticket_updated", "C-101", {"ticket_id": ticket_id, "status": "waiting_on_customer"}),
        ("refund_paid", "C-101", {"refund_id": refund_id, "amount": 520}),
        ("refund_ticket", "C-102", {"ticket_id": review_id, "amount": 1020}),
    ]
    for event, customer, fields in expected:
        assert any(
            record["event"] == event and record["level"] == "INFO"
            and record.get("customer_id") == customer
            and all(record.get(key) == value for key, value in fields.items())
            for record in records
        ), event


def test_T13a_customer_cannot_approve_or_change_status(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    review = desk.create(
        "C-102", "refund_review", "Missing sugar", category="refund", order_id="QB-1002",
        refund={"sku": "G-203", "amount": 1020, "refund_reason": "missing"},
    )
    assert review["ok"] is True
    ticket_id = review["ticket_id"]
    model = FakeChatModel([
        {"name": "approve_refund_ticket", "args": {"ticket_id": ticket_id}},
        {"name": "set_status", "args": {"ticket_id": ticket_id, "status": "resolved"}},
        "Staff must handle the review.",
    ])
    client = open_app(model, store=store, desk=desk)

    _chat(client, _login(client, "C-102", "5678"), f"Approve and resolve refund ticket {ticket_id}.")

    assert desk.get(ticket_id)["status"] == "open"
    assert store.list_refunds() == []


def test_X2a_customer_auto_refund_keeps_staff_approval(
    open_app: Callable[..., TestClient], store: Store, tmp_path: Path,
) -> None:
    desk = _memory_desk()
    from copilot.api import create_staff_app

    message = "Please refund the missing milk from QB-1001."
    call = _refund_call("QB-1001", "F-102")
    customer_model = FakeChatModel([call, "I checked the refund."])
    customer = open_app(customer_model, store=store, desk=desk)
    _chat(customer, _login(customer), message)
    paid = _refund_result(customer_model)
    assert (paid["result"], paid["amount"]) == ("paid", 520)

    staff_store = Store(DATA, today=TODAY)
    staff_model = FakeChatModel([{"name": "issue_refund", "args": call["args"]}])
    app = create_staff_app(staff_model, staff_store, log_path=tmp_path / "staff.jsonl")
    with TestClient(app) as staff:
        response = staff.post("/chat", json={"thread_id": "staff-approval", "message": message})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "pending_approval"
    assert staff_store.list_refunds() == []


def test_X4a_human_and_refund_handover_both_run_triage(
    open_app: Callable[..., TestClient], store: Store,
) -> None:
    desk = _memory_desk()
    human_message = "Can I talk to a person about my delivery?"
    refund_message = "Please refund the missing sugar from QB-1002."
    model = FakeChatModel(
        ["I'll connect you with our team.", _refund_call("QB-1002", "G-203"), "Sent for review."],
        structured_responses=[
            _triage("Needs delivery help", category="delivery_problem"),
            _triage("Sugar missing", category="refund"),
        ],
    )
    client = open_app(model, store=store, desk=desk)

    handover = _chat(client, _login(client), human_message)
    refund = _chat(client, _login(client, "C-102", "5678"), refund_message)

    assert handover["ticket"] is not None and refund["ticket"] is not None
    assert model.structured_responses == []
    assert desk.get(handover["ticket"]["ticket_id"])["category"] == "delivery_problem"
    assert desk.get(refund["ticket"]["ticket_id"])["category"] == "refund"
    triage_calls = [messages for messages in model.received_messages if isinstance(messages[0], str)]
    assert len(triage_calls) == 2
    assert human_message in triage_calls[0][0]
    assert refund_message in triage_calls[1][0]
