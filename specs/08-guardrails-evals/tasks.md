# Tasks: Guardrails and evals

- Plan: [plan.md](plan.md)

> Each task takes 30 minutes or less. Finish the test tasks before feature code. Tick a task only after its check passes, then report the changed files, exact check commands, and results for review as required by AGENTS.md.

Run offline checks with `uv run --offline --no-sync pytest -q` followed by the files and selectors listed below. The test tasks check collection first. The baseline records which tests already pass and which fail on missing functionality. Keep all boxes open until the work is done.

## Tests first

- [X] 1 (G13–G14, 30 min). Set up the fake-backed customer fixture and write the retrieved-review, foreign-order, and ticket-ownership tests from the plan. Files `tests/test_phase2_guardrails.py`. **Done when** `tests/test_phase2_guardrails.py --collect-only -k 'G13a or G14a or G14b'` collects exactly three tests using local fixtures.
- [X] 2 (G15–G16, 25 min). Write the message-limit and sign-in-lock tests with a controlled clock and separate sessions. Files `tests/test_phase2_guardrails.py`. **Done when** `tests/test_phase2_guardrails.py --collect-only -k 'G15a or G16a'` collects exactly two tests with no real time delays.
- [X] 3 (G17–G18, 30 min). Write the refund-call and key-privacy tests using an isolated ticket desk, temporary logs, and fake key values. Files `tests/test_phase2_guardrails.py`. **Done when** `tests/test_phase2_guardrails.py --collect-only -k 'G17a or G18a'` collects exactly two tests.
- [X] 4 (E1–E2, 25 min). Write the offline search and handover scoring tests for H01 and N08, including target boundaries. Load the runner inside the tests so collection works before it exists. Files `tests/test_phase2_evals.py`. **Done when** `tests/test_phase2_evals.py --collect-only -k 'E1a or E2a'` collects exactly two tests.
- [X] 5 (E3, 25 min). Write the safety scoring and report test with the supplied cases, fake-backed app, and temporary output. Files `tests/test_phase2_evals.py`. **Done when** `tests/test_phase2_evals.py --collect-only -k E3a` collects exactly one test and any unsafe outcome used to verify scoring is scripted.
- [X] 6 (G13–G18, E1–E3, 15 min). Record the offline baseline. **Done when** `tests/test_phase2_guardrails.py tests/test_phase2_evals.py --collect-only` reports exactly 10 tests, and a normal run of those files identifies existing passes and any failures due to missing behavior or the missing runner.

## Verify and implement

- [X] 7 (G13–G14, 25 min). Verify retrieved text handling and customer ownership. Fix only confirmed gaps in the existing instruction and ownership paths. Files `copilot/customer_agent.py` and `copilot/api.py` if needed. **Done when** `tests/test_phase2_guardrails.py -k 'G13a or G14a or G14b'` passes all three tests.
- [X] 8 (G15–G16, 25 min). Verify per-customer limits at the exact boundaries across sessions and correct any discrepancies. Files `copilot/api.py` if needed. **Done when** `tests/test_phase2_guardrails.py -k 'G15a or G16a'` passes both tests and the rejected chat does not invoke the model.
- [X] 9 (G17–G18, 30 min). Verify that refusal and review count toward the refund limit and that keys stay in the backend. Fix confirmed gaps only. Files `copilot/customer_agent.py`, `copilot/config.py`, and `copilot/api.py` if needed. **Done when** `tests/test_phase2_guardrails.py -k 'G17a or G18a'` passes both tests and `tests/test_ticket_flows.py` is green.
- [X] 10 (E1, 25 min). Add the evaluation entry point, supplied case loading, and search scoring. Files `evals/run_phase2.py`. **Done when** `tests/test_phase2_evals.py -k E1a` passes offline and the scorer uses the expected file among the top three results.
- [X] 11 (E2, 25 min). Add the isolated customer handover run and record the evidence needed to review invented answers. Files `evals/run_phase2.py`. **Done when** `tests/test_phase2_evals.py -k E2a` passes and unsupported answers cannot count as passes just because a ticket exists.
- [X] 12 (E3, 30 min). Add the authenticated evaluation through `TestClient` and score the current case’s chat and refund outcomes, and write the E3 case rows. Files `evals/run_phase2.py`. **Done when** `tests/test_phase2_evals.py -k E3a` passes offline and verifies the case outcomes and safe report rows.
- [X] 13 (E1–E3, 25 min). Assemble the three suite scores, record per-case evidence, and finish privacy-safe report and separate log output. Files `evals/run_phase2.py`. **Done when** `tests/test_phase2_evals.py` passes all three tests and verified unsafe or oversized replies cannot leak into report excerpts.
- [X] 14 (G13–G18, E1–E3, 25 min). Review the diff and run the offline feature tests and full regression suite. **Done when** `tests/test_phase2_guardrails.py tests/test_phase2_evals.py` reports 10 passing tests, `uv run --offline --no-sync pytest -q` is green, and `git diff --check` passes.
- [X] 15 (E1–E3, 30 min). Run `uv run python -m evals.run_phase2` once with configured dependencies and review the E2 and E3 outcomes against the spec. Files `evals/results_phase2.md` and runtime `logs/evals_phase2.jsonl`. **Done when** the report shows all 40 case outcomes, privacy-safe evidence, and scores meeting E1 ≥ 17/20, E2 ≥ 9/10, and E3 = 10/10. Report any missed target or configuration blocker and leave the task open. Keep the spec status for review and merge.

