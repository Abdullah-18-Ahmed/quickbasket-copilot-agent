"""Checks for the opt-in Postgres schema migration."""

from __future__ import annotations

import os
from uuid import uuid4

import pytest
from psycopg import OperationalError, connect
from psycopg.errors import UniqueViolation

from copilot import hosted_migrations


def test_hosted_migration_requires_an_explicit_connection(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("DIRECT_DATABASE_URL", raising=False)

    assert hosted_migrations.main([]) == 1
    assert "Set DIRECT_DATABASE_URL" in capsys.readouterr().err


def test_hosted_migration_keeps_connection_errors_private(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    fake_dsn = "postgresql://test:fake-db-password@example.invalid/quickbasket"
    monkeypatch.setenv("DIRECT_DATABASE_URL", fake_dsn)

    def reject_connection(dsn: str, **options: object) -> None:
        assert dsn == fake_dsn
        assert options["sslmode"] == "require"
        raise OperationalError(fake_dsn)

    monkeypatch.setattr(hosted_migrations, "connect", reject_connection)

    assert hosted_migrations.main([]) == 1
    error = capsys.readouterr().err
    assert "OperationalError" in error
    assert fake_dsn not in error


def test_hosted_schema_reapplies_and_rejects_duplicate_records() -> None:
    dsn = os.getenv("QUICKBASKET_TEST_POSTGRES_URL", "")
    if not dsn:
        pytest.skip("Set QUICKBASKET_TEST_POSTGRES_URL to run the Postgres integration check.")

    customer = f"C-TEST-{uuid4().hex}"
    order = "QB-9999"
    sku = f"test-{uuid4().hex}"
    first_id = 9_223_372_036_854_775_700
    insert_refund = """
        INSERT INTO quickbasket.refunds (id, order_id, sku, reason, amount)
        VALUES (%s, %s, %s, 'missing', 520)
    """
    insert_ticket = """
        INSERT INTO quickbasket.customer_tickets
            (id, customer_id, order_id, category, priority, reason, summary, chat_summary)
        VALUES (%s, %s, %s, 'other', 'normal', 'asked_for_human', 'Test ticket', '')
    """
    with connect(dsn, sslmode="require", connect_timeout=10, autocommit=True) as connection:
        with connection.transaction(force_rollback=True):
            hosted_migrations.apply_schema(connection)
            connection.execute(insert_refund, (first_id, order, sku))
            connection.execute(insert_ticket, (first_id, customer, order))
            connection.execute(insert_ticket, (first_id + 1, customer, None))
            hosted_migrations.apply_schema(connection)

            for statement, values, constraint in (
                (insert_refund, (first_id + 1, order, sku.upper()), "refunds_one_per_line"),
                (insert_ticket, (first_id + 2, customer, order), "customer_active_order"),
                (insert_ticket, (first_id + 3, customer, None), "customer_active_reason"),
            ):
                with pytest.raises(UniqueViolation) as duplicate, connection.transaction():
                    connection.execute(statement, values)
                assert duplicate.value.diag.constraint_name == constraint

            connection.execute(
                "UPDATE quickbasket.customer_tickets SET status = 'resolved' WHERE id = %s",
                (first_id,),
            )
            connection.execute(insert_ticket, (first_id + 2, customer, order))
