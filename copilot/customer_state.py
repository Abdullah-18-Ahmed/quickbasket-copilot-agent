"""Shared customer sessions, rolling limits, and chat leases."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from hashlib import sha256
from uuid import uuid4

from copilot.postgres import PostgresRecords, PostgresTransaction

_WINDOW = timedelta(minutes=10)
_SESSION_LIFETIME = timedelta(hours=24)
# The hosted function ends before a lease can be acquired by a second invocation.
_CHAT_LEASE = timedelta(minutes=5)


class MessageLimit(Exception):
    """The customer has used their current message quota."""


class ChatBusy(Exception):
    """Another invocation is handling this chat."""


def _token_hash(token: str) -> bytes:
    return sha256(token.encode()).digest()


def _lock_limits(
    db: PostgresTransaction, customer_id: str,
) -> tuple[datetime, list[datetime], list[datetime], datetime | None]:
    db.execute(
        "INSERT INTO customer_limits (customer_id) VALUES (?) ON CONFLICT (customer_id) DO NOTHING",
        (customer_id,),
    )
    row = db.execute(
        """SELECT clock_timestamp(), message_times, failed_login_times, locked_until
           FROM customer_limits WHERE customer_id = ? FOR UPDATE""",
        (customer_id,),
    ).fetchone()
    if row is None:
        raise RuntimeError("QuickBasket customer limits row is missing.")
    now, messages, failures, locked_until = row
    return now, messages, failures, locked_until


class HostedCustomerState:
    def __init__(self, postgres: PostgresRecords) -> None:
        self._postgres = postgres

    def login(self, customer_id: str, valid: bool, token: str) -> int:
        with self._postgres.transaction() as db:
            now, _, failures, locked_until = _lock_limits(db, customer_id)
            if locked_until is not None and locked_until > now:
                return 429
            if not valid:
                recent = [timestamp for timestamp in failures if timestamp > now - _WINDOW]
                recent.append(now)
                lock = now + _WINDOW if len(recent) >= 5 else None
                db.execute(
                    "UPDATE customer_limits SET failed_login_times = ?, locked_until = ? WHERE customer_id = ?",
                    ([] if lock else recent, lock, customer_id),
                )
                return 401
            db.execute(
                "INSERT INTO customer_sessions (token_hash, customer_id, expires_at) VALUES (?, ?, ?)",
                (_token_hash(token), customer_id, now + _SESSION_LIFETIME),
            )
        return 200

    def owner(self, token: str) -> str | None:
        with self._postgres.transaction() as db:
            row = db.execute(
                "SELECT customer_id FROM customer_sessions WHERE token_hash = ? AND expires_at > CURRENT_TIMESTAMP",
                (_token_hash(token),),
            ).fetchone()
        return str(row[0]) if row else None

    def logout(self, token: str) -> None:
        with self._postgres.transaction() as db:
            db.execute("DELETE FROM customer_sessions WHERE token_hash = ?", (_token_hash(token),))

    @contextmanager
    def chat(self, customer_id: str, chat_id: str, max_messages: int) -> Iterator[None]:
        holder = uuid4()
        with self._postgres.transaction() as db:
            now, messages, _, _ = _lock_limits(db, customer_id)
            recent = [timestamp for timestamp in messages if timestamp > now - _WINDOW]
            if len(recent) >= max_messages:
                raise MessageLimit
            lease = db.execute(
                """INSERT INTO chat_leases (customer_id, chat_id, holder, expires_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT (customer_id, chat_id) DO UPDATE
                   SET holder = EXCLUDED.holder, expires_at = EXCLUDED.expires_at
                   WHERE chat_leases.expires_at <= ? RETURNING holder""",
                (customer_id, chat_id, holder, now + _CHAT_LEASE, now),
            ).fetchone()
            if lease is None:
                raise ChatBusy
            db.execute(
                "UPDATE customer_limits SET message_times = ? WHERE customer_id = ?",
                ([*recent, now], customer_id),
            )
        try:
            yield
        finally:
            with self._postgres.transaction() as db:
                db.execute(
                    "DELETE FROM chat_leases WHERE customer_id = ? AND chat_id = ? AND holder = ?",
                    (customer_id, chat_id, holder),
                )
