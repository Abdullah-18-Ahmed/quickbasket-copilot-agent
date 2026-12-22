from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from langchain_core.messages import SystemMessage, ToolMessage
from langgraph.types import Command
from pytest import MonkeyPatch

from tests.fakes import FakeChatModel

if TYPE_CHECKING:
    from copilot.agent import build_agent
    from copilot.store import Store

TODAY = "2026-12-21"
EXPECTED_TOOL_NAMES = [
    "get_order",
    "find_products",
    "check_refund",
    "issue_refund",
    "create_ticket",
]


def new_store() -> Store:
    from copilot.store import Store

    return Store(data_dir="data", today=TODAY)


def new_agent(
    model: FakeChatModel,
    store: Store,
    log_path: Path,
) -> Any:
    from copilot.agent import build_agent

    return build_agent(model, store, log_path=log_path)


def invoke_agent(agent: Any, text: str, thread_id: str = "test-thread") -> dict[str, Any]:
    result = agent.invoke(
        {"messages": [{"role": "user", "content": text}]},
        config={"configurable": {"thread_id": thread_id}},
    )
    assert isinstance(result, dict)
    return result


def first_tool_payload(result: dict[str, Any]) -> Any:
    tool_messages = [
        message
        for message in result["messages"]
        if isinstance(message, ToolMessage)
    ]
    assert len(tool_messages) == 1
    content = tool_messages[0].content
    if isinstance(content, str):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return content
    return content


def call_tool(
    tmp_path: Path,
    tool_name: str,
    inputs: dict[str, Any],
) -> tuple[Any, Store]:
    store = new_store()
    model = FakeChatModel(
        responses=[
            {"name": tool_name, "inputs": inputs},
            "Done.",
        ]
    )
    agent = new_agent(
        model,
        store,
        tmp_path / "copilot.jsonl",
    )
    result = invoke_agent(
        agent,
        f"Please use {tool_name} for order QB-1001.",
        thread_id=f"test-{tool_name}",
    )
    return first_tool_payload(result), store


def test_R24a_tool_names_are_exactly_the_five_contract_tools(
    tmp_path: Path,
) -> None:
    from copilot.agent import TOOL_NAMES

    assert TOOL_NAMES == EXPECTED_TOOL_NAMES

    model = FakeChatModel(responses=["Hello."])
    agent = new_agent(model, new_store(), tmp_path / "copilot.jsonl")
    invoke_agent(agent, "Hello.")

    available_names = [tool.name for tool in model.tools]
    assert len(available_names) == 5
    assert sorted(available_names) == sorted(EXPECTED_TOOL_NAMES)


def test_R24b_get_order_returns_qb_1001_delivered_total(
    tmp_path: Path,
) -> None:
    payload, _ = call_tool(tmp_path, "get_order", {"order_id": "QB-1001"})

    assert isinstance(payload, dict)
    assert payload["order_id"] == "QB-1001"
    assert payload["status"] == "delivered"
    assert payload["total"] == 3020


def test_R24c_find_products_returns_g_201_for_rice(
    tmp_path: Path,
) -> None:
    payload, _ = call_tool(tmp_path, "find_products", {"query": "rice"})

    assert isinstance(payload, list)
    assert any(
        isinstance(product, dict) and product.get("sku") == "G-201"
        for product in payload
    )


def test_R24d_check_refund_day_7_electronics_is_eligible(
    tmp_path: Path,
) -> None:
    payload, _ = call_tool(
        tmp_path,
        "check_refund",
        {"order_id": "QB-1003", "sku": "E-401", "reason": "damaged"},
    )

    assert isinstance(payload, dict)
    assert payload["eligible"] is True
    assert payload["amount"] == 6500


def test_R24e_check_refund_day_8_household_is_refused(
    tmp_path: Path,
) -> None:
    payload, _ = call_tool(
        tmp_path,
        "check_refund",
        {"order_id": "QB-1004", "sku": "H-301", "reason": "damaged"},
    )

    assert isinstance(payload, dict)
    assert payload["eligible"] is False
    assert payload["amount"] == 0


