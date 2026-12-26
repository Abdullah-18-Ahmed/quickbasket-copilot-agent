"""Persistent customer tickets and staff refund decisions."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any

from psycopg.errors import UniqueViolation

from copilot.postgres import PostgresRecords, PostgresTransaction
from copilot.safety import mask_pii
from copilot.store import Store, normalize_order_id
from copilot.triage import LEGAL_WORDS, SAFETY_WORDS, _matches_any

REASONS = {
    "not_found": "normal",
    "asked_for_human": "normal",
    "refund_review": "high",
    "safety": "urgent",
    "legal": "high",
    "chat_flagged": "high",
    "tool_error": "normal",
}
STATUSES = ("open", "in_progress", "waiting_on_customer", "resolved", "closed")
MOVES = {
    "open": ("in_progress", "waiting_on_customer", "resolved"),
    "in_progress": ("waiting_on_customer", "resolved"),
    "waiting_on_customer": ("in_progress", "resolved"),
    "resolved": ("closed", "in_progress"),
    "closed": (),
}
_PRIORITIES = ("low", "normal", "high", "urgent")
_CATEGORIES = ("order_status", "refund", "delivery_problem", "product_question", "complaint", "other")
_HUMAN_PHRASES = (
    "human", "real person", "talk to someone", "talk to a person",
    "customer care", "manager", "agent se baat", "insaan se baat",
    "kisi se baat", "banday se baat",
)
_ACTIVE = "status IN ('open', 'in_progress', 'waiting_on_customer')"
_NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
_TICKET_FIELDS = (
    "id", "customer_id", "order_id", "category", "priority", "status", "reason",
    "summary", "chat_summary", "created_at", "updated_at", "staff_reply", "internal_note",
    "sku", "amount", "refund_reason",
)
_TICKET_COLUMNS = ", ".join(_TICKET_FIELDS)
_RecordConnection = sqlite3.Connection | PostgresTransaction


def detect_handover(text: str) -> str | None:
    if _matches_any(text, SAFETY_WORDS):
        return "safety"
    if _matches_any(text, LEGAL_WORDS):
        return "legal"
    return "asked_for_human" if _matches_any(text, _HUMAN_PHRASES) else None


def _error(message: str) -> dict[str, Any]:
    return {"ok": False, "error": message}


def _id(ticket_id: str) -> int | None:
    match = re.fullmatch(r"T-([0-9]{4,})", ticket_id)
    return int(match[1]) if match else None


def _timestamp(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _ticket(row: sqlite3.Row | tuple[Any, ...]) -> dict[str, Any]:
    result = dict(zip(_TICKET_FIELDS, row, strict=True))
    result["ticket_id"] = f"T-{result.pop('id'):04d}"
    for name in ("created_at", "updated_at"):
        if isinstance(result[name], datetime):
            result[name] = _timestamp(result[name])
    refund = {key: result.pop(key) for key in ("sku", "amount", "refund_reason")}
    if refund["sku"] is not None:
        result["refund"] = refund
    return result


class TicketDesk:
    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._postgres: PostgresRecords | None = None
        self._database_path = None if str(db_path) == ":memory:" else Path(db_path).resolve()
        if self._database_path is not None:
            self._database_path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(
            str(self._database_path or ":memory:"), check_same_thread=False
        )
        self._connection.row_factory = sqlite3.Row
        self._lock = RLock()
        self._connection.execute(f"""
            CREATE TABLE IF NOT EXISTS customer_tickets (
                id INTEGER PRIMARY KEY, customer_id TEXT NOT NULL, order_id TEXT,
                category TEXT NOT NULL, priority TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open',
                reason TEXT NOT NULL, summary TEXT NOT NULL, chat_summary TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT ({_NOW}),
                updated_at TEXT NOT NULL DEFAULT ({_NOW}),
                staff_reply TEXT NOT NULL DEFAULT '', internal_note TEXT NOT NULL DEFAULT '',
                sku TEXT, amount INTEGER, refund_reason TEXT
            )
        """)
        self._connection.executescript(f"""
            CREATE UNIQUE INDEX IF NOT EXISTS customer_active_order
            ON customer_tickets(customer_id, order_id)
            WHERE order_id IS NOT NULL AND {_ACTIVE};
            CREATE UNIQUE INDEX IF NOT EXISTS customer_active_reason
            ON customer_tickets(customer_id, reason)
            WHERE order_id IS NULL AND {_ACTIVE};
        """)

    @contextmanager
    def _read(self) -> Iterator[_RecordConnection]:
        if self._postgres is not None:
            with self._postgres.transaction() as db:
                yield db
            return
        with self._lock:
            yield self._connection

    @contextmanager
    def _write(self) -> Iterator[_RecordConnection]:
        if self._postgres is not None:
            with self._postgres.transaction() as db:
                db.lock_counter("customer_ticket")
                yield db
            return
        with self._lock, self._connection:
            self._connection.execute("BEGIN IMMEDIATE")
            yield self._connection

    def create(
        self, customer_id: str, reason: str, summary: str, category: str = "other",
        priority: str | None = None, order_id: str | None = None, chat_summary: str = "",
        refund: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if reason not in REASONS:
            return _error("Unknown ticket reason.")
        if category not in _CATEGORIES:
            return _error("Unknown ticket category.")
        if priority is not None and priority not in _PRIORITIES:
            return _error("Unknown ticket priority.")
        if not isinstance(summary, str) or not 1 <= len(summary.strip()) <= 200:
            return _error("Summary must be between 1 and 200 characters.")
        if order_id is not None:
            order_id = normalize_order_id(order_id)
            if order_id is None:
                return _error("Order not found.")
        sku = amount = refund_reason = None
        if reason == "refund_review" or refund is not None:
            if reason != "refund_review" or order_id is None or refund is None:
                return _error("A refund review needs an order and refund details.")
            sku, amount, refund_reason = (refund.get(key) for key in ("sku", "amount", "refund_reason"))
            if (not isinstance(sku, str) or not sku.strip() or type(amount) is not int or amount <= 0
                    or not isinstance(refund_reason, str) or not refund_reason.strip()):
                return _error("Invalid refund details.")
        priority = max((REASONS[reason], priority or "low"), key=_PRIORITIES.index)
        summary = mask_pii(summary.strip())[:200]
        with self._write() as db:
            if order_id is None:
                match = "order_id IS NULL AND reason = ?"
                args = (customer_id, reason)
            else:
                match = "order_id = ?"
                args = (customer_id, order_id)
            existing = db.execute(
                f"""SELECT id, status, sku, priority FROM customer_tickets
                    WHERE customer_id = ? AND {_ACTIVE} AND {match}""",
                args,
            ).fetchone()
            if existing is not None:
                number, status, pending_sku, old_priority = existing
                priority = max((priority, old_priority), key=_PRIORITIES.index)
                note = summary
                if sku is not None:
                    note = f"{summary} — Refund review for {sku}, Rs {amount} ({refund_reason})."
                self._append_note(db, number, note)
                db.execute("UPDATE customer_tickets SET priority = ? WHERE id = ?", (priority, number))
                if sku is not None and pending_sku is None:
                    db.execute(
                        """UPDATE customer_tickets SET reason = ?, category = ?, sku = ?,
                           amount = ?, refund_reason = ? WHERE id = ?""",
                        (reason, category, sku, amount, refund_reason, number),
                    )
                return {"ok": True, "ticket_id": f"T-{number:04d}", "status": status, "existing": True}
            columns = "customer_id, order_id, category, priority, reason, summary, chat_summary, sku, amount, refund_reason"
            values = (
                customer_id, order_id, category, priority, reason, summary,
                mask_pii(chat_summary)[:500], sku, amount, refund_reason,
            )
            if isinstance(db, PostgresTransaction):
                number = db.next_id("customer_ticket")
                columns = "id, " + columns
                values = (number, *values)
            markers = ", ".join("?" for _ in values)
            cursor = db.execute(f"INSERT INTO customer_tickets ({columns}) VALUES ({markers})", values)
            if isinstance(cursor, sqlite3.Cursor):
                number = cursor.lastrowid
            return {"ok": True, "ticket_id": f"T-{number:04d}", "status": "open", "existing": False}

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        with self._read() as db:
            return self._get(db, ticket_id)

    @staticmethod
    def _get(db: _RecordConnection, ticket_id: str) -> dict[str, Any] | None:
        row = db.execute(
            f"SELECT {_TICKET_COLUMNS} FROM customer_tickets WHERE id = ?", (_id(ticket_id),)
        ).fetchone()
        return _ticket(row) if row is not None else None

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        with self._read() as db:
            rows = db.execute(
                """SELECT id, status, summary, order_id, staff_reply
                   FROM customer_tickets WHERE customer_id = ? ORDER BY id""",
                (customer_id,),
            ).fetchall()
        return [{"ticket_id": f"T-{number:04d}", "status": status, "summary": summary,
                 "order_id": order_id, "staff_reply": reply}
                for number, status, summary, order_id, reply in rows]

    def open_tickets(self) -> list[dict[str, Any]]:
        with self._read() as db:
            rows = db.execute(
                f"""SELECT {_TICKET_COLUMNS} FROM customer_tickets WHERE {_ACTIVE}
                    ORDER BY (priority = 'urgent') DESC, created_at, id"""
            ).fetchall()
        return [_ticket(row) for row in rows]

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        try:
            with self._write() as db:
                ticket = self._get(db, ticket_id)
                if ticket is None:
                    return _error("Ticket not found.")
                if status not in MOVES[ticket["status"]]:
                    return _error("That status change is not allowed.")
                db.execute(
                    "UPDATE customer_tickets SET status = ?, updated_at = ? WHERE id = ?",
                    (status, _timestamp(datetime.now(UTC)), _id(ticket_id)),
                )
        except (sqlite3.IntegrityError, UniqueViolation):
            return _error("An active ticket already exists for this customer and order or reason.")
        return {"ok": True}

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        with self._write() as db:
            ticket = self._get(db, ticket_id)
            if ticket is None:
                return _error("Ticket not found.")
            if ticket["status"] not in ("open", "in_progress", "waiting_on_customer"):
                return _error("Reopen the ticket before replying.")
            db.execute(
                """UPDATE customer_tickets SET staff_reply = ?, status = 'waiting_on_customer',
                    updated_at = ? WHERE id = ?""",
                (mask_pii(text), _timestamp(datetime.now(UTC)), _id(ticket_id)),
            )
        return {"ok": True}

    @staticmethod
    def _append_note(db: _RecordConnection, number: int | None, text: str) -> None:
        masked = mask_pii(text)
        db.execute(
            """UPDATE customer_tickets
                SET internal_note = CASE WHEN internal_note = '' THEN ? ELSE internal_note || ? || ? END,
                    updated_at = ? WHERE id = ?""",
            (masked, "\n", masked, _timestamp(datetime.now(UTC)), number),
        )

    def add_note(self, ticket_id: str, text: str) -> None:
        with self._write() as db:
            self._append_note(db, _id(ticket_id), text)


class PostgresTicketDesk(TicketDesk):
    def __init__(self, postgres: PostgresRecords) -> None:
        self._postgres = postgres
        self._database_path = None


def approve_refund_ticket(desk: TicketDesk, store: Store, ticket_id: str) -> dict[str, Any]:
    if desk._postgres != store._postgres:
        return _error("The ticket and refund stores must share the same Postgres database.")
    with desk._write() as db:
        ticket = desk._get(db, ticket_id)
        if not ticket or "refund" not in ticket or "resolved" not in MOVES[ticket["status"]]:
            return _error("No pending refund on this ticket.")
        refund = ticket["refund"]
        shared_file = desk._database_path is not None and desk._database_path == store._database_path
        with store._using_refund_connection(db) if shared_file or desk._postgres is not None else nullcontext():
            paid = store.issue_refund(ticket["order_id"], refund["sku"], refund["refund_reason"])
        if not paid["ok"]:
            return paid
        db.execute(
            "UPDATE customer_tickets SET status = 'resolved', updated_at = ? WHERE id = ?",
            (_timestamp(datetime.now(UTC)), _id(ticket_id)),
        )
        return paid


def reject_refund_ticket(desk: TicketDesk, ticket_id: str, reason: str) -> dict[str, Any]:
    if not reason.strip():
        return _error("A rejection reason is required.")
    with desk._write() as db:
        ticket = desk._get(db, ticket_id)
        if not ticket or "refund" not in ticket or "resolved" not in MOVES[ticket["status"]]:
            return _error("No pending refund on this ticket.")
        db.execute(
            """UPDATE customer_tickets SET status = 'resolved', staff_reply = ?,
                updated_at = ? WHERE id = ?""",
            (mask_pii(reason), _timestamp(datetime.now(UTC)), _id(ticket_id)),
        )
    return {"ok": True}
