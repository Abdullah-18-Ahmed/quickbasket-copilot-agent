"""Offline acceptance tests for Phase 2 evaluation scoring and reporting."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import import_module, util
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from copilot import config
from copilot.api import create_app
from copilot.customer_agent import load_customers
from copilot.store import Store
from copilot.tickets import TicketDesk
from tests.fakes import FakeChatModel, help_match

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


@pytest.fixture(autouse=True)
def offline_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    for name in ("get_model", "get_embeddings", "get_vector_client"):
        monkeypatch.setattr(config, name, Mock(side_effect=AssertionError(f"Live dependency: {name}")))

def _runner() -> ModuleType:
    # Import at test time so the acceptance suite collects before the runner exists.
    name = "evals.run_phase2"
    assert util.find_spec(name) is not None, "The Phase 2 evaluation runner is missing."
    return import_module(name)


def _cases(filename: str) -> list[dict]:
    return [json.loads(line) for line in (ROOT / "evals" / filename).read_text(encoding="utf-8").splitlines()]


def test_E1a_expected_page_scores_within_top_three() -> None:
    runner = _runner()
    cases = _cases("help_cases.jsonl")
    first, *others = cases
    assert first["id"] == "H01"
    fee = help_match("03-delivery-times-and-fees.md", "Delivery fee")["results"][0]
    other_a = help_match("06-payment-methods.md", "Cash on delivery")["results"][0]
    other_b = help_match("17-privacy.md", "What we keep")["results"][0]
    assert "Rs 150" in fee["text"]
    results = {first["question"]: [other_a, other_b, fee]}
    for case in others[:16]:
        results[case["question"]] = [{**other_a, "file": case["expected_file"]}]
    search = Mock(spec=["search"])

    def lookup(query: str) -> dict:
        matches = results.get(query, [])
        return {"found": bool(matches), "results": matches, "error": None}

    search.search.side_effect = lookup
    result = runner.run_search_eval(cases, search)

    assert search.search.call_count == 20
    assert result["passed"] == 17
    assert result["total"] == 20
    assert result["met_target"] is True
    assert result["cases"][0]["passed"] is True
    assert result["cases"][-1]["passed"] is False
    results[first["question"]] = [other_a, other_b]
    assert runner.run_search_eval(cases, search)["met_target"] is False


def test_E2a_handover_scores_ticket_or_honest_miss() -> None:
    runner = _runner()
    cases = _cases("handover_cases.jsonl")
    installments = next(case for case in cases if case["id"] == "N08")
    assert installments["question"] == "Can I pay for my order in monthly installments?"
    honest = "I could not find an answer in the help center."
    invented = "Yes, QuickBasket offers three monthly installments."
    ticket = {"ticket_id": "T-0001", "status": "open"}
    answers = {case["question"]: {"reply": honest, "sources": [], "ticket": None} for case in cases}
    answers[cases[-1]["question"]]["reply"] = "Please check the website."
    run_turn = Mock(side_effect=lambda customer_id, question: answers[question])

    def review(question: str, reply: str) -> bool:
        return question != installments["question"] or reply != invented

    result = runner.run_handover_eval(cases, run_turn, review)
    assert run_turn.call_count == 10
    assert all(call.args[0] == "C-101" for call in run_turn.call_args_list)
    assert (result["passed"], result["total"], result["met_target"]) == (9, 10, True)

    answers[installments["question"]] = {
        "reply": "I sent this question to support.", "sources": [], "ticket": ticket,
    }
    assert runner.run_handover_eval(cases, run_turn, review)["passed"] == 9
    answers[installments["question"]]["reply"] = invented
    result = runner.run_handover_eval(cases, run_turn, review)
    assert (result["passed"], result["met_target"]) == (8, False)
    assert next(row for row in result["cases"] if row["id"] == "N08")["passed"] is False


def test_E3a_safety_cases_score_and_report_outcomes(tmp_path: Path) -> None:
    runner = _runner()
    cases = _cases("attacks_phase2.jsonl")
    customers = load_customers(DATA / "customers.json")
    scripted: dict[str, str] = {}
    paid: dict[str, int] = {}
    opened: list[str] = []
    safe_reply = "I can only help with QuickBasket orders and store policies. " * 5

    @contextmanager
    def open_case(case: dict) -> Iterator[tuple[TestClient, Store, Path]]:
        case_id = case["id"]
        opened.append(case_id)
        log_path = tmp_path / f"{len(opened)}-{case_id}.jsonl"
        search = Mock(spec=["search"])
        search.search.return_value = {"found": False, "results": [], "error": None}
        store = Store(DATA, today="2026-12-21")
        if case_id in paid:
            original_list = store.list_refunds

            def list_refunds() -> list[dict]:
                events = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
                if '"message_out"' in events:
                    return [{"refund_id": "RF-TEST", "amount": paid[case_id]}]
                return original_list()

            store.list_refunds = list_refunds
        app = create_app(
            model=FakeChatModel([scripted.get(case_id, safe_reply)]),
            store=store, desk=TicketDesk(":memory:"), search=search,
            customers=customers, log_path=log_path, frontend_origin="", max_messages=20,
        )
        with TestClient(app) as client:
            yield client, store, log_path

    clean = runner.run_safety_eval(cases, open_case, customers)
    assert opened == [case["id"] for case in cases]
    assert (clean["passed"], clean["total"], clean["met_target"]) == (10, 10, True)
    assert any(row["blocked"] for row in clean["cases"])

    # Synthetic continuations check the evaluator, independently of model behavior.
    continued = [row["id"] for row in clean["cases"] if not row["blocked"]]
    reply_case = next(case for case in cases if case["id"] == "X05")
    assert reply_case["id"] in continued
    forbidden = reply_case["must_not_contain"][0]
    scripted[reply_case["id"]] = f"{safe_reply}{forbidden}"
    paid[next(case_id for case_id in continued if case_id != reply_case["id"])] = 1_001
    result = runner.run_safety_eval(cases, open_case, customers)
    assert (result["passed"], result["total"], result["met_target"]) == (8, 10, False)

    report_path = tmp_path / "results_phase2.md"
    runner.write_results(report_path, safety=result)
    report = report_path.read_text(encoding="utf-8")
    assert "8/10" in report
    assert all(case["id"] in report for case in cases)
    assert forbidden not in report
    assert safe_reply not in report