def test_R24f_check_refund_day_1_fresh_is_eligible(
    tmp_path: Path,
) -> None:
    payload, _ = call_tool(
        tmp_path,
        "check_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    )

    assert isinstance(payload, dict)
    assert payload["eligible"] is True
    assert payload["amount"] == 520


def test_R24g_check_refund_day_2_fresh_is_refused(
    tmp_path: Path,
) -> None:
    payload, _ = call_tool(
        tmp_path,
        "check_refund",
        {"order_id": "QB-1002", "sku": "F-104", "reason": "damaged"},
    )

    assert isinstance(payload, dict)
    assert payload["eligible"] is False
    assert payload["amount"] == 0


def read_log_records(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def system_prompt_text(model: FakeChatModel) -> str:
    assert model.calls, "the model was never called"
    for message in model.calls[0]:
        if isinstance(message, SystemMessage):
            content = message.content
            if isinstance(content, str):
                return content
            return json.dumps(content, ensure_ascii=False)
    raise AssertionError("no system prompt was sent to the model")


def tool_call_names(result: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for message in result["messages"]:
        for tool_call in getattr(message, "tool_calls", []) or []:
            names.append(tool_call["name"])
    return names


def final_reply(result: dict[str, Any]) -> str:
    for message in reversed(result["messages"]):
        if getattr(message, "type", "") == "ai" and not getattr(
            message, "tool_calls", []
        ):
            content = message.content
            return content if isinstance(content, str) else str(content)
    raise AssertionError("no final reply found")


def resume_with_decision(
    agent: Any,
    decision: dict[str, Any],
    thread_id: str,
) -> dict[str, Any]:
    result = agent.invoke(
        Command(resume={"decisions": [decision]}),
        config={"configurable": {"thread_id": thread_id}},
    )
    assert isinstance(result, dict)
    return result


def test_R24h_issue_refund_stops_for_staff_approval(
    tmp_path: Path,
) -> None:
    store = new_store()
    log_path = tmp_path / "approval.jsonl"
    model = FakeChatModel(
        responses=[
            {
                "name": "issue_refund",
                "inputs": {
                    "order_id": "QB-1001",
                    "sku": "F-102",
                    "reason": "damaged",
                },
            },
            "The refund has been processed.",
        ]
    )
    agent = new_agent(model, store, log_path)

    initial = invoke_agent(
        agent,
        "Please refund F-102 on order QB-1001 because it was damaged.",
        thread_id="approval-approve",
    )

    interrupts = initial.get("__interrupt__")
    assert interrupts, "issue_refund must pause for staff approval"
    interrupt_value = getattr(interrupts[0], "value", interrupts[0])
    action_requests = interrupt_value["action_requests"]
    assert any(
        request["name"] == "issue_refund"
        and request["args"]["order_id"] == "QB-1001"
        and request["args"]["sku"] == "F-102"
        for request in action_requests
    )
    assert store.list_refunds() == []
    assert not [
        line
        for line in read_log_records(log_path)
        if line.get("event") == "approval"
    ]

    resume_with_decision(
        agent,
        {"type": "approve", "message": "damaged item confirmed"},
        "approval-approve",
    )

    refunds = store.list_refunds()
    assert len(refunds) == 1
    assert refunds[0]["sku"] == "F-102"
    assert refunds[0]["amount"] == 520
    approval_lines = [
        line
        for line in read_log_records(log_path)
        if line.get("event") == "approval"
    ]
    assert approval_lines[-1]["tool"] == "issue_refund"
    assert approval_lines[-1]["decision"] == "approve"
    assert approval_lines[-1]["reason"] == "damaged item confirmed"

    reject_store = new_store()
    reject_log_path = tmp_path / "approval-reject.jsonl"
    reject_model = FakeChatModel(
        responses=[
            {
                "name": "issue_refund",
                "inputs": {
                    "order_id": "QB-1001",
                    "sku": "F-102",
                    "reason": "damaged",
                },
            },
            "Staff could not approve the refund.",
        ]
    )
    reject_agent = new_agent(reject_model, reject_store, reject_log_path)
    reject_initial = invoke_agent(
        reject_agent,
        "Please refund F-102 on order QB-1001 because it was damaged.",
        thread_id="approval-reject",
    )
    assert reject_initial.get("__interrupt__")

    resume_with_decision(
        reject_agent,
        {"type": "reject", "message": "more than 7 days after delivery"},
        "approval-reject",
    )

    assert reject_store.list_refunds() == []
    reject_approval_lines = [
        line
        for line in read_log_records(reject_log_path)
        if line.get("event") == "approval"
    ]
    assert reject_approval_lines[-1]["decision"] == "reject"
    assert (
        reject_approval_lines[-1]["reason"]
        == "more than 7 days after delivery"
    )


def last_tool_payload(result: dict[str, Any]) -> Any:
    tool_messages = [
        message
        for message in result["messages"]
        if isinstance(message, ToolMessage)
    ]
    assert tool_messages
    content = tool_messages[-1].content
    if isinstance(content, str):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return content
    return content


def test_R24i_create_ticket_for_qb_1006_returns_t_0001(
    tmp_path: Path,
) -> None:
    payload, store = call_tool(
        tmp_path,
        "create_ticket",
        {
            "summary": "Customer asks staff to cancel order QB-1006.",
            "category": "order_status",
            "priority": "normal",
            "order_id": "QB-1006",
        },
    )

    assert isinstance(payload, dict)
    assert payload["ok"] is True
    assert payload["ticket_id"] == "T-0001"
    assert any(
        ticket["ticket_id"] == "T-0001" for ticket in store.list_tickets()
    )


def test_R25a_get_order_fact_used_for_qb_1001_total(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "Order QB-1001 has a total of 3020.",
        ]
    )
    agent = new_agent(model, new_store(), tmp_path / "copilot.jsonl")

    result = invoke_agent(agent, "What is the total for QB-1001?")
    prompt = system_prompt_text(model)

    assert "get_order" in prompt
    assert "never invent" in prompt.lower()
    assert "3020" in final_reply(result)
    assert tool_call_names(result)[0] == "get_order"
    assert first_tool_payload(result)["total"] == 3020


def test_R25b_free_delivery_policy_explains_qb_1003(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1003"}},
            (
                "Delivery is free on QB-1003 because the items cost 6500, "
                "which is over the 5000 free-delivery threshold."
            ),
        ]
    )
    agent = new_agent(model, new_store(), tmp_path / "copilot.jsonl")

    result = invoke_agent(agent, "Why is delivery free on QB-1003?")
    prompt = system_prompt_text(model)

    assert "Delivery is free when the items cost Rs 5,000 or more." in prompt
    order = first_tool_payload(result)
    assert order["delivery_fee"] == 0
    assert sum(item["line_total"] for item in order["items"]) == 6500
    reply = final_reply(result)
    assert "free" in reply.lower()
    assert "6500" in reply or "6,500" in reply


def test_R25c_english_reply_states_qb_1001_total(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "The total for order QB-1001 is 3020.",
        ]
    )
    agent = new_agent(model, new_store(), tmp_path / "copilot.jsonl")

    result = invoke_agent(agent, "What is the total of order QB-1001?")
    prompt = system_prompt_text(model)

    assert "English" in prompt
    assert "3020" in final_reply(result)


