from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from copilot.postgres import PostgresRecords
from copilot.safety import mask_pii

MAX_TEXT_CHARS = 500
MAX_BLOCKED_TEXT_CHARS = 200


def _mask_value(value: Any, redact: Callable[[str], str]) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {
            _mask_value(key, redact): _mask_value(item, redact)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_mask_value(item, redact) for item in value]
    return value


class PostgresAuditLog:
    def __init__(self, postgres: PostgresRecords, secrets: tuple[str, ...], internal_reference: str) -> None:
        self._postgres = postgres
        self._secrets = secrets
        self._internal_reference = re.compile(re.escape(internal_reference), re.IGNORECASE)

    def redact_text(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "[REDACTED]")
        return mask_pii(self._internal_reference.sub("[REDACTED]", text).replace("\x00", ""))

    def append(self, record: dict[str, Any]) -> None:
        with self._postgres.transaction() as db:
            db.execute("INSERT INTO audit_events (record) VALUES (?)", (Jsonb(record),))

    def records(self, limit: int | None = None) -> list[dict[str, Any]]:
        with self._postgres.transaction() as db:
            if limit is None:
                rows = db.execute("SELECT record FROM audit_events ORDER BY id").fetchall()
            else:
                rows = db.execute("SELECT record FROM audit_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
                rows.reverse()
        return [row[0] for row in rows]


LogTarget = str | Path | PostgresAuditLog


def log_event(
    path: LogTarget,
    event: str,
    level: str = "INFO",
    **fields: Any,
) -> dict[str, Any]:
    redact = path.redact_text if isinstance(path, PostgresAuditLog) else mask_pii
    record: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "level": level,
        "event": event,
    }
    for key, value in fields.items():
        masked = _mask_value(value, redact)
        if key == "text" and isinstance(masked, str):
            limit = (
                MAX_BLOCKED_TEXT_CHARS
                if event == "guardrail_blocked"
                else MAX_TEXT_CHARS
            )
            masked = masked[:limit]
        record[key] = masked

    if isinstance(path, PostgresAuditLog):
        path.append(record)
    else:
        log_path = Path(path)
        log_path.parent.mkdir(parents=True, exist_ok=True)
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


def _records(path: LogTarget) -> Iterator[dict[str, Any]]:
    if isinstance(path, PostgresAuditLog):
        yield from path.records()
        return
    log_path = Path(path)
    if not log_path.exists():
        return

    with log_path.open("r", encoding="utf-8") as handle:
        for raw_line in handle:
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                line = json.loads(raw_line)
            except json.JSONDecodeError:
                continue
            if isinstance(line, dict):
                yield line


def summarize_logs(path: LogTarget) -> dict[str, int]:
    summary = _empty_summary()
    for line in _records(path):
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
