"""Short Postgres transactions for the hosted record stores."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from psycopg import Connection, Cursor, connect, sql


class PostgresTransaction:
    def __init__(self, connection: Connection[tuple[Any, ...]]) -> None:
        self._connection = connection

    def execute(self, statement: str, parameters: tuple[Any, ...] = ()) -> Cursor[tuple[Any, ...]]:
        # The record stores use only fixed SQL with SQLite-style bind markers.
        return self._connection.execute(statement.replace("?", "%s"), parameters)

    def lock_counter(self, kind: str) -> None:
        row = self.execute(
            "SELECT last_id FROM record_counters WHERE kind = ? FOR UPDATE", (kind,)
        ).fetchone()
        if row is None:
            raise RuntimeError("QuickBasket record counter is missing.")

    def next_id(self, kind: str) -> int:
        row = self.execute(
            "UPDATE record_counters SET last_id = last_id + 1 WHERE kind = ? RETURNING last_id",
            (kind,),
        ).fetchone()
        if row is None:
            raise RuntimeError("QuickBasket record counter is missing.")
        return int(row[0])


@dataclass(frozen=True, repr=False)
class PostgresRecords:
    dsn: str
    schema: str = "quickbasket"

    @contextmanager
    def transaction(self) -> Iterator[PostgresTransaction]:
        with connect(self.dsn, sslmode="require", connect_timeout=10, prepare_threshold=None) as connection:
            connection.execute(sql.SQL("SET LOCAL search_path TO {}, pg_catalog").format(sql.Identifier(self.schema)))
            yield PostgresTransaction(connection)
