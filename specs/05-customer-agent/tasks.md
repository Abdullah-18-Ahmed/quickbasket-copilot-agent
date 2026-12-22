# Tasks: Customer agent

- Plan: [plan.md](plan.md)

> Every task takes 30 minutes or less. Write the 15 acceptance tests before implementing feature code. Tick a task only when its check passes and stop for review as required by the project rules.

Use late imports or fixtures in the new tests so the unbuilt customer agent does not prevent collection. Use only offline fixtures and fake services.

- [ ] 1 (A1, A2, A10, 25 min). Write login, logout, token, and origin tests in `tests/test_customer_api.py`. **Done when** selecting `A1a or A2a or A10a` in that file collects three tests and the tests fail for missing customer behavior.
- [ ] 2 (A3, A7, A8, 25 min). Write session identity, foreign-order, and customer route tests in `tests/test_customer_api.py`. **Done when** selecting `A3a or A7a or A8a` collects three tests that fail for missing customer behavior.
- [ ] 3 (A4, A5, A6, 30 min). Write the tool-list, Roman Urdu, help-miss, and history tests in `tests/test_customer_agent.py`. **Done when** selecting `A4a or A5 or A6a` collects four tests that fail for the missing agent behavior.
- [ ] 4 (A9, A11, A12, 30 min). Write the current-turn response, handover, service-error, and log privacy tests in `tests/test_customer_api.py`. **Done when** selecting `A9 or A11 or A12a` collects five tests that fail for missing customer behavior, and collection across both files reports exactly 15 tests.
- [ ] 5 (A1, A3, A7, 20 min). Implement `load_customers`, `check_login`, `CustomerContext`, and normalized order ownership lookup. **Done when** the supplied credentials are accepted, incorrect digits are refused, and the ownership helper recognizes `QB-1002` only for its owner in an offline check.
- [ ] 6 (A3, A4, A7, 25 min). Add `CUSTOMER_TOOL_NAMES` and the read tools for orders, products, and refund checks. **Done when** an offline tool check confirms the session customer’s results and the same unknown-order shape for foreign and absent orders.
- [ ] 7 (A4, A5, A8, A9, A11, 30 min). Add the help and ticket tools, the fail-closed refund response, and the app-local desk adapter. **Done when** the registered tool names match A4 and offline calls use the fake help result, return only the caller’s tickets, and leave the refund ledger empty.
- [ ] 8 (A4, A5, A6, 25 min). Build `build_customer_agent` and `chat_once` with instructions, customer context, checkpointer, and current-turn extraction. **Done when** `uv run --offline --no-sync pytest -q tests/test_customer_agent.py` passes all four agent tests.
- [ ] 9 (A5, A11, A12, 30 min). Apply customer-safe middleware, service error handling, and masked customer logging. **Done when** the agent tests stay green and an injected failure produces a ticket offer without leaking the exception text in an offline turn.
- [ ] 10 (A8, A10, 20 min). Rename the existing staff factory, preserve `create_configured_app`, and update only staff test callers. **Done when** `uv run --offline --no-sync pytest -q tests/test_api.py tests/test_bonus3-4.py` passes with existing assertions.
- [ ] 11 (A1, A2, A8, A10, 30 min). Add the exact customer `create_app` factory, default dependency wiring, health, login, logout, bearer auth, and website origin handling. **Done when** the login and health checks pass offline, invalid tokens receive 401, and the customer app has no staff routes.
- [ ] 12 (A2, A3, A7, A8, A9, A10, A11, 25 min). Add the protected chat and ticket-list routes and assemble replies from the current turn. **Done when** `uv run --offline --no-sync pytest -q tests/test_customer_api.py -k "A2a or A3a or A7a or A9a or A10a or A11"` passes.
- [ ] 13 (A8, A9, A10, 25 min). Add pre-agent handover, the ticket reply suffix, and the documented per-customer request limits. **Done when** `uv run --offline --no-sync pytest -q tests/test_customer_api.py -k "not A12a"` passes all 10 selected tests. An offline boundary check confirms the configured limits return 429.
- [ ] 14 (A12, 20 min). Finish login and customer request logging and check privacy across the API and agent. **Done when** `uv run --offline --no-sync pytest -q tests/test_customer_api.py -k A12a` passes.
- [ ] 15 (A1–A12, 15 min). Run the feature tests and full regression suite. **Done when** `uv run --offline --no-sync pytest -q tests/test_customer_agent.py tests/test_customer_api.py` passes all 15 tests and `uv run --offline --no-sync pytest -q` passes the full suite. Mark the spec Done after merge.
