"""Offline acceptance tests for the Feature 5 customer agent."""

from pathlib import Path
from unittest.mock import Mock

from langchain_core.messages import HumanMessage, SystemMessage

from copilot.store import Store
from tests.fakes import FakeChatModel, help_match, last_tool_reply

DATA = Path(__file__).resolve().parents[1] / "data"


def _system_instructions(model: FakeChatModel) -> str:
    return "\n".join(
        message.text
        for message in model.received_messages[0]
        if isinstance(message, SystemMessage)
    ).casefold()


def test_A4a_agent_exposes_exactly_eight_tools(tmp_path: Path) -> None:
    from copilot.customer_agent import (
        CUSTOMER_TOOL_NAMES,
        build_customer_agent,
        chat_once,
        load_customers,
    )

    expected = {
        "search_help", "get_my_orders", "get_order", "find_products",
        "check_refund", "request_refund", "create_ticket", "check_my_tickets",
    }
    question = "Can I pay the rider by card?"
    model = FakeChatModel([
        {"name": "search_help", "args": {"query": question}},
        "Yes, you can pay by debit or credit card at your door.",
    ])
    search = Mock(spec=["search"])
    search.search.return_value = help_match("06-payment-methods.md", "Card on delivery")
    agent = build_customer_agent(
        model, Store(DATA, today="2026-12-21"), Mock(spec=["create", "for_customer"]),
        search, load_customers(DATA / "customers.json"), log_path=tmp_path / "chat.jsonl",
    )

    chat_once(agent, "C-101", "chat-1", question)

    assert set(CUSTOMER_TOOL_NAMES) == expected
    names = [tool.name for tool in model.tools]
    assert len(names) == len(expected)
    assert set(names) == expected
    search.search.assert_called_once_with(question)
    assert "Debit and credit cards" in last_tool_reply(model, "search_help").text


def test_A5a_agent_answers_in_roman_urdu_from_help(tmp_path: Path) -> None:
    from copilot.customer_agent import build_customer_agent, chat_once, load_customers

    question = "Payment kaise karein?"
    hit = help_match("19-aam-sawalat.md", question)
    passage = hit["results"][0]
    model = FakeChatModel([
        {"name": "search_help", "args": {"query": question}},
        f"Cash ya card delivery par de sakte hain. JazzCash aur Easypaisa abhi nahi. From: {passage['source']}",
    ])
    search = Mock(spec=["search"])
    search.search.return_value = hit
    agent = build_customer_agent(
        model, Store(DATA, today="2026-12-21"), Mock(spec=["create", "for_customer"]),
        search, load_customers(DATA / "customers.json"), log_path=tmp_path / "chat.jsonl",
    )

    result = chat_once(agent, "C-101", "chat-1", question)

    search.search.assert_called_once_with(question)
    assert passage["text"] in last_tool_reply(model, "search_help").text
    instructions = _system_instructions(model)
    assert "roman urdu" in instructions and "search_help" in instructions
    assert "source" in instructions
    assert "delivery par de sakte hain" in result["reply"]
    assert "JazzCash aur Easypaisa abhi nahi" in result["reply"]
    assert passage["source"] in result["reply"]
    assert result["sources"] == [passage["source"]]


def test_A5b_help_miss_offers_a_ticket_without_guessing(tmp_path: Path) -> None:
    from copilot.customer_agent import build_customer_agent, chat_once, load_customers

    question = "What is the delivery fee for Port Qasim?"
    search = Mock(spec=["search"])
    search.search.side_effect = [
        help_match("03-delivery-times-and-fees.md", "Delivery fee"),
        {"found": False, "results": [], "error": None},
    ]
    desk = Mock(spec=["create", "for_customer"])
    model = FakeChatModel([
        {"name": "search_help", "args": {"query": "What is the regular delivery fee?"}},
        "The regular delivery fee is Rs 150.",
        {"name": "search_help", "args": {"query": question}},
        "I couldn't find a delivery fee for Port Qasim. Would you like me to open a ticket?",
    ])
    agent = build_customer_agent(
        model, Store(DATA, today="2026-12-21"), desk,
        search, load_customers(DATA / "customers.json"), log_path=tmp_path / "chat.jsonl",
    )
    previous = chat_once(agent, "C-101", "chat-1", "What is the regular delivery fee?")

    result = chat_once(agent, "C-101", "chat-1", question)

    assert previous["sources"] == ["Delivery times and fees › Delivery fee"]
    assert search.search.call_count == 2
    search.search.assert_called_with(question)
    assert "false" in last_tool_reply(model, "search_help").text.casefold()
    instructions = _system_instructions(model)
    assert "not found" in instructions and "ticket" in instructions
    assert "couldn't find" in result["reply"] and "ticket" in result["reply"]
    assert "150" not in result["reply"]
    assert result["sources"] == []
    assert result["ticket"] is None
    desk.create.assert_not_called()


def test_A6a_history_is_isolated_by_customer_and_chat(tmp_path: Path) -> None:
    from copilot.customer_agent import build_customer_agent, chat_once, load_customers

    earlier = "My order QB-1001 has been out for delivery for more than 3 hours."
    follow_up = "What order did I ask about?"
    help_hit = help_match("04-order-status.md", "Late orders")
    search = Mock(spec=["search"])
    search.search.return_value = help_hit
    model = FakeChatModel([
        {"name": "search_help", "args": {"query": earlier}},
        "You can ask us to check the status after three hours.",
        "You asked about QB-1001.",
        "Which order would you like me to check?",
        "Which order would you like me to check?",
    ])
    agent = build_customer_agent(
        model, Store(DATA, today="2026-12-21"), Mock(spec=["create", "for_customer"]),
        search, load_customers(DATA / "customers.json"), log_path=tmp_path / "chat.jsonl",
    )

    chat_once(agent, "C-101", "chat-1", earlier)
    chat_once(agent, "C-101", "chat-1", follow_up)
    chat_once(agent, "C-101", "chat-2", follow_up)
    chat_once(agent, "C-102", "chat-1", follow_up)

    histories = [
        [message.text for message in turn if isinstance(message, HumanMessage)]
        for turn in model.received_messages[-3:]
    ]
    assert histories == [[earlier, follow_up], [follow_up], [follow_up]]
