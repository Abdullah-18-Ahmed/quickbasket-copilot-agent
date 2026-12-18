from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    HumanInTheLoopMiddleware,
    ToolErrorMiddleware,
)
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_config

from copilot.logs import log_event
from copilot.store import Store

TOOL_NAMES = [
    "get_order",
    "find_products",
    "check_refund",
    "issue_refund",
    "create_ticket",
]


def _json_result(result: Any) -> str:
    return json.dumps(result, ensure_ascii=False)


def _build_system_prompt() -> str:
    policies_path = Path(__file__).resolve().parent.parent / "data" / "policies.md"
    policies = policies_path.read_text(encoding="utf-8")
    behavior = """You are the QuickBasket Support Copilot for QuickBasket, an online grocery and home store in Karachi.
Use the tools for every order fact: use get_order for order details, find_products for product searches, and create_ticket for staff follow-up. Never invent an order fact, price, date, status, total or policy.
Check a refund with check_refund before promising anything about a refund or saying an item is eligible.
Issue a refund with issue_refund only after check_refund says it is eligible; staff must approve every refund before it is paid.
If staff reject a refund, politely tell the customer that the refund was not approved.
Reply in the customer's language: English, Urdu, or Roman Urdu.
Talk only about QuickBasket orders, products, delivery and refunds. If the topic is off-topic, politely redirect to QuickBasket support instead of answering it.
Create a ticket when you cannot solve a problem yourself, such as a cancellation request, and tell the customer the ticket number. Never say an order is cancelled unless it was actually cancelled.
The store policies below are part of your instructions:
"""
    return f"{behavior}\n{policies}"


def _current_thread_id() -> str | None:
    try:
        config = get_config()
    except RuntimeError:
        return None
    configurable = config.get("configurable", {})
    thread_id = configurable.get("thread_id")
    return str(thread_id) if thread_id is not None else None


def _message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text", "")))
        return "".join(parts)
    if content is None:
        return ""
    return str(content)


def _decision_reason(decision: dict[str, Any]) -> str:
    reason = decision.get("reason")
    if reason is None:
        reason = decision.get("message")
    return "" if reason is None else str(reason)


class _RefundApprovalMiddleware(HumanInTheLoopMiddleware):
    def __init__(self, log_path: str | Path) -> None:
        super().__init__(
            interrupt_on={
                "issue_refund": {
                    "allowed_decisions": ["approve", "reject"],
                }
            }
        )
        self._log_path = Path(log_path)

    def _process_decision(
        self,
        decision: Any,
        tool_call: Any,
        config: Any,
    ) -> Any:
        result = super()._process_decision(decision, tool_call, config)
        decision_type = decision.get("type")
        if tool_call["name"] == "issue_refund" and decision_type in {
            "approve",
            "reject",
        }:
            fields: dict[str, Any] = {
                "tool": "issue_refund",
                "decision": decision_type,
                "reason": _decision_reason(decision),
            }
            thread_id = _current_thread_id()
            if thread_id is not None:
                fields["thread_id"] = thread_id
            log_event(self._log_path, "approval", **fields)
        return result


def _log_tool_call(
    log_path: Path,
    tool_name: str,
    args: dict[str, Any],
    ok: bool,
    ms: int,
) -> None:
    fields: dict[str, Any] = {
        "tool": tool_name,
        "args": args,
        "ok": ok,
        "ms": ms,
    }
    thread_id = _current_thread_id()
    if thread_id is not None:
        fields["thread_id"] = thread_id
    log_event(log_path, "tool_call", **fields)


def _tool_result_ok(result: Any, tool_name: str) -> bool:
    if isinstance(result, ToolMessage):
        if result.status == "error":
            return False
        content = result.content
    else:
        content = result
    if tool_name == "get_order" and content == "not found":
        return False
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return True
        if isinstance(parsed, dict) and parsed.get("ok") is False:
            return False
    return True


def _elapsed_ms(start: float) -> int:
    return max(0, int(round((time.perf_counter() - start) * 1000)))


class _ToolCallLoggingMiddleware(AgentMiddleware):
    def __init__(self, log_path: str | Path) -> None:
        self._log_path = Path(log_path)

    def wrap_tool_call(
        self,
        request: Any,
        handler: Any,
    ) -> Any:
        tool_call = request.tool_call
        tool_name = str(tool_call["name"])
        raw_args = tool_call.get("args")
        args = raw_args if isinstance(raw_args, dict) else {}
        start = time.perf_counter()
        try:
            result = handler(request)
        except Exception:
            _log_tool_call(
                self._log_path,
                tool_name,
                args,
                False,
                _elapsed_ms(start),
            )
            raise
        _log_tool_call(
            self._log_path,
            tool_name,
            args,
            _tool_result_ok(result, tool_name),
            _elapsed_ms(start),
        )
        return result


