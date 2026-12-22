"""Persistent customer tickets and staff refund decisions."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path
from threading import RLock
from typing import Any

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


def _ticket(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    result["ticket_id"] = f"T-{result.pop('id'):04d}"
    refund = {key: result.pop(key) for key in ("sku", "amount", "refund_reason")}
    if refund["sku"] is not None:
        result["refund"] = refund
    return result


class TicketDesk:
    def __init__(self, db_path: str | Path = ":memory:") -> None:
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
    def _write(self) -> Iterator[sqlite3.Connection]:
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
            existing = db.execute(
                f"""SELECT id, status, sku, priority FROM customer_tickets
                    WHERE customer_id = ? AND {_ACTIVE}
                    AND (order_id = ? OR (? IS NULL AND order_id IS NULL AND reason = ?))""",
                (customer_id, order_id, order_id, reason),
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
            cursor = db.execute(
                """INSERT INTO customer_tickets
                   (customer_id, order_id, category, priority, reason, summary, chat_summary,
                    sku, amount, refund_reason) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (customer_id, order_id, category, priority, reason, summary,
                 mask_pii(chat_summary)[:500], sku, amount, refund_reason),
            )
            return {"ok": True, "ticket_id": f"T-{cursor.lastrowid:04d}", "status": "open", "existing": False}

    def get(self, ticket_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM customer_tickets WHERE id = ?", (_id(ticket_id),)
            ).fetchone()
        return _ticket(row) if row is not None else None

    def for_customer(self, customer_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """SELECT id, status, summary, order_id, staff_reply
                   FROM customer_tickets WHERE customer_id = ? ORDER BY id""",
                (customer_id,),
            ).fetchall()
        return [{"ticket_id": f"T-{number:04d}", "status": status, "summary": summary,
                 "order_id": order_id, "staff_reply": reply}
                for number, status, summary, order_id, reply in rows]

    def open_tickets(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                f"""SELECT * FROM customer_tickets WHERE {_ACTIVE}
                    ORDER BY (priority = 'urgent') DESC, created_at, id"""
            ).fetchall()
        return [_ticket(row) for row in rows]

    def set_status(self, ticket_id: str, status: str) -> dict[str, Any]:
        with self._write() as db:
            ticket = self.get(ticket_id)
            if ticket is None:
                return _error("Ticket not found.")
            if status not in MOVES[ticket["status"]]:
                return _error("That status change is not allowed.")
            try:
                db.execute(
                    f"UPDATE customer_tickets SET status = ?, updated_at = {_NOW} WHERE id = ?",
                    (status, _id(ticket_id)),
                )
            except sqlite3.IntegrityError:
                return _error("An active ticket already exists for this customer and order or reason.")
        return {"ok": True}

    def reply(self, ticket_id: str, text: str) -> dict[str, Any]:
        with self._write() as db:
            ticket = self.get(ticket_id)
            if ticket is None:
                return _error("Ticket not found.")
            if ticket["status"] not in ("open", "in_progress", "waiting_on_customer"):
                return _error("Reopen the ticket before replying.")
            db.execute(
                f"""UPDATE customer_tickets SET staff_reply = ?, status = 'waiting_on_customer',
                    updated_at = {_NOW} WHERE id = ?""",
                (mask_pii(text), _id(ticket_id)),
            )
        return {"ok": True}

    @staticmethod
    def _append_note(db: sqlite3.Connection, number: int | None, text: str) -> None:
        db.execute(
            f"""UPDATE customer_tickets
                SET internal_note = CASE WHEN internal_note = '' THEN ? ELSE internal_note || char(10) || ? END,
                    updated_at = {_NOW} WHERE id = ?""",
            (mask_pii(text), mask_pii(text), number),
        )

    def add_note(self, ticket_id: str, text: str) -> None:
        with self._write() as db:
            self._append_note(db, _id(ticket_id), text)


def approve_refund_ticket(desk: TicketDesk, store: Store, ticket_id: str) -> dict[str, Any]:
    with desk._write() as db:
        ticket = desk.get(ticket_id)
        if not ticket or "refund" not in ticket or "resolved" not in MOVES[ticket["status"]]:
            return _error("No pending refund on this ticket.")
        refund = ticket["refund"]
        shared_file = desk._database_path is not None and desk._database_path == store._database_path
        with store._using_refund_connection(db) if shared_file else nullcontext():
            paid = store.issue_refund(ticket["order_id"], refund["sku"], refund["refund_reason"])
        if not paid["ok"]:
            return paid
        db.execute(
            f"UPDATE customer_tickets SET status = 'resolved', updated_at = {_NOW} WHERE id = ?",
            (_id(ticket_id),),
        )
        return paid


def reject_refund_ticket(desk: TicketDesk, ticket_id: str, reason: str) -> dict[str, Any]:
    if not reason.strip():
        return _error("A rejection reason is required.")
    with desk._write() as db:
        ticket = desk.get(ticket_id)
        if not ticket or "refund" not in ticket or "resolved" not in MOVES[ticket["status"]]:
            return _error("No pending refund on this ticket.")
        db.execute(
            f"""UPDATE customer_tickets SET status = 'resolved', staff_reply = ?,
                updated_at = {_NOW} WHERE id = ?""",
            (mask_pii(reason), _id(ticket_id)),
        )
    return {"ok": True}
