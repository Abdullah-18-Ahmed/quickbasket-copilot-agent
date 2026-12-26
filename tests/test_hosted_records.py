"""Customer API and staff desk checks against isolated Postgres records."""

from __future__ import annotations

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg import connect, sql
from psycopg.errors import RaiseException

from copilot import api, cli, config
from copilot.hosted_migrations import apply_schema
from copilot.postgres import PostgresRecords
from copilot.store import PostgresStore
from copilot.tickets import PostgresTicketDesk, approve_refund_ticket
from tests.fakes import FakeChatModel
from tests.test_ticket_flows import TODAY, _chat, _login, _refund_call, _search, _triage


def test_hosted_records_require_explicit_storage_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUICKBASKET_STORAGE", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/quickbasket")
    assert config.hosted_database_url() is None

    monkeypatch.setenv("QUICKBASKET_STORAGE", "postgres")
    assert config.hosted_database_url() == "postgresql://example.invalid/quickbasket"
    monkeypatch.delenv("DATABASE_URL")
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        config.hosted_database_url()


@pytest.fixture
def postgres_records(monkeypatch: pytest.MonkeyPatch) -> Iterator[PostgresRecords]:
    dsn = os.getenv("QUICKBASKET_TEST_POSTGRES_URL", "")
    if not dsn:
        pytest.skip("Set QUICKBASKET_TEST_POSTGRES_URL to run the Postgres integration check.")

    schema = f"quickbasket_test_{uuid4().hex}"
    postgres = PostgresRecords(dsn, schema=schema)
    with connect(dsn, sslmode="require", connect_timeout=10, autocommit=True) as setup:
        apply_schema(setup, schema=schema)
        try:
            monkeypatch.setenv("QUICKBASKET_STORAGE", "postgres")
            monkeypatch.setenv("DATABASE_URL", dsn)
            monkeypatch.setenv("STORE_TODAY", TODAY)
            yield postgres
        finally:
            setup.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_hosted_customer_refunds_and_concurrent_staff_approvals(
    postgres_records: PostgresRecords, monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    def test_database(dsn: str) -> PostgresRecords:
        assert dsn == postgres_records.dsn
        return postgres_records

    monkeypatch.setattr(api, "PostgresRecords", test_database)
    monkeypatch.setattr(cli, "PostgresRecords", test_database)
    monkeypatch.setattr(cli, "_default_log_path", lambda: tmp_path / "staff.jsonl")
    model = FakeChatModel(
        [_refund_call("QB-1001", "F-102"), "I checked the milk refund.",
         _refund_call("QB-1002", "G-203"), "Our team will review the refund."],
        structured_responses=[_triage("The sugar is missing", category="refund")],
    )
    with TestClient(api.create_app(model=model, search=_search(), log_path=tmp_path / "customer.jsonl")) as client:
        small = _chat(client, _login(client), "The milk on QB-1001 was missing.")
        assert small["ticket"] is None
        token = _login(client, "C-102", "5678")
        large = _chat(client, token, "The sugar on QB-1002 was missing.")
        ticket_id = large["ticket"]["ticket_id"]
        assert large["ticket"]["status"] == "open"
        assert [item["amount"] for item in PostgresStore(postgres_records).list_refunds()] == [520]

        desk = PostgresTicketDesk(postgres_records)
        repeated = desk.create("C-102", "asked_for_human", "Please check", order_id="QB-1002")
        assert repeated["ticket_id"] == ticket_id
        assert repeated["existing"] is True
        assert desk.get(ticket_id)["internal_note"] == "Please check"

        ready = Barrier(2)

        def approve() -> int:
            ready.wait(timeout=10)
            return cli.main(["staff", "approve", ticket_id])

        with ThreadPoolExecutor(max_workers=2) as workers:
            approvals = [workers.submit(approve) for _ in range(2)]
            assert sorted(approval.result(timeout=30) for approval in approvals) == [0, 1]

        assert "RF-0002: Rs 1020" in capsys.readouterr().out
        assert [item["amount"] for item in PostgresStore(postgres_records).list_refunds()] == [520, 1020]
        assert desk.get(ticket_id)["status"] == "resolved"
        tickets = client.get("/api/tickets", headers={"Authorization": f"Bearer {token}"}).json()
        assert tickets["tickets"][0]["status"] == "resolved"


def test_hosted_approval_rolls_back_if_ticket_cannot_resolve(postgres_records: PostgresRecords) -> None:
    desk = PostgresTicketDesk(postgres_records)
    store = PostgresStore(postgres_records)
    ticket = desk.create(
        "C-102", "refund_review", "Missing sugar", order_id="QB-1002",
        refund={"sku": "G-203", "amount": 1020, "refund_reason": "missing"},
    )
    with postgres_records.transaction() as db:
        db.execute("""CREATE FUNCTION reject_resolution() RETURNS trigger LANGUAGE plpgsql AS $$
                       BEGIN RAISE EXCEPTION 'Test approval failure'; END; $$""")
        db.execute("""CREATE TRIGGER test_reject_resolution BEFORE UPDATE ON customer_tickets
                      FOR EACH ROW EXECUTE FUNCTION reject_resolution()""")

    with pytest.raises(RaiseException, match="Test approval failure"):
        approve_refund_ticket(desk, store, ticket["ticket_id"])
    assert store.list_refunds() == []
    assert desk.get(ticket["ticket_id"])["status"] == "open"