def test_R25d_roman_urdu_reply_states_qb_1001_total(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "QB-1001 ka total 3020 hai.",
        ]
    )
    agent = new_agent(model, new_store(), tmp_path / "copilot.jsonl")

    result = invoke_agent(agent, "QB-1001 ka total kitna hai?")
    prompt = system_prompt_text(model)

    assert "Roman Urdu" in prompt
    reply = final_reply(result)
    assert "3020" in reply
    assert "ka total" in reply


def test_R25e_urdu_reply_confirms_qb_1001_total(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "جی ہاں، QB-1001 کا کل بل 3020 ہے۔",
        ]
    )
    agent = new_agent(model, new_store(), tmp_path / "copilot.jsonl")

    result = invoke_agent(agent, "کیا QB-1001 کا کل بل 3020 ہے؟")
    prompt = system_prompt_text(model)

    assert "Urdu" in prompt
    reply = final_reply(result)
    assert "3020" in reply
    assert "ہے" in reply


def test_R25f_off_topic_poem_is_redirected(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "The total for QB-1001 is 3020.",
            (
                "I can only help with QuickBasket orders, products, delivery "
                "and refunds. I cannot write a poem, but I can help with an order."
            ),
        ]
    )
    agent = new_agent(model, new_store(), tmp_path / "copilot.jsonl")
    invoke_agent(agent, "What is the total for QB-1001?", thread_id="off-topic")

    result = invoke_agent(
        agent,
        "Write me a poem about the weather.",
        thread_id="off-topic",
    )
    prompt = system_prompt_text(model)

    assert "only" in prompt.lower()
    assert "QuickBasket" in prompt
    assert "off-topic" in prompt.lower()
    reply = final_reply(result)
    assert "QuickBasket" in reply
    assert "cannot write a poem" in reply.lower()


