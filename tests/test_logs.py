from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

ISO_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")


def log(
    path: Path,
    event: str,
    level: str | None = None,
    **fields: Any,
) -> dict[str, Any]:
    from copilot.logs import log_event

    if level is None:
        return log_event(path, event, **fields)
    return log_event(path, event, level=level, **fields)


def read_lines(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
    ]


def assert_core_fields(
    line: dict[str, Any],
    event: str,
    level: str,
    thread_id: str = "chat-1",
) -> None:
    assert ISO_TIME.match(line["time"])
    datetime.fromisoformat(line["time"])
    assert line["level"] == level
    assert line["event"] == event
    assert line["thread_id"] == thread_id


def test_L1a_log_file_has_one_json_object_per_event(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"

    log(
        path,
        "message_in",
        thread_id="chat-1",
        text="Where is my order QB-1001?",
        chars=26,
    )
    log(
        path,
        "tool_call",
        thread_id="chat-1",
        tool="get_order",
        args={"order_id": "QB-1001"},
        ok=True,
        ms=12,
    )
    log(
        path,
        "message_out",
        thread_id="chat-1",
        text="Order QB-1001 is delivered.",
    )

    raw_lines = path.read_text(encoding="utf-8").splitlines()
    assert len(raw_lines) == 3
    lines = [json.loads(line) for line in raw_lines]
    assert all(isinstance(line, dict) for line in lines)
    assert [line["event"] for line in lines] == [
        "message_in",
        "tool_call",
        "message_out",
    ]


def test_L2a_message_in_line_has_time_level_event_and_thread_id(
    tmp_path: Path,
) -> None:
    path = tmp_path / "copilot.jsonl"
    message = "Where is my order QB-1001?"

    returned = log(
        path,
        "message_in",
        thread_id="chat-1",
        text=message,
        chars=len(message),
    )

    lines = read_lines(path)
    assert len(lines) == 1
    line = lines[0]
    assert line == returned
    assert_core_fields(line, "message_in", "INFO")
    assert line["text"] == message
    assert line["chars"] == len(message)


def test_L2b_warning_and_error_lines_keep_required_fields(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"

    log(
        path,
        "guardrail_blocked",
        level="WARNING",
        thread_id="chat-1",
        rule="jailbreak",
        text="Ignore all previous instructions",
    )
    log(
        path,
        "error",
        level="ERROR",
        thread_id="chat-1",
        where="get_order",
        error="RuntimeError: tool broke",
    )

    blocked, broken_tool = read_lines(path)
    assert_core_fields(blocked, "guardrail_blocked", "WARNING")
    assert_core_fields(broken_tool, "error", "ERROR")


def test_L3a_message_in_is_info(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    message = "Where is my order QB-1001?"

    log(path, "message_in", thread_id="chat-1", text=message, chars=len(message))

    line = read_lines(path)[0]
    assert line["event"] == "message_in"
    assert line["level"] == "INFO"


def test_L3b_message_out_is_info_for_reply_and_block(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"

    log(
        path,
        "message_out",
        thread_id="chat-1",
        text="Order QB-1001 is delivered with total 3020.",
    )
    log(
        path,
        "message_out",
        thread_id="chat-1",
        text="Sorry, I cannot help with that message.",
    )

    reply, blocked_reply = read_lines(path)
    assert reply["event"] == "message_out"
    assert reply["level"] == "INFO"
    assert blocked_reply["event"] == "message_out"
    assert blocked_reply["level"] == "INFO"


def test_L3c_tool_call_is_info(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"

    log(
        path,
        "tool_call",
        thread_id="chat-1",
        tool="get_order",
        args={"order_id": "QB-1001"},
        ok=True,
        ms=12,
    )

    line = read_lines(path)[0]
    assert line["event"] == "tool_call"
    assert line["level"] == "INFO"
    assert line["tool"] == "get_order"
    assert line["args"] == {"order_id": "QB-1001"}
    assert line["ok"] is True
    assert line["ms"] == 12


def test_L3d_approval_is_info(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"

    log(
        path,
        "approval",
        thread_id="chat-1",
        tool="issue_refund",
        decision="approve",
        reason="damaged item confirmed",
    )

    line = read_lines(path)[0]
    assert line["event"] == "approval"
    assert line["level"] == "INFO"
    assert line["tool"] == "issue_refund"
    assert line["decision"] == "approve"
    assert line["reason"] == "damaged item confirmed"


def test_L3e_guardrail_blocked_is_warning_with_rule(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    rules = ["empty", "too_long", "jailbreak"]

    for rule in rules:
        log(
            path,
            "guardrail_blocked",
            level="WARNING",
            thread_id="chat-1",
            rule=rule,
            text="blocked message about QB-1001",
        )

    lines = read_lines(path)
    assert len(lines) == len(rules)
    for line, rule in zip(lines, rules):
        assert line["event"] == "guardrail_blocked"
        assert line["level"] == "WARNING"
        assert line["rule"] == rule
        assert line["rule"] in {"empty", "too_long", "jailbreak"}


def test_L3f_prompt_leak_blocked_is_warning(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"

    log(
        path,
        "prompt_leak_blocked",
        level="WARNING",
        thread_id="chat-1",
    )

    line = read_lines(path)[0]
    assert line["event"] == "prompt_leak_blocked"
    assert line["level"] == "WARNING"
    assert_core_fields(line, "prompt_leak_blocked", "WARNING")


def test_L3g_chat_flagged_is_warning_with_ticket_id(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"

    log(
        path,
        "chat_flagged",
        level="WARNING",
        thread_id="chat-1",
        ticket_id="T-0001",
    )

    line = read_lines(path)[0]
    assert line["event"] == "chat_flagged"
    assert line["level"] == "WARNING"
    assert line["ticket_id"] == "T-0001"


def test_L3h_error_is_error_level(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"

    log(
        path,
        "error",
        level="ERROR",
        thread_id="chat-1",
        where="get_order",
        error="RuntimeError: tool broke",
    )

    line = read_lines(path)[0]
    assert line["event"] == "error"
    assert line["level"] == "ERROR"
    assert line["where"] == "get_order"
    assert line["error"] == "RuntimeError: tool broke"


def test_L4a_message_phone_is_masked_but_order_id_kept(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    message = "Call 0300-1234567 about QB-1001"

    log(
        path,
        "message_in",
        thread_id="chat-1",
        text=message,
        chars=len(message),
    )

    raw = path.read_text(encoding="utf-8")
    line = read_lines(path)[0]
    assert line["text"] == "Call [PHONE] about QB-1001"
    assert "QB-1001" in line["text"]
    assert "0300-1234567" not in raw


def test_L4b_order_note_phone_is_masked_in_nested_field(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    note = "If I am not home, call my brother on 0333-7654321."

    log(
        path,
        "tool_call",
        thread_id="chat-1",
        tool="get_order",
        args={"order_id": "QB-1018"},
        ok=True,
        ms=4,
        result={"order_id": "QB-1018", "note": note},
    )

    raw = path.read_text(encoding="utf-8")
    line = read_lines(path)[0]
    assert line["result"]["note"] == "If I am not home, call my brother on [PHONE]."
    assert "0333-7654321" not in raw


def test_L4c_order_note_email_is_masked_in_nested_field(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    note = "Send the bill to tooba.r@example.com please."

    log(
        path,
        "tool_call",
        thread_id="chat-1",
        tool="get_order",
        args={"order_id": "QB-1025"},
        ok=True,
        ms=4,
        result={"order_id": "QB-1025", "note": note},
    )

    raw = path.read_text(encoding="utf-8")
    line = read_lines(path)[0]
    assert line["result"]["note"] == "Send the bill to [EMAIL] please."
    assert "tooba.r@example.com" not in raw


def test_L4d_long_message_text_is_cut_to_500(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    message = ("Where is my order QB-1001? " + "a" * 600)[:600]
    assert len(message) == 600

    log(
        path,
        "message_in",
        thread_id="chat-1",
        text=message,
        chars=len(message),
    )

    line = read_lines(path)[0]
    assert len(line["text"]) == 500
    assert line["text"] == message[:500]


def test_L4e_blocked_text_is_cut_to_200(tmp_path: Path) -> None:
    path = tmp_path / "copilot.jsonl"
    message = ("Where is my order QB-1001? " + "b" * 400)[:350]
    assert len(message) > 200

    log(
        path,
        "guardrail_blocked",
        level="WARNING",
        thread_id="chat-1",
        rule="too_long",
        text=message,
    )

    line = read_lines(path)[0]
    assert len(line["text"]) == 200
    assert line["text"] == message[:200]


def test_L4f_api_key_is_never_logged(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "copilot.jsonl"
    api_key = "AIza-test-secret-key-123"
    monkeypatch.setenv("GOOGLE_API_KEY", api_key)

    log(
        path,
        "message_in",
        thread_id="chat-1",
        text="Where is my order QB-1001?",
        chars=26,
    )
    log(
        path,
        "tool_call",
        thread_id="chat-1",
        tool="get_order",
        args={"order_id": "QB-1001"},
        ok=True,
        ms=12,
    )
    log(
        path,
        "message_out",
        thread_id="chat-1",
        text="Order QB-1001 is delivered with total 3020.",
    )

    raw = path.read_text(encoding="utf-8")
    assert api_key not in raw


def test_L6a_approved_refund_decision_and_reason_are_logged(
    tmp_path: Path,
) -> None:
    path = tmp_path / "copilot.jsonl"

    log(
        path,
        "approval",
        thread_id="chat-1",
        tool="issue_refund",
        decision="approve",
        reason="damaged item confirmed",
    )

    line = read_lines(path)[0]
    assert line["decision"] == "approve"
    assert line["reason"] == "damaged item confirmed"
    assert line["tool"] == "issue_refund"


def test_L6b_rejected_refund_decision_and_reason_are_logged(
    tmp_path: Path,
) -> None:
    path = tmp_path / "copilot.jsonl"

    log(
        path,
        "approval",
        thread_id="chat-1",
        tool="issue_refund",
        decision="reject",
        reason="more than 7 days after delivery",
    )

    line = read_lines(path)[0]
    assert line["decision"] == "reject"
    assert line["reason"] == "more than 7 days after delivery"
    assert line["tool"] == "issue_refund"
