"""Apply the QuickBasket Postgres schema with the migration connection."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from psycopg import Connection, Error, connect

from copilot.config import postgres_migration_url


def apply_schema(connection: Connection[Any]) -> None:
    migration = Path(__file__).with_name("sql") / "001_hosted.sql"
    with connection.transaction():
        # Serialize initialization when two operators start the migration together.
        connection.execute("SELECT pg_advisory_xact_lock(81731, 1)")
        connection.execute(migration.read_text(encoding="utf-8"), prepare=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    try:
        dsn = postgres_migration_url()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1

    try:
        with connect(dsn, sslmode="require", connect_timeout=10, autocommit=True) as connection:
            apply_schema(connection)
    except Error as error:
        print(f"QuickBasket schema migration failed ({type(error).__name__}).", file=sys.stderr)
        return 1
    print("QuickBasket Postgres schema is ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