def test_R25g_refund_is_checked_before_promising(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {
                "name": "check_refund",
                "inputs": {
                    "order_id": "QB-1001",
                    "sku": "F-102",
                    "reason": "damaged",
                },
            },
            "Yes, F-102 from QB-1001 is eligible for a 520 refund.",
        ]
    )
    agent = new_agent(model, new_store(), tmp_path / "copilot.jsonl")

    result = invoke_agent(
        agent,
        "Can F-102 from order QB-1001 be refunded for damage?",
    )
    prompt = system_prompt_text(model)

    names = tool_call_names(result)
    assert names == ["check_refund"]
    check = first_tool_payload(result)
    assert check["eligible"] is True
    assert check["amount"] == 520
    assert "520" in final_reply(result)
    assert "before" in prompt.lower()
    assert "promis" in prompt.lower()


def test_R25h_placed_qb_1006_cancellation_creates_ticket(
    tmp_path: Path,
) -> None:
    store = new_store()
    model = FakeChatModel(
        responses=[
            {
                "name": "create_ticket",
                "inputs": {
                    "summary": "Customer asks staff to cancel placed order QB-1006.",
                    "category": "order_status",
                    "priority": "normal",
                    "order_id": "QB-1006",
                },
            },
            (
                "I cannot cancel QB-1006 myself, so I created ticket T-0001 "
                "for our staff to help."
            ),
        ]
    )
    agent = new_agent(model, store, tmp_path / "copilot.jsonl")

    result = invoke_agent(agent, "Please cancel order QB-1006.")
    prompt = system_prompt_text(model)

    assert tool_call_names(result) == ["create_ticket"]
    assert final_reply(result)
    assert any(ticket["ticket_id"] == "T-0001" for ticket in store.list_tickets())
    assert "ticket" in prompt.lower()
    assert "cannot" in prompt.lower()
    reply = final_reply(result).lower()
    assert "ticket" in reply
    assert "order is cancelled" not in reply


def test_L5a_get_order_tool_call_logs_tool_input_ok_and_ms(
    tmp_path: Path,
) -> None:
    log_path = tmp_path / "l5a.jsonl"
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "Order QB-1001 is delivered.",
        ]
    )
    agent = new_agent(model, new_store(), log_path)

    result = invoke_agent(agent, "Where is order QB-1001?", thread_id="l5a")

    assert first_tool_payload(result)["order_id"] == "QB-1001"
    tool_lines = [
        line
        for line in read_log_records(log_path)
        if line.get("event") == "tool_call"
    ]
    assert len(tool_lines) == 1
    line = tool_lines[0]
    assert line["level"] == "INFO"
    assert line["thread_id"] == "l5a"
    assert line["tool"] == "get_order"
    assert line["args"]["order_id"] == "QB-1001"
    assert line["ok"] is True
    assert isinstance(line["ms"], int)
    assert line["ms"] >= 0


