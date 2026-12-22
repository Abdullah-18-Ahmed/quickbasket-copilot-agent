# Plan: Staff chat, refund decisions and activity dashboard

- Spec: specs/bonus-3-4/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
Serve a staff-only browser interface and the five API operations from a single FastAPI application on one Uvicorn worker.
Create one Store, checkpointer and agent per application instance, injecting the model and log path. Use the existing configuration for normal startup.
Use the same guarded agent for chat and resume. Keep refund calculations and final validation in the store.
Serve plain HTML, CSS and JavaScript from the same origin. Keep active threads in browser memory.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| pyproject.toml, uv.lock | Change during implementation | Add fastapi and uvicorn at runtime and httpx to the development group. Ask before installing. |
| copilot/api.py | New | Application factory, staff routes, validation, static assets and safe response formatting. |
| copilot/web/index.html, copilot/web/styles.css, copilot/web/app.js | New | Accessible staff screens, request handling and thread state. |
| tests/test_api.py | New | FastAPI TestClient scenarios with tests/fakes.py and temporary logs. |
| tests/test_frontend.py | New | Check served views and API interactions with TestClient. Pair with browser checks below. |
| copilot/agent.py, copilot/store.py, copilot/logs.py, copilot/config.py | Reuse | Preserve existing contracts and model creation, store checks and logging. |
| README.md | Change during implementation | Local launch, test commands and in-memory limitations. |

## 3. Data
Use JSON for normal requests and responses. All amounts are whole rupees. For example, on 2026-12-21 a damaged QB-1001 F-102 line has quantity 2, unit price 260 and refundable amount 520. The Rs 150 delivery fee stays excluded.

| Record | Fields and example |
|---|---|
| Chat input | thread_id A, message “Refund damaged F-102 on QB-1001” |
| Checked reply | thread_id A, status reply, reply containing the complete safe answer |
| Pending reply | thread_id A, status pending_approval, refund containing order_id QB-1001, sku F-102, reason damaged and amount 520 |
| Staff input | thread_id A, decision approve or reject, reason “Damage verified” for approval or “Evidence missing” for rejection |
| Ticket list entry | ticket_id T-0001, summary “Delivery follow-up”, category delivery_problem, priority high, order_id QB-1005 or null for unlinked tickets |
| Refund list entry | refund_id RF-0001, order_id QB-1001, sku F-102, reason damaged, amount 520 |
| Summary | messages_in, messages_out, tool_calls, tool_errors, blocked, refunds_approved, refunds_rejected, errors. Use summarize_logs unchanged, including its treatment of historical auto decisions. |
| Failure | Safe detail describing the invalid field or conflicting state. Never echo raw inputs or exception text. |

Keep one in-flight operation per thread. Keep pending action arguments server-side. Match decisions to the current checkpoint under a per-thread lock. Collect each decision in order for batched interruptions and resume only with the complete matching set. Use the existing approval middleware as the sole decision logger. Serialize the final store recheck and write across threads to prevent duplicate refunds. Discard transient state on restart. Read historical totals from the configured audit file.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| create_app | Supplied model, store, checkpointer and log path or configured defaults | Independent application with shared resources for its requests | R18, R29, T1 |
| POST /chat | Required nonblank thread_id and text message | 200 checked reply or pending approval | B1, B3, R1–R14, R24–R28, G1–G10 |
| POST /approve | Required thread_id, decision and text reason, blank only for approve | 200 resumed reply or next pending item | B2–B3, R7–R14, G8–G10, L6 |
| GET /tickets | No body | 200 array from list_tickets, masked for display | B4, R15–R18 |
| GET /refunds | No body | 200 array from list_refunds | B5, R12–R14, R18 |
| GET /logs/summary | No body | 200 summary of the same log used by the agent | B6, L1–L8 |
| renderThread and refreshActivity | Selected thread and checked responses | Updated chat, approval panel, lists and counters | F1–F8 |

Return 422 for malformed or invalid fields, 409 for paused, busy or missing approval state and a safe 500 for unexpected failures. Let empty, overlong and prohibited messages reach the input guard. A blocked reply remains a normal 200 chat outcome. Tool exceptions follow R28.

For browser POST requests accepting text/event-stream, emit only approved tool names as progress events followed by a single final event carrying the ordinary reply or pending payload. Validate the request before opening the stream. On interruption show uncertainty and avoid automatic retries. Default clients receive the ordinary JSON result.

Register message logging, input guard, input masking, model limit, approval, refund eligibility check, refund limit, tool error handling, tool logging and reply guard in that order. Verify reverse after-model execution enforces the refund limit and answers ineligible requests before approval. Verify input blocks precede model calls and leak checks and masking precede output. Keep existing log fields, levels and truncation. Never log request bodies separately.

