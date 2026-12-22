"""Offline acceptance tests for the ticket desk, persistence, and staff CLI."""

from __future__ import annotations

import re
from pathlib import Path
from shutil import copytree
from typing import TYPE_CHECKING, Any

import pytest

from copilot.store import Store

if TYPE_CHECKING:
    from copilot.tickets import TicketDesk

DATA = Path(__file__).resolve().parents[1] / "data"


def _memory_desk() -> TicketDesk:
    from copilot.tickets import TicketDesk

    return TicketDesk()


@pytest.fixture
def staff_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    copytree(DATA, tmp_path / "data")
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "staff.db"
    monkeypatch.setenv("DB_PATH", str(path))
    monkeypatch.setenv("STORE_TODAY", "2026-12-21")
    return path


def _ticket(desk: TicketDesk, reason: str, summary: str, **fields: Any) -> str:
    result = desk.create("C-101", reason, summary, **fields)
    assert result["ok"] is True
    assert result["existing"] is False
    return result["ticket_id"]


def _refund_ticket(path: Path) -> str:
    from copilot.tickets import TicketDesk

    result = TicketDesk(path).create(
        "C-103", "refund_review", "Electric kettle not working",
        category="refund", order_id="QB-1003",
        refund={"sku": "E-401", "amount": 6500, "refund_reason": "not_working"},
    )
    assert result["ok"] is True
    return result["ticket_id"]


def test_T3a_status_moves_follow_rules_and_closed_is_final() -> None:
    desk = _memory_desk()
    ticket_id = _ticket(desk, "not_found", "Rider delayed more than three hours")
    assert desk.get(ticket_id)["status"] == "open"
    for status in ("in_progress", "waiting_on_customer", "resolved", "closed"):
        assert desk.set_status(ticket_id, status)["ok"] is True
        assert desk.get(ticket_id)["status"] == status

    refused = desk.set_status(ticket_id, "in_progress")
    assert refused["ok"] is False
    assert refused["error"]
    assert desk.get(ticket_id)["status"] == "closed"


def test_T5a_human_request_ignores_case_and_extra_spaces() -> None:
    from copilot.tickets import detect_handover

    assert detect_handover("AGENT   SE BAAT") == "asked_for_human"


def test_T7a_same_customer_and_order_reuses_active_ticket() -> None:
    desk = _memory_desk()
    ticket_id = _ticket(desk, "asked_for_human", "Milk arrived damaged", order_id="QB-1001")
    assert desk.set_status(ticket_id, "waiting_on_customer")["ok"] is True
    initial_note = desk.get(ticket_id)["internal_note"] or ""

    follow_up = "The milk carton was leaking when it arrived."
    repeated = desk.create("C-101", "not_found", follow_up, order_id="QB-1001")

    assert repeated == {
        "ok": True, "ticket_id": ticket_id, "status": "waiting_on_customer", "existing": True,
    }
    note = desk.get(ticket_id)["internal_note"]
    assert note.startswith(initial_note)
    assert note.count(follow_up) == 1
    assert [row["ticket_id"] for row in desk.for_customer("C-101")] == [ticket_id]


def test_T7b_same_customer_and_reason_reuses_ticket_without_order() -> None:
    desk = _memory_desk()
    ticket_id = _ticket(desk, "asked_for_human", "Can I talk to a person?")
    follow_up = "Please have customer care follow up."
    repeated = desk.create("C-101", "asked_for_human", follow_up)

    assert repeated == {"ok": True, "ticket_id": ticket_id, "status": "open", "existing": True}
    assert desk.get(ticket_id)["internal_note"].count(follow_up) == 1
    assert [row["ticket_id"] for row in desk.open_tickets()] == [ticket_id]