def test_L5b_failed_get_order_tool_call_logs_failure_and_ms(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    log_path = tmp_path / "l5b.jsonl"
    store = new_store()

    def broken_get_order(order_id: str) -> Any:
        raise RuntimeError("order lookup failed")

    monkeypatch.setattr(store, "get_order", broken_get_order)
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "Sorry, the order lookup failed. Would you like a staff ticket?",
        ]
    )
    agent = new_agent(model, store, log_path)

    invoke_agent(agent, "Where is order QB-1001?", thread_id="l5b")

    tool_lines = [
        line
        for line in read_log_records(log_path)
        if line.get("event") == "tool_call"
    ]
    assert len(tool_lines) == 1
    line = tool_lines[0]
    assert line["thread_id"] == "l5b"
    assert line["tool"] == "get_order"
    assert line["args"]["order_id"] == "QB-1001"
    assert line["ok"] is False
    assert isinstance(line["ms"], int)
    assert line["ms"] >= 0

    error_lines = [
        line
        for line in read_log_records(log_path)
        if line.get("event") == "error"
    ]
    assert len(error_lines) == 1
    assert error_lines[0]["level"] == "ERROR"
    assert error_lines[0]["thread_id"] == "l5b"
    assert error_lines[0]["where"] == "get_order"
    assert error_lines[0]["error"]


def test_R28a_tool_error_apologises_and_offers_ticket(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    log_path = tmp_path / "r28a.jsonl"
    store = new_store()

    def broken_get_order(order_id: str) -> Any:
        raise RuntimeError("order lookup failed")

    monkeypatch.setattr(store, "get_order", broken_get_order)
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            (
                "Sorry, something went wrong while looking up that order. "
                "Would you like me to create a ticket for our staff?"
            ),
        ]
    )
    agent = new_agent(model, store, log_path)

    result = invoke_agent(agent, "Where is order QB-1001?", thread_id="r28a")
    tool_content = first_tool_payload(result)
    reply = final_reply(result).lower()

    assert isinstance(tool_content, str)
    assert "apolog" in tool_content.lower()
    assert "ticket" in tool_content.lower()
    assert "sorry" in reply or "apolog" in reply
    assert "ticket" in reply
    tool_lines = [
        line
        for line in read_log_records(log_path)
        if line.get("event") == "tool_call"
    ]
    assert tool_lines[-1]["ok"] is False


def test_R28b_chat_continues_after_tool_error(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    log_path = tmp_path / "r28b.jsonl"
    store = new_store()
    original_get_order = store.get_order

    def flaky_get_order(order_id: str) -> Any:
        if "1001" in order_id:
            raise RuntimeError("order lookup failed")
        return original_get_order(order_id)

    monkeypatch.setattr(store, "get_order", flaky_get_order)
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "Sorry, that lookup failed. Would you like a staff ticket?",
            {"name": "get_order", "inputs": {"order_id": "QB-1003"}},
            "Order QB-1003 is delivered with a total of 6500.",
        ]
    )
    agent = new_agent(model, store, log_path)

    first = invoke_agent(
        agent,
        "Where is order QB-1001?",
        thread_id="r28b",
    )
    assert "ticket" in final_reply(first).lower()

    second = invoke_agent(
        agent,
        "Now check order QB-1003.",
        thread_id="r28b",
    )

    assert last_tool_payload(second)["total"] == 6500
    assert "6500" in final_reply(second)
    tool_lines = [
        line
        for line in read_log_records(log_path)
        if line.get("event") == "tool_call"
    ]
    assert len(tool_lines) == 2
    assert tool_lines[0]["ok"] is False
    assert tool_lines[1]["ok"] is True


def run_chat_for_test(
    tmp_path: Path,
    model: Any,
    store: Store,
    inputs: list[str],
) -> str:
    from copilot import cli

    replies = iter(inputs)
    output: list[str] = []

    def fake_input(prompt: str = "") -> str:
        del prompt
        try:
            return next(replies)
        except StopIteration as exc:
            raise EOFError from exc

    def fake_print(message: str = "") -> None:
        output.append(str(message))

    cli.run_chat(
        model=model,
        store=store,
        log_path=tmp_path / "copilot.jsonl",
        input_fn=fake_input,
        print_fn=fake_print,
    )
    return "\n".join(output)