def _tool_error_guidance(request: Any) -> str:
    tool_name = request.tool_call["name"]
    return (
        f"The {tool_name} tool failed with an internal error. "
        "Apologise to the customer and say you are sorry. Offer to create a "
        "ticket for our staff. Do not share internal error details. The chat "
        "can continue with other QuickBasket questions."
    )


class _MessageLoggingMiddleware(AgentMiddleware):
    def __init__(self, log_path: str | Path) -> None:
        self._log_path = Path(log_path)

    def before_agent(self, state: Any, runtime: Any) -> None:
        del runtime
        messages = state.get("messages", []) if isinstance(state, dict) else []
        if not messages:
            return None
        last = messages[-1]
        if getattr(last, "type", "") == "human":
            text = _message_text(getattr(last, "content", ""))
            fields: dict[str, Any] = {"text": text, "chars": len(text)}
            thread_id = _current_thread_id()
            if thread_id is not None:
                fields["thread_id"] = thread_id
            log_event(self._log_path, "message_in", **fields)
        return None

    def after_agent(self, state: Any, runtime: Any) -> None:
        del runtime
        messages = state.get("messages", []) if isinstance(state, dict) else []
        if not messages:
            return None
        last = messages[-1]
        if getattr(last, "type", "") == "ai" and not getattr(
            last, "tool_calls", None
        ):
            text = _message_text(getattr(last, "content", ""))
            if text:
                fields: dict[str, Any] = {"text": text}
                thread_id = _current_thread_id()
                if thread_id is not None:
                    fields["thread_id"] = thread_id
                log_event(self._log_path, "message_out", **fields)
        return None


def _build_middleware(log_path: str | Path) -> list[Any]:
    log_file = Path(log_path)

    def on_tool_error(exc: Exception, request: Any) -> str:
        fields: dict[str, Any] = {
            "where": request.tool_call["name"],
            "error": f"{type(exc).__name__}: {exc}",
        }
        thread_id = _current_thread_id()
        if thread_id is not None:
            fields["thread_id"] = thread_id
        log_event(log_file, "error", level="ERROR", **fields)
        return _tool_error_guidance(request)

    return [
        _MessageLoggingMiddleware(log_file),
        _RefundApprovalMiddleware(log_file),
        ToolErrorMiddleware(on_error=on_tool_error, tools=TOOL_NAMES),
        _ToolCallLoggingMiddleware(log_file),
    ]


def _build_tools(store: Store) -> list[BaseTool]:
    @tool
    def get_order(order_id: str) -> str:
        """Look up a QuickBasket order by its order ID.

        Use this for every order fact such as status, dates, items, delivery fee,
        totals, customer area and delivery notes. The order ID is required and
        may be written like QB-1001. Returns the order details, or "not found".
        """
        order = store.get_order(order_id)
        if order is None:
            return "not found"
        return _json_result(order)

    @tool
    def find_products(query: str) -> str:
        """Search QuickBasket products by part of the product name or SKU.

        Use this to find products, prices, SKUs and stock status. The query is
        the product name or SKU text to search for. Returns up to 5 products.
        """
        return _json_result(store.find_products(query))

    @tool
    def check_refund(order_id: str, sku: str, reason: str) -> str:
        """Check whether one item line in an order can get a refund.

        Use this before promising or issuing any refund. The order_id is the
        order to check, sku is the item line SKU, and reason is the customer's
        refund reason such as damaged, wrong_item, missing, expired,
        not_working or changed_mind. Returns eligibility, amount and a message.
        """
        return _json_result(store.check_refund(order_id, sku, reason))

    @tool
    def issue_refund(order_id: str, sku: str, reason: str) -> str:
        """Issue a refund for one eligible item line in a delivered order.

        Use only after check_refund says the item is eligible. The order_id is
        the order, sku is the item line SKU, and reason is the refund reason.
        Staff must approve this call before any refund is recorded or paid.
        Returns the refund number and amount, or an error.
        """
        return _json_result(store.issue_refund(order_id, sku, reason))

    @tool
    def create_ticket(
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> str:
        """Create a support ticket for staff follow-up.

        Use this when the copilot cannot solve the problem itself, such as an
        order cancellation request, or when a customer needs staff help. The
        summary is one line up to 200 characters, category is order_status,
        refund, delivery_problem, product_question, complaint or other,
        priority is low, normal, high or urgent, and order_id is optional.
        Returns the ticket number, or an error.
        """
        return _json_result(
            store.create_ticket(summary, category, priority, order_id)
        )

    return [get_order, find_products, check_refund, issue_refund, create_ticket]


def build_agent(
    model: Any,
    store: Store,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    log_path: str | Path = "logs/copilot.jsonl",
) -> Any:
    """Build the QuickBasket support agent with the five contract tools."""
    tools = _build_tools(store)
    if checkpointer is None:
        checkpointer = InMemorySaver()
    return create_agent(
        model=model,
        tools=tools,
        system_prompt=_build_system_prompt(),
        middleware=_build_middleware(log_path),
        checkpointer=checkpointer,
    )
