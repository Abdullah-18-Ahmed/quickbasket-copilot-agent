from __future__ import annotations

import argparse
import json
import os
import uuid
from contextlib import closing
from pathlib import Path
from typing import Any, Callable

from langgraph.types import Command

from copilot.agent import build_agent
from copilot.config import get_embeddings, get_model, get_vector_client, store_today
from copilot.knowledge import build_index
from copilot.logs import log_event, summarize_logs
from copilot.store import Store
from copilot.triage import triage_message


def _default_log_path() -> Path:
    return Path("logs") / "copilot.jsonl"


def _positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _print_summary(path: Path) -> None:
    summary = summarize_logs(path)
    print(f"Messages in: {summary['messages_in']}")
    print(f"Messages out: {summary['messages_out']}")
    print(f"Tool calls: {summary['tool_calls']}")
    print(f"Tool errors: {summary['tool_errors']}")
    print(f"Blocked messages: {summary['blocked']}")
    print(f"Refunds approved: {summary['refunds_approved']}")
    print(f"Refunds rejected: {summary['refunds_rejected']}")
    print(f"Errors: {summary['errors']}")


def _render_value(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _format_log_line(line: dict[str, Any]) -> str:
    base_keys = {"time", "level", "event", "thread_id"}
    parts = [
        str(line.get("time", "")),
        str(line.get("level", "")),
        str(line.get("event", "")),
    ]
    if line.get("thread_id") is not None:
        parts.append(f"thread={line['thread_id']}")
    for key, value in line.items():
        if key not in base_keys:
            parts.append(f"{key}={_render_value(value)}")
    return " ".join(part for part in parts if part)


def _print_last_lines(path: Path, count: int) -> None:
    if not path.exists():
        print("No log lines yet.")
        return

    raw_lines = [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    for raw_line in raw_lines[-count:]:
        try:
            parsed = json.loads(raw_line)
        except json.JSONDecodeError:
            print(raw_line)
            continue
        if isinstance(parsed, dict):
            print(_format_log_line(parsed))
        else:
            print(raw_line)


def _new_thread_id() -> str:
    return uuid.uuid4().hex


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


def _print_tool_step(tool_call: dict[str, Any], print_fn: Callable[[str], None]) -> None:
    name = tool_call.get("name", "")
    args = tool_call.get("args", {})
    print_fn(f"[tool] {name}({json.dumps(args, ensure_ascii=False)})")


def _ask_approval(
    interrupt_value: dict[str, Any],
    input_fn: Callable[[str], str],
    print_fn: Callable[[str], None],
    store: Store | None = None,
) -> dict[str, Any]:
    decisions: list[dict[str, Any]] = []
    for action in interrupt_value.get("action_requests", []):
        name = action.get("name", "")
        args = action.get("args", {})
        if name == "issue_refund":
            amount: Any = None
            if store is not None:
                check = store.check_refund(
                    str(args.get("order_id", "")),
                    str(args.get("sku", "")),
                    str(args.get("reason", "")),
                )
                amount = check.get("amount")
            print_fn(
                "Refund approval needed: "
                f"order {args.get('order_id')}, item {args.get('sku')}, "
                f"reason {args.get('reason')}, amount Rs {amount}."
            )
        else:
            print_fn(
                f"Approval needed for {name} with arguments "
                f"{json.dumps(args, ensure_ascii=False)}."
            )
        choice = ""
        while choice not in {"approve", "reject"}:
            answer = input_fn("Approve or reject (approve/reject): ")
            choice = answer.strip().lower()
            if choice not in {"approve", "reject"}:
                print_fn("Please type approve or reject.")
        reason = ""
        if choice == "reject":
            while not reason:
                reason = input_fn("Reason: ").strip()
                if not reason:
                    print_fn("A reason is needed to reject a refund.")
        else:
            reason = input_fn("Reason (optional): ").strip()
        decisions.append({"type": choice, "message": reason})
    return {"decisions": decisions}


def _stream_turn(
    agent: Any,
    thread_id: str,
    text: str,
    input_fn: Callable[[str], str],
    print_fn: Callable[[str], None],
    store: Store | None = None,
) -> str | None:
    config = {"configurable": {"thread_id": thread_id}}
    payload: Any = {"messages": [{"role": "user", "content": text}]}
    final_text: str | None = None
    printed_tool_calls: set[str] = set()

    while True:
        pending_interrupt: dict[str, Any] | None = None
        for chunk in agent.stream(
            payload,
            config=config,
            stream_mode="updates",
        ):
            if not isinstance(chunk, dict):
                continue
            if "__interrupt__" in chunk:
                interrupts = chunk["__interrupt__"]
                if interrupts:
                    first = interrupts[0]
                    pending_interrupt = getattr(first, "value", first)
                continue
            for update in chunk.values():
                if not isinstance(update, dict):
                    continue
                messages = update.get("messages") or []
                for message in messages:
                    tool_calls = getattr(message, "tool_calls", None) or []
                    if tool_calls:
                        for tool_call in tool_calls:
                            call_id = str(tool_call.get("id", ""))
                            if call_id and call_id in printed_tool_calls:
                                continue
                            if call_id:
                                printed_tool_calls.add(call_id)
                            _print_tool_step(tool_call, print_fn)
                    elif getattr(message, "type", "") == "ai":
                        content = _message_text(getattr(message, "content", ""))
                        if content.strip():
                            final_text = content
        if pending_interrupt is None:
            break
        decision_payload = _ask_approval(
            pending_interrupt,
            input_fn,
            print_fn,
            store,
        )
        payload = Command(resume=decision_payload)

    if final_text is not None:
        print_fn(final_text)
    return final_text


def run_chat(
    model: Any | None = None,
    store: Store | None = None,
    log_path: str | Path | None = None,
    input_fn: Callable[[str], str] | None = None,
    print_fn: Callable[[str], None] | None = None,
) -> int:
    if model is None:
        model = get_model()
    if store is None:
        store = Store(data_dir="data", today=store_today())
    if log_path is None:
        log_path = _default_log_path()
    if input_fn is None:
        input_fn = input
    if print_fn is None:
        print_fn = print

    path = Path(log_path)
    agent = build_agent(model, store, log_path=path)
    thread_id = _new_thread_id()
    print_fn(
        "QuickBasket Support Copilot. Type 'new' for a new chat or 'exit' to stop."
    )

    while True:
        try:
            text = input_fn("You: ")
        except (EOFError, KeyboardInterrupt):
            print_fn("")
            break
        if text.strip().lower() == "exit":
            print_fn("Goodbye.")
            break
        if text.strip().lower() == "new":
            thread_id = _new_thread_id()
            print_fn("Started a new chat.")
            continue
        try:
            _stream_turn(agent, thread_id, text, input_fn, print_fn, store)
        except (EOFError, KeyboardInterrupt):
            print_fn("")
            break
        except Exception as exc:
            log_event(
                path,
                "error",
                level="ERROR",
                thread_id=thread_id,
                where="chat",
                error=f"{type(exc).__name__}: {exc}",
            )
            print_fn("Sorry, something went wrong. Please try again.")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="copilot")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("chat", help="Chat with the support copilot")
    subparsers.add_parser("rebuild-index", help="Rebuild the help center search index")
    triage_parser = subparsers.add_parser(
        "triage",
        help="Triage one customer message",
    )
    triage_parser.add_argument("message", help="The customer message to triage")
    logs_parser = subparsers.add_parser("logs", help="Show the log summary")
    logs_parser.add_argument(
        "--last",
        type=_positive_int,
        default=None,
        metavar="N",
        help="Show the last N log lines in a readable form",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "chat":
        return run_chat()
    if args.command == "rebuild-index":
        collection = os.getenv("QDRANT_COLLECTION", "").strip() or "quickbasket_help"
        embeddings = get_embeddings()
        with closing(get_vector_client()) as client:
            counts = build_index(client, embeddings, collection=collection)
        print(f"Pages indexed: {counts['pages']}")
        print(f"Chunks indexed: {counts['chunks']}")
        return 0
    if args.command == "triage":
        result = triage_message(args.message, get_model())
        print(json.dumps(result.model_dump(), ensure_ascii=False))
        return 0
    path = _default_log_path()
    if args.command == "logs":
        if args.last is None:
            _print_summary(path)
        else:
            _print_last_lines(path, args.last)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
