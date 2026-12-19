# Tasks: Ticket triage

- Plan: specs/04-triage/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (R19, R20; 30 min): Write tests first for R19-a, R19-b, R19-d to R19-g and R20-a to R20-f in `tests/test_triage.py`, using `FakeChatModel(structured_responses=[...])`. | Files: `tests/test_triage.py` | Done when: `uv run pytest tests/test_triage.py -k "R19 or R20"` runs and fails because `copilot/triage.py` does not exist yet.
- [x] 2 (R19, R20; 30 min): Create `copilot/triage.py` with `TicketTriage`, `apply_priority_rules` enforcing R19's refund-human rule and R20 order-ID precedence, and `triage_message` making one `model.with_structured_output(TicketTriage)` call. | Files: `copilot/triage.py` | Done when: `uv run pytest tests/test_triage.py -k "R19b or R19d or R19e or R19f or R19g or R20"` passes.
- [x] 3 (R19; 20 min): Add the `triage` subcommand to `copilot/cli.py`, using `get_model()`, calling `triage_message`, and printing one JSON object with the six fields; monkeypatch `get_model` in the test. | Files: `copilot/cli.py` | Done when: `uv run pytest tests/test_triage.py -k "R19a"` passes.
- [x] 4 (R19, R21, R22; 30 min): Write tests first for R19-c, R21-a to R21-d and R22-a to R22-e (whole-word safety words, legal/public words, no downgrade, true human). | Files: `tests/test_triage.py` | Done when: `uv run pytest tests/test_triage.py -k "R19c or R21 or R22"` runs and fails because the R21/R22 rules are not implemented.
- [x] 5 (R19, R21, R22; 30 min): Implement R21 and R22 in `apply_priority_rules` with case-insensitive whole-word/phrase matching, urgent priority for safety words, at least high for legal/public words, and no priority or `needs_human` downgrade. | Files: `copilot/triage.py` | Done when: `uv run pytest tests/test_triage.py -k "R19c or R21 or R22"` passes.
- [x] 6 (R23; 20 min): Write tests first for R23-a to R23-d (150/120/121 characters and newline flattening). | Files: `tests/test_triage.py` | Done when: `uv run pytest tests/test_triage.py -k "R23"` runs and fails on the truncation/newline cases.
- [x] 7 (R23; 20 min): Implement R23 summary whitespace flattening, trimming, and first-120-character cut in `apply_priority_rules`. | Files: `copilot/triage.py` | Done when: `uv run pytest tests/test_triage.py -k "R23"` passes.
- [x] Last (R19, R20, R21, R22, R23; 20 min): Run the full suite and set the spec status to Done. | Files: `specs/04-triage/spec.md` | Done when: `uv run pytest` is green and `specs/04-triage/spec.md` has status Done.