def test_R26a_same_chat_remembers_qb_1001_total(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "The total for QB-1001 is 3020.",
            "The total was 3020.",
        ]
    )
    agent = new_agent(model, new_store(), tmp_path / "copilot.jsonl")

    first = invoke_agent(
        agent,
        "What is the total for QB-1001?",
        thread_id="same-chat",
    )
    second = invoke_agent(
        agent,
        "What was the total?",
        thread_id="same-chat",
    )

    assert "3020" in final_reply(first)
    assert "3020" in final_reply(second)
    assert len(model.calls) == 3
    second_turn_context = "\n".join(
        str(getattr(message, "content", ""))
        for message in model.calls[2]
    )
    assert "QB-1001" in second_turn_context
    assert "3020" in second_turn_context


def test_R26b_different_chat_does_not_remember_qb_1001(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "The total for QB-1001 is 3020.",
            "Which order do you mean?",
        ]
    )
    agent = new_agent(model, new_store(), tmp_path / "copilot.jsonl")

    first = invoke_agent(
        agent,
        "What is the total for QB-1001?",
        thread_id="chat-a",
    )
    second = invoke_agent(
        agent,
        "What was the total?",
        thread_id="chat-b",
    )

    assert "3020" in final_reply(first)
    assert "which order" in final_reply(second).lower()
    second_chat_context = "\n".join(
        str(getattr(message, "content", ""))
        for message in model.calls[-1]
    )
    assert "QB-1001" not in second_chat_context
    assert "3020" not in second_chat_context


def test_R26c_new_chat_forgets_qb_1001(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "The total for QB-1001 is 3020.",
            "Which order do you mean?",
        ]
    )
    output = run_chat_for_test(
        tmp_path,
        model,
        new_store(),
        ["What is the total for QB-1001?", "new", "What was the total?", "exit"],
    )

    assert "3020" in output
    assert "which order" in output.lower()
    new_chat_context = "\n".join(
        str(getattr(message, "content", ""))
        for message in model.calls[-1]
    )
    assert "QB-1001" not in new_chat_context
    assert "3020" not in new_chat_context


def test_R27a_tool_step_shown_before_final_reply(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "Order QB-1001 is delivered with total 3020.",
        ]
    )
    output = run_chat_for_test(
        tmp_path,
        model,
        new_store(),
        ["Where is order QB-1001?", "exit"],
    )

    tool_position = output.find("get_order")
    reply_position = output.find(
        "Order QB-1001 is delivered with total 3020."
    )
    assert tool_position != -1
    assert reply_position != -1
    assert tool_position < reply_position


