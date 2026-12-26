"""Copy the local SQLite tickets and refunds to the hosted Postgres schema."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from psycopg import Error

from copilot.config import postgres_migration_url, ticket_db_path
from copilot.postgres import PostgresRecords
from copilot.tickets import _TICKET_FIELDS

# Keep the lock order used by refund approval (ticket before refund).
_TABLES = (
    ("customer_tickets", "customer_ticket", _TICKET_FIELDS),
    ("refunds", "refund", ("id", "order_id", "sku", "reason", "amount")),
    ("staff_tickets", "staff_ticket", ("id", "summary", "category", "priority", "order_id")),
)


@dataclass(frozen=True)
class ImportCount:
    source: int
    inserted: int
    hosted: int


def _ticket_row(row: tuple[Any, ...]) -> tuple[Any, ...]:
    fields = list(row)
    for field in ("created_at", "updated_at"):
        column = _TICKET_FIELDS.index(field)
        timestamp = datetime.fromisoformat(fields[column])
        if timestamp.tzinfo is None:
            raise RuntimeError("A SQLite ticket timestamp is missing its time zone.")
        fields[column] = timestamp
    return tuple(fields)


def _snapshot(path: Path) -> dict[str, list[tuple[Any, ...]]]:
    records: dict[str, list[tuple[Any, ...]]] = {}
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as source:
        source.execute("BEGIN")
        tables = {name for (name,) in source.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if tables.isdisjoint(table for table, _, _ in _TABLES):
            raise RuntimeError("The SQLite file contains no QuickBasket record tables.")
        for table, _, fields in _TABLES:
            columns = ", ".join(fields)
            rows = source.execute(f"SELECT {columns} FROM {table} ORDER BY id").fetchall() if table in tables else []
            records[table] = [_ticket_row(row) for row in rows] if table == "customer_tickets" else rows
    return records


def import_sqlite(path: Path, postgres: PostgresRecords) -> dict[str, ImportCount]:
    """Import and verify the snapshot in one transaction, including ID allocation."""
    snapshot = _snapshot(path)
    counts: dict[str, ImportCount] = {}
    with postgres.transaction() as target:
        for _, kind, _ in _TABLES:
            target.lock_counter(kind)
        for table, kind, fields in _TABLES:
            columns = ", ".join(fields)
            markers = ", ".join("?" for _ in fields)
            rows = snapshot[table]
            inserted = 0
            for row in rows:
                inserted += target.execute(
                    f"INSERT INTO {table} ({columns}) VALUES ({markers}) ON CONFLICT (id) DO NOTHING", row,
                ).rowcount
                saved = target.execute(f"SELECT {columns} FROM {table} WHERE id = ?", (row[0],)).fetchone()
                if saved != row:
                    raise RuntimeError(f"SQLite and Postgres disagree on {table} ID {row[0]}. Import rolled back.")
            last_id = rows[-1][0] if rows else 0
            target.execute(
                "UPDATE record_counters SET last_id = GREATEST(last_id, ?) WHERE kind = ?", (last_id, kind),
            )
            hosted = target.execute(f"SELECT COUNT(*) FROM {table}").fetchall()[0][0]
            counts[table] = ImportCount(source=len(rows), inserted=inserted, hosted=hosted)
    return counts


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        counts = import_sqlite(Path(ticket_db_path()), PostgresRecords(postgres_migration_url()))
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    except (Error, sqlite3.Error, ValueError, TypeError) as error:
        print(f"QuickBasket SQLite import failed ({type(error).__name__}).", file=sys.stderr)
        return 1
    for table, count in counts.items():
        print(f"{table}: {count.source} verified, {count.inserted} inserted, {count.hosted} hosted total")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
