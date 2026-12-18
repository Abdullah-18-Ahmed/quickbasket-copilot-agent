# Tasks: Store tools and privacy

- Plan: specs/01-store-tools/plan.md

> Each task takes 30 minutes or less. Write tests before code. Tick [x] only when the check passes.

- [x] 1 (R1; 15 min): Write tests R1-a to R1-d first, then implement `normalize_order_id`. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R1a or R1b or R1c or R1d"` passes.
- [x] 2 (R2, R3; 25 min): Write tests R2-a, R2-b and R3-a first, then implement `Store(data_dir="data", today=None)` order and product loading and `store.get_order` with phone masking. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R2 or R3"` passes.
- [x] 3 (R4, R5; 25 min): Write tests R4-a and R5-a to R5-f first, then implement `mask_pii` and mask order notes in `store.get_order`. | Files: `tests/test_store.py`, `copilot/safety.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R4 or R5"` passes.
- [x] 4 (R6; 15 min): Write tests R6-a to R6-g first, then implement `store.find_products`. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R6"` passes.
- [x] 5 (R7, R8, R9; 25 min): Write tests R7-a to R7-c, R8-a to R8-b and R9-a to R9-c first, then implement `store.check_refund` base checks for delivered status, SKU membership and reason normalization, including the amount needed by these criteria. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R7 or R8 or R9"` passes.
- [x] 6 (R10; 25 min): Write tests R10-a to R10-p first, then add the category and reason eligibility matrix to `store.check_refund`. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R10"` passes.
- [x] 7 (R11; 20 min): Write tests R11-a to R11-f first, then add delivery-day time limits to `store.check_refund` using the store date. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R11"` passes.
- [x] 8 (R12, R13; 25 min): Write tests R12-a, R12-b, R13-a and R13-b first, then finish the amount rule, refuse a second refund for the same line, and implement basic `store.issue_refund` recording with `store.list_refunds`. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R12 or R13"` passes.
- [x] 9 (R14; 20 min): Write tests R14-a to R14-d first, then make `store.issue_refund` re-check every refund rule, assign sequential refund numbers and record nothing on refusal. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R14"` passes.
- [x] 10 (R15; 25 min): Write tests R15-a to R15-i first, then implement `store.create_ticket` summary and order validation, ticket recording and `store.list_tickets`. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R15"` passes.
- [x] 11 (R16; 15 min): Write tests R16-a to R16-d first, then add exact category and priority validation to `store.create_ticket`. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R16"` passes.
- [x] 12 (R17; 15 min): Write tests R17-a to R17-c first, then complete sequential ticket numbering and ensure a refused ticket uses no number. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R17"` passes.
- [x] 13 (R18; 15 min): Write tests R18-a and R18-b first, then ensure each store keeps separate tickets, refunds and counters with no shared state. | Files: `tests/test_store.py`, `copilot/store.py` | Done when: `uv run pytest tests/test_store.py -k "R18"` passes.
- [x] Last: run `uv run pytest`, set the spec status to `Done` | Files: `specs/01-store-tools/spec.md` | Done when: all tests are green.