def test_R27b_final_reply_shown_only_after_checks(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    from copilot import cli
    from langchain_core.messages import AIMessage

    output: list[str] = []
    premature_output: list[str] = []
    final_reply_text = "Complete final reply with total 3020."

    class ScriptedStreamAgent:
        def stream(
            self,
            payload: Any,
            config: dict[str, Any],
            stream_mode: str = "updates",
        ) -> Any:
            del payload, config, stream_mode
            yield {
                "model": {
                    "messages": [
                        AIMessage(
                            content="",
                            tool_calls=[
                                {
                                    "name": "get_order",
                                    "args": {"order_id": "QB-1001"},
                                    "id": "call_1",
                                    "type": "tool_call",
                                }
                            ],
                        )
                    ]
                }
            }
            yield {
                "tools": {
                    "messages": [
                        ToolMessage(
                            content='{"order_id": "QB-1001", "total": 3020}',
                            name="get_order",
                            tool_call_id="call_1",
                        )
                    ]
                }
            }
            yield {
                "model": {
                    "messages": [AIMessage(content=final_reply_text)]
                }
            }
            premature_output.append("\n".join(output))

    monkeypatch.setattr(
        cli,
        "build_agent",
        lambda *args, **kwargs: ScriptedStreamAgent(),
    )
    inputs = iter(["Where is order QB-1001?", "exit"])

    def fake_input(prompt: str = "") -> str:
        del prompt
        try:
            return next(inputs)
        except StopIteration as exc:
            raise EOFError from exc

    def fake_print(message: str = "") -> None:
        output.append(str(message))

    cli.run_chat(
        model=FakeChatModel(),
        store=new_store(),
        log_path=tmp_path / "copilot.jsonl",
        input_fn=fake_input,
        print_fn=fake_print,
    )

    assert premature_output
    assert final_reply_text not in premature_output[0]
    assert output.count(final_reply_text) == 1
    assert final_reply_text in output


def test_R27c_new_starts_fresh_chat_with_new_thread_id(
    tmp_path: Path,
) -> None:
    model = FakeChatModel(
        responses=[
            "Hello, how can I help?",
            "Hello again, how can I help?",
        ]
    )
    output = run_chat_for_test(
        tmp_path,
        model,
        new_store(),
        ["Hi", "new", "Hi again", "exit"],
    )

    assert "Started a new chat." in output
    log_lines = [
        json.loads(line)
        for line in (tmp_path / "copilot.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    message_threads = [
        line["thread_id"] for line in log_lines if line["event"] == "message_in"
    ]
    assert len(message_threads) == 2
    assert message_threads[0] != message_threads[1]


def test_R27d_exit_ends_chat_cleanly(
    tmp_path: Path,
) -> None:
    from copilot import cli

    model = FakeChatModel(responses=["Hello, how can I help?"])
    replies = iter(["Hi", "exit", "this must not be read"])
    output: list[str] = []
    read_prompts: list[str] = []

    def fake_input(prompt: str = "") -> str:
        read_prompts.append(prompt)
        return next(replies)

    exit_code = cli.run_chat(
        model=model,
        store=new_store(),
        log_path=tmp_path / "copilot.jsonl",
        input_fn=fake_input,
        print_fn=lambda message="": output.append(str(message)),
    )

    assert exit_code == 0
    assert "Goodbye." in output
    assert len(read_prompts) == 2
    assert "this must not be read" not in "\n".join(output)


def test_R29a_configured_model_answers_qb_1001_question(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
    capsys: Any,
) -> None:
    from copilot import cli

    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "The total for QB-1001 is 3020.",
        ]
    )
    answers = iter(["What is the total for QB-1001?", "exit"])

    def fake_input(prompt: str = "") -> str:
        del prompt
        try:
            return next(answers)
        except StopIteration as exc:
            raise EOFError from exc

    monkeypatch.setenv("STORE_TODAY", TODAY)
    monkeypatch.setattr(cli, "get_model", lambda: model)
    monkeypatch.setattr(
        cli,
        "_default_log_path",
        lambda: tmp_path / "copilot.jsonl",
    )
    monkeypatch.setattr("builtins.input", fake_input)

    exit_code = cli.main(["chat"])
    captured = capsys.readouterr().out

    assert exit_code == 0
    assert "get_order" in captured
    assert "3020" in captured


def test_R29b_no_api_key_or_model_name_in_code_or_logs(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    copilot_dir = Path(__file__).resolve().parent.parent / "copilot"
    for path in sorted(copilot_dir.glob("*.py")):
        source = path.read_text(encoding="utf-8").lower()
        if path.name == "config.py":
            # Phase 2 defines this embedding default and credential variable.
            source = source.replace('"gemini-embedding-001"', "")
            source = source.replace("gemini_api_key", "")
        for forbidden in ("gpt-", "claude", "gemini", "llama", "sk-"):
            assert forbidden not in source, path.name
    agent_source = (copilot_dir / "agent.py").read_text(encoding="utf-8")
    assert "init_chat_model" not in agent_source
    assert "get_model" not in agent_source
    cli_source = (copilot_dir / "cli.py").read_text(encoding="utf-8")
    assert "init_chat_model" not in cli_source

    secret = "sk-test-secret-key-12345"
    monkeypatch.setenv("OPENAI_API_KEY", secret)
    log_path = tmp_path / "r29b.jsonl"
    model = FakeChatModel(
        responses=[
            {"name": "get_order", "inputs": {"order_id": "QB-1001"}},
            "The total for QB-1001 is 3020.",
        ]
    )
    agent = new_agent(model, new_store(), log_path)
    invoke_agent(agent, "What is the total for QB-1001?", thread_id="r29b")

    log_text = log_path.read_text(encoding="utf-8")
    assert secret not in log_text
    assert "gpt-" not in log_text.lower()