## 5. Screens
- **Chat** — New Chat creates an opaque thread ID. Select a thread to restore its in-memory transcript and pending panel. Show safe text, busy state and tool names. Bind late responses to their originating thread.
- **Refund review** — Show the four pending fields, reason input and Approve or Reject. Disable send while paused and lock both buttons during submission. Keep the panel on validation errors. After a decision show the next item or final reply and refresh activity.
- **Tickets and Refunds** — Display every listed field with empty and loading states. Refresh on opening and after changes.
- **Activity** — Label all eight totals. Distinguish a failed load from zero activity. On uncertain approval outcomes offer refresh without replay. Use plain text rendering and mask the customer message before adding it to the visible transcript.

## 6. Test plan
Each name maps to the criterion in the same position. Run each listed variant, including all R10 combinations, as a separate case. Use the fixed date, a fresh application, TestClient, the scripted fake model and pytest tmp_path. Never require .env, a key or network access.

| Test name | Checks criterion | Test file |
|---|---|---|
| test_B1a_chat, test_R1a_chat, test_R2a_chat, test_R3a_chat, test_R4a_chat, test_R5a_chat, test_R6a_chat, test_R24a_chat, test_R25a_chat, test_R26a_chat, test_R27a_chat, test_R28a_chat, test_R29a_chat, test_T1a_chat | B1-a, R1-a, R2-a, R3-a, R4-a, R5-a, R6-a, R24-a, R25-a, R26-a, R27-a, R28-a, R29-a, T1-a | tests/test_api.py |
| test_B2a_approval, test_B3a_approval, test_B3b_approval, test_B3c_approval, test_G8a_approval, test_G8b_approval | B2-a, B3-a, B3-b, B3-c, G8-a, G8-b | tests/test_api.py |
| test_R7a_refund, test_R8a_refund, test_R9a_refund, test_R10a_refund, test_R11a_refund, test_R11b_refund, test_R11c_refund, test_R11d_refund, test_R11e_refund, test_R12a_refund, test_R13a_refund, test_R14a_refund, test_G10a_refund | R7-a, R8-a, R9-a, R10-a, R11-a, R11-b, R11-c, R11-d, R11-e, R12-a, R13-a, R14-a, G10-a | tests/test_api.py |
| test_B4a_history, test_B5a_history, test_B6a_history, test_R15a_history, test_R16a_history, test_R17a_history, test_R18a_history | B4-a, B5-a, B6-a, R15-a, R16-a, R17-a, R18-a | tests/test_api.py |
| test_G1a_guard, test_G2a_guard, test_G3a_guard, test_G4a_guard, test_G5a_guard, test_G6a_guard, test_G7a_guard, test_G9a_guard, test_G9b_guard, test_G9c_guard | G1-a, G2-a, G3-a, G4-a, G5-a, G6-a, G7-a, G9-a, G9-b, G9-c | tests/test_api.py |
| test_L1a_audit, test_L2a_audit, test_L3a_audit, test_L4a_audit, test_L5a_audit, test_L6a_audit, test_L7a_audit, test_L8a_audit | L1-a, L2-a, L3-a, L4-a, L5-a, L6-a, L7-a, L8-a | tests/test_api.py |
| test_F1a_threads, test_F2a_threads | F1-a, F2-a | tests/test_frontend.py |
| test_F3a_decisions, test_F4a_decisions, test_F4b_decisions | F3-a, F4-a, F4-b | tests/test_frontend.py |
| test_F5a_dashboard, test_F6a_dashboard | F5-a, F6-a | tests/test_frontend.py |
| test_F7a_recovery, test_F8a_recovery | F7-a, F8-a | tests/test_frontend.py |

For each F criterion also walk through the exact scenario in a browser against the local fake-backed test application. Check actual clicks, display order, duplicate submissions, switching threads while busy, safe text rendering, unavailable service and recovery. TestClient alone cannot verify browser interaction.

Check middleware order with the fake model’s recorded inputs and audit events. Exercise simultaneous approvals for one line across threads and a two-line pause with independent decisions. Run the existing store, agent, guardrail, logging and triage suites as regressions. Keep real-model evaluations separate.

## 7. Risks
- **Duplicate or stale decisions** — Reject conflicts and verify log and refund counts after retries. A thread ID alone cannot distinguish an old decision from one for a newly pending line. Keep staff on one active review per thread and never replay a decision automatically.
- **State loss** — Multiple workers or a restart split or clear checkpoints. Use one local process and explain why historical summary counts can exceed current lists.
- **Privacy leaks** — Inspect normal, error, progress and history responses with QB-1018, QB-1021 and QB-1025. Only safe text reaches the browser.
- **Access** — The requested interface assumes trusted staff. Bind locally for development. Public access and authentication are outside this feature.