def test_T11a_staff_lists_urgent_first_then_oldest(
    staff_database: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    from copilot.cli import main
    from copilot.tickets import TicketDesk

    desk = TicketDesk(staff_database)
    oldest = _ticket(desk, "asked_for_human", "First delivery question", order_id="QB-1001")
    newer = _ticket(desk, "not_found", "Second delivery question")
    urgent = _ticket(desk, "safety", "Appliance gives an electric shock")

    assert main(["staff", "tickets"]) == 0
    output = capsys.readouterr().out
    assert output.index(urgent) < output.index(oldest) < output.index(newer)


def test_T11b_staff_views_details_and_reply_changes_status(
    staff_database: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    from copilot.cli import main
    from copilot.tickets import TicketDesk

    desk = TicketDesk(staff_database)
    ticket_id = _ticket(desk, "not_found", "Delivery delayed over three hours", order_id="QB-1001")
    desk.add_note(ticket_id, "Dispatch is checking the rider route.")

    assert main(["staff", "ticket", ticket_id]) == 0
    details = capsys.readouterr().out
    for value in (ticket_id, "C-101", "QB-1001", "Dispatch is checking the rider route."):
        assert value in details

    reply = "Your rider is on the way."
    assert main(["staff", "reply", ticket_id, reply]) == 0
    saved = TicketDesk(staff_database).get(ticket_id)
    assert saved["staff_reply"] == reply
    assert saved["status"] == "waiting_on_customer"


def test_T11c_staff_approval_pays_eligible_day_seven_refund(
    staff_database: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    from copilot.cli import main
    from copilot.tickets import TicketDesk

    ticket_id = _refund_ticket(staff_database)
    assert main(["staff", "approve", ticket_id]) == 0

    refunds = Store(DATA, today="2026-12-21", db_path=staff_database).list_refunds()
    assert len(refunds) == 1
    refund = refunds[0]
    assert re.fullmatch(r"RF-\d{4}", refund["refund_id"])
    assert refund["refund_id"] in capsys.readouterr().out
    assert (refund["order_id"], refund["sku"], refund["amount"]) == ("QB-1003", "E-401", 6500)
    assert TicketDesk(staff_database).get(ticket_id)["status"] == "resolved"


def test_T11d_staff_approval_refuses_expired_day_eight_refund(
    staff_database: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    from copilot.cli import main
    from copilot.tickets import TicketDesk

    ticket_id = _refund_ticket(staff_database)
    monkeypatch.setenv("STORE_TODAY", "2026-12-22")
    main(["staff", "approve", ticket_id])

    captured = capsys.readouterr()
    result = (captured.out + captured.err).casefold()
    assert any(reason in result for reason in ("7 day", "expired", "too late", "time limit"))
    assert Store(DATA, today="2026-12-22", db_path=staff_database).list_refunds() == []
    assert TicketDesk(staff_database).get(ticket_id)["status"] == "open"


def test_T11e_staff_rejection_saves_reason_without_payment(staff_database: Path) -> None:
    from copilot.cli import main
    from copilot.tickets import TicketDesk

    desk = TicketDesk(staff_database)
    result = desk.create(
        "C-102", "refund_review", "Missing sugar from delivery",
        category="refund", order_id="QB-1002",
        refund={"sku": "G-203", "amount": 1020, "refund_reason": "missing"},
    )
    assert result["ok"] is True
    reason = "Delivery records show that the sugar was delivered."
    assert main(["staff", "reject", result["ticket_id"], reason]) == 0

    public_ticket, = TicketDesk(staff_database).for_customer("C-102")
    assert public_ticket["staff_reply"] == reason
    assert public_ticket["status"] == "resolved"
    assert Store(DATA, today="2026-12-21", db_path=staff_database).list_refunds() == []


def test_X3a_restart_blocks_second_refund_for_same_line(tmp_path: Path) -> None:
    database = tmp_path / "restart.db"
    first = Store(DATA, today="2026-12-21", db_path=database)
    paid = first.issue_refund("QB-1001", "F-102", "missing")
    assert paid["ok"] is True

    reopened = Store(DATA, today="2026-12-21", db_path=database)
    refused = reopened.issue_refund("QB-1001", "f-102", "missing")
    assert refused["ok"] is False
    assert "already" in refused["error"].casefold()
    assert [record["refund_id"] for record in reopened.list_refunds()] == [paid["refund_id"]]
