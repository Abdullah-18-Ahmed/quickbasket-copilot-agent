from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from copilot.safety import mask_pii

MAX_TEXT_CHARS = 500
MAX_BLOCKED_TEXT_CHARS = 200


def _mask_value(value: Any) -> Any:
    if isinstance(value, str):
        return mask_pii(value)
    if isinstance(value, dict):
        return {
            _mask_value(key): _mask_value(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_mask_value(item) for item in value]
    return value


def log_event(
    path: str | Path,
    event: str,
    level: str = "INFO",
    **fields: Any,
) -> dict[str, Any]:
    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    record: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "level": level,
        "event": event,
    }
    for key, value in fields.items():
        masked = _mask_value(value)
        if key == "text" and isinstance(masked, str):
            limit = (
                MAX_BLOCKED_TEXT_CHARS
                if event == "guardrail_blocked"
                else MAX_TEXT_CHARS
            )
            masked = masked[:limit]
        record[key] = masked

    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def _empty_summary() -> dict[str, int]:
    return {
        "messages_in": 0,
        "messages_out": 0,
        "tool_calls": 0,
        "tool_errors": 0,
        "blocked": 0,
        "refunds_approved": 0,
        "refunds_rejected": 0,
        "errors": 0,
    }


def summarize_logs(path: str | Path) -> dict[str, int]:
    summary = _empty_summary()
    log_path = Path(path)
    if not log_path.exists():
        return summary

    with log_path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                line = json.loads(raw_line)
            except json.JSONDecodeError:
                continue
            if not isinstance(line, dict):
                continue

            event = line.get("event")
            if event == "message_in":
                summary["messages_in"] += 1
            elif event == "message_out":
                summary["messages_out"] += 1
            elif event == "tool_call":
                summary["tool_calls"] += 1
                if line.get("ok") is False:
                    summary["tool_errors"] += 1
            elif event in {"guardrail_blocked", "prompt_leak_blocked"}:
                summary["blocked"] += 1
            elif event == "approval" and line.get("tool") == "issue_refund":
                decision = line.get("decision")
                if decision in {"approve", "auto"}:
                    summary["refunds_approved"] += 1
                elif decision == "reject":
                    summary["refunds_rejected"] += 1

            if line.get("level") == "ERROR":
                summary["errors"] += 1

    return summary
