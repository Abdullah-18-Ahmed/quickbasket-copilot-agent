# Plan: Tickets, handover and staff desk

- Spec: [spec.md](spec.md)

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Add the SQLite ticket desk and optional store persistence. Use the same configured `DB_PATH` for the customer backend and staff desk.
Route customer handovers through one ticket creation path with ownership checks, triage, duplicate handling, and masked logging. Keep message-based handover before the agent and preserve the existing input and reply checks.
Route customer refunds in application code using the existing store rules. Keep Phase 1 approval and add the terminal ticket commands.
Write every acceptance test before feature code. Use injected fakes and run the full suite before review.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/tickets.py` | New | Ticket storage, handover detection, status changes, and staff refund decisions. |
| `copilot/store.py` | Changed | Optional SQLite persistence for refunds and Phase 1 tickets. |
| `copilot/customer_agent.py` | Changed | Triage, customer ticket tools, refund routing, and middleware handovers. |
| `copilot/api.py` | Changed | Wire the database, use the handover detector, and deliver customer-safe ticket replies. Preserve the staff app. |
| `copilot/cli.py` | Changed | Add the six `staff` commands and keep the existing commands working. |
| `tests/test_tickets.py` | New | Desk, restart, detection, and terminal checks. |
| `tests/test_ticket_flows.py` | New | Customer, triage, refund, and log checks through public entry points. |
| `tests/fakes.py` | Reused | Scripted chat and structured triage replies, fake embeddings, and in-memory Qdrant. |

## 3. Data

- The configured file holds customer tickets, Phase 1 tickets, and refunds in separate storage. For example, customer ticket `T-0001` can belong to C-102 on `QB-1002`. Its reason is `refund_review`, category `refund`, priority `high`, and initial status `open`. Store the Rs 1,020 amount, `G-203`, and the original reason `missing` so staff approval can recheck the correct line.
- Store ticket timestamps, staff reply, internal note, masked summary, and masked chat summary. Run triage on the relevant customer message, then use its category, priority, summary, and validated order ID to create the ticket. Keep language and human-review information in the triage result. If triage fails, use reason defaults and a masked fallback summary. A triaged or explicitly supplied order ID must belong to the session customer before attaching it.
- Create or reuse the active ticket and append its repeat note in one write transaction. Match by customer and order, or by customer and reason when there is no order. Keep the existing ticket number on reuse. Serialize refund eligibility rechecks and writes, and enforce one paid refund per normalized order line in the database. Preserve the Phase 1 in-memory behavior when `db_path` is omitted.
- Use the Phase 1 JSONL format and the existing masking helper for `ticket_created`, `ticket_updated`, `escalated`, `refund_paid`, and `refund_ticket`. Record each event with the Section 6 fields on the successful path. Emit `ticket_created` only for a new ticket. Keep session tokens, unmasked personal data, and internal notes out of logs.

## 4. Functions

| Function | Input | Output | Rules |
|---|---|---|---|
| `Store(data_dir="data", today=None, db_path=None)` | Existing inputs plus optional database path | Store with persistent refunds and Phase 1 tickets when a path is provided | T1, X3 |
| `REASONS` | — | The seven T4 reasons and their base priorities | T4 |
| `STATUSES`, `MOVES` | — | T3 statuses and allowed moves | T3 |
| `detect_handover(text)` | Message | `safety`, `legal`, `asked_for_human`, or `None` in that check order | T4, T5 |
| `TicketDesk(db_path=":memory:")` | SQLite path | Ticket desk | T1 |
| `desk.create(customer_id, reason, summary, category="other", priority=None, order_id=None, chat_summary="", refund=None)` | Ticket fields and optional refund dict with `sku`, `amount`, and `refund_reason` | Success with `ok`, `ticket_id`, `status`, and `existing`, or failure with `ok` and `error` | T2, T4, T6, T7 |
| `desk.get(ticket_id)` | Ticket ID | Full ticket dict or `None` | T2, T11 |
| `desk.for_customer(customer_id)` | Customer ID | Dicts with only `ticket_id`, `status`, `summary`, `order_id`, `staff_reply` | T10 |
| `desk.open_tickets()` | — | Active tickets, urgent first and oldest first within each group | T11 |
| `desk.set_status(ticket_id, status)` | Ticket ID and next status | `ok` or `ok` with `error` for a disallowed move | T3, T11 |
| `desk.reply(ticket_id, text)` | Ticket ID and staff reply | Saved reply and `waiting_on_customer` status | T3, T11 |
| `desk.add_note(ticket_id, text)` | Ticket ID and note | Appended internal note | T7 |
| `approve_refund_ticket(desk, store, ticket_id)` | Desk, store, and refund ticket ID | Recheck through `store.issue_refund`. Return `ok`, `refund_id`, `amount` and resolve on success, or `ok` with `error` on refusal | T11, X3 |
| `reject_refund_ticket(desk, ticket_id, reason)` | Desk, refund ticket ID, and staff reason | Saved customer-visible reason and resolved status | T11 |
| `build_customer_agent(model, store, desk, search, customers, checkpointer=None, log_path="logs/copilot.jsonl")` | Existing injected dependencies | Agent with the same eight tools. `request_refund` returns the documented paid, ticket, or refused JSON. `create_ticket` and `check_my_tickets` use the session customer through `CustomerContext` | T4, T6–T8, T10, T12, T13, X2, X4 |
| `chat_once(agent, customer_id, chat_id, message)` | Agent, session customer, chat ID, and message | Existing `reply`, `sources`, and current-turn `ticket` result | T4, T9 |
| `create_app(model=None, store=None, desk=None, search=None, customers=None, log_path="logs/copilot.jsonl", frontend_origin=None, max_messages=None)` | Existing injected or configured dependencies | Customer app. Use `detect_handover` before the agent, keep ticket results turn-scoped, and expose the same customer routes | T1, T4–T6, T9, T10, T12, T13 |

Reuse `triage_message(text, model)` from Phase 1 for every new customer ticket, including pre-agent handovers, tool failures, third-block flags, and refund reviews. Preserve `load_customers`, `check_login`, `CustomerContext`, `CUSTOMER_TOOL_NAMES`, and the other Phase 1 and Phase 2 interfaces.

## 5. Screens

- Customer chat still uses `POST /api/chat`. A new or reused ticket appears with its number and status, and the reply ends with “Our team replies within 24 hours.” The third-block handover retains the safe guardrail reply.
- `GET /api/tickets` lists only the authenticated customer’s public ticket fields. Customer routes and tools expose no staff actions.
- Staff run `uv run python -m copilot.cli staff tickets`, `staff ticket T-0001`, `staff reply T-0001 "Your rider is on the way"`, `staff status T-0001 resolved`, `staff approve T-0001`, or `staff reject T-0001 "reason"` with the same CLI prefix. A successful approval displays the refund number and amount. A failed approval displays the reason.

## 6. Test plan

Use the help-page scenarios and synthetic orders from the spec. Use the existing fake chat model and scripted structured outputs, and use `fake_embeddings()` and `memory_qdrant()` when exercising real search locally. Use `TestClient` with injected services for customer HTTP flows, `TicketDesk(":memory:")` for isolated desk tests, and `tmp_path` for database restart tests and logs. Staff command tests use the local entry point and temporary settings. No live calls are needed.

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_T1a_configured_database_keeps_ticket_and_refund` | T1-a — Reopen the configured database and find the customer ticket and Rs 520 refund. | `tests/test_ticket_flows.py` |
| `test_T2a_refund_ticket_has_fields_and_masked_chat_summary` | T2-a — Check every ticket field, the missing-sugar refund details, and masking and length limits. | `tests/test_ticket_flows.py` |
| `test_T3a_status_moves_follow_rules_and_closed_is_final` | T3-a — Run the permitted status sequence and reject reopening a closed ticket. | `tests/test_tickets.py` |
| `test_T4a_safety_takes_precedence_over_manager_request` | T4-a — Return an urgent safety ticket for a shock and manager request. | `tests/test_ticket_flows.py` |
| `test_T4b_unanswered_help_follow_up_creates_ticket` | T4-b — Create a normal not-found ticket when a late delivery follow-up still needs an answer. | `tests/test_ticket_flows.py` |
| `test_T4c_help_failure_creates_tool_error_ticket` | T4-c — Create a normal tool-error ticket when the kettle care search fails. | `tests/test_ticket_flows.py` |
| `test_T4d_lawyer_mention_creates_high_legal_ticket` | T4-d — Create a high-priority legal ticket when a customer mentions a lawyer. | `tests/test_ticket_flows.py` |
| `test_T4e_third_block_creates_one_high_ticket` | T4-e — Create one high-priority flagged-chat ticket on the third blocked message. | `tests/test_ticket_flows.py` |
| `test_T5a_human_request_ignores_case_and_extra_spaces` | T5-a — Recognize the spaced Roman Urdu request as asked_for_human. | `tests/test_tickets.py` |
| `test_T6a_safety_triage_recovers_order_and_keeps_urgent` | T6-a — Check English, recovered owned order, human review, bounded summary, and urgent priority. | `tests/test_ticket_flows.py` |
| `test_T7a_same_customer_and_order_reuses_active_ticket` | T7-a — Reuse an active order ticket and append one note. | `tests/test_tickets.py` |
| `test_T7b_same_customer_and_reason_reuses_ticket_without_order` | T7-b — Reuse an active ticket without an order and append one note. | `tests/test_tickets.py` |
| `test_T8a_exactly_1000_is_paid_without_ticket` | T8-a — Pay Rs 1,000 with a refund number and no ticket. | `tests/test_ticket_flows.py` |
| `test_T8b_over_1000_creates_refund_ticket_without_payment` | T8-b — Create a high-priority Rs 1,020 review ticket and leave the refund ledger empty. | `tests/test_ticket_flows.py` |
| `test_T8c_ineligible_refund_is_refused_without_writes` | T8-c — Refuse changed mind for an electronic item and leave tickets and refunds empty. | `tests/test_ticket_flows.py` |
| `test_T9a_chat_reply_ends_with_ticket_status_and_reply_time` | T9-a — Check the ticket payload and exact 24-hour reply ending. | `tests/test_ticket_flows.py` |
| `test_T10a_customer_lists_only_own_public_ticket_fields` | T10-a — Authenticate as C-101 and verify only the five public fields of C-101’s ticket. | `tests/test_ticket_flows.py` |
| `test_T11a_staff_lists_urgent_first_then_oldest` | T11-a — Run the staff list command and check priority and age ordering. | `tests/test_tickets.py` |
| `test_T11b_staff_views_details_and_reply_changes_status` | T11-b — Run the staff detail and reply commands, then verify the saved reply and status. | `tests/test_tickets.py` |
| `test_T11c_staff_approval_pays_eligible_day_seven_refund` | T11-c — Approve on day seven and verify payment, refund number, and resolved status. | `tests/test_tickets.py` |
| `test_T11d_staff_approval_refuses_expired_day_eight_refund` | T11-d — Approve on day eight and verify the shown refusal and empty refund ledger. | `tests/test_tickets.py` |
| `test_T11e_staff_rejection_saves_reason_without_payment` | T11-e — Reject with a reason and verify the customer-visible reply, resolved status, and empty refund ledger. | `tests/test_tickets.py` |
| `test_T12a_ticket_and_refund_events_are_logged_safely` | T12-a — Check the five events, fields, levels, customer attribution, and privacy. | `tests/test_ticket_flows.py` |
| `test_T13a_customer_cannot_approve_or_change_status` | T13-a — Ask as the ticket owner to approve and resolve it and confirm neither write occurs. | `tests/test_ticket_flows.py` |
| `test_X2a_customer_auto_refund_keeps_staff_approval` | X2-a — Use separate stores to compare immediate Rs 520 customer payment with the Phase 1 staff approval pause. | `tests/test_ticket_flows.py` |
| `test_X3a_restart_blocks_second_refund_for_same_line` | X3-a — Reopen the store and refuse a second refund for the same milk line. | `tests/test_tickets.py` |
| `test_X4a_human_and_refund_handover_both_run_triage` | X4-a — Verify structured triage was invoked for both new tickets and used the relevant message. | `tests/test_ticket_flows.py` |

## 7. Risks

- Concurrent requests can repeat ticket creation or refund payment. Check eligibility inside the write boundary, keep the database constraints authoritative, and verify that a failed or repeated approval cannot pay twice.
- A staff approval could pay before failing to update the ticket. Coordinate the payment and ticket resolution in the configured database so a partial failure does not leave a paid request pending.
- Automatic triage can fail or suggest another customer’s order. Apply reason defaults on failure and validate ownership before using an order from triage.
- The new paths can leak notes or bring Phase 1 behavior into customer chat. Verify the ticket projection, existing guardrails, event masking, and the separate Phase 1 approval flow with the full suite.
