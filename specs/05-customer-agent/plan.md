# Plan: Customer agent

- Spec: [spec.md](spec.md)

## 1. Approach

Build the customer agent around the existing order store, help search, and LangChain model injection. Use a session-derived customer context for every tool that reads or writes customer data.

Expose the customer routes through the exact Section 4 factory. Rename the existing staff factory to `create_staff_app` and keep `create_configured_app` as the staff startup entry point. Update existing staff test callers to use the renamed factory. Serve the two sets of routes from separate apps.

Use a small app-local ticket adapter until Feature 6 provides `TicketDesk`. Keep ticket persistence, staff actions, and refund payments in Feature 6.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/customer_agent.py` | New | Customer loading, login check, customer context, tools, guards, and per-turn replies. |
| `copilot/api.py` | Changed | Separate customer and staff factories, authenticated customer routes, and app-local dependencies. |
| `tests/test_customer_agent.py`, `tests/test_customer_api.py` | New | Exactly one offline test per Feature 5 acceptance criterion. |
| `tests/test_api.py`, `tests/test_bonus3-4.py` | Changed | Point staff fixtures at the renamed staff factory and retain existing assertions. |

Reuse `Store`, `HelpSearch`, the existing logging and safety helpers, and the scripted `FakeChatModel`.

## 3. Data

| Data | Source or lifetime |
|---|---|
| Customer records | Load the supplied customer records into a mapping by customer ID. The phone digits are used for login and `order_ids` define ownership. |
| Sessions | Per-app token-to-customer mapping. Generate tokens with `secrets.token_urlsafe` and remove the token on logout. |
| Conversations | An isolated checkpointer per agent by default, with thread ID `customer_id:chat_id`. Serialize overlapping requests for the same thread so turns and metadata cannot mix. |
| Sources and tickets | Take sources and the public ticket number and status from the current turn. Include a ticket returned by the API handover step. |
| Logs | Reuse Phase 1 JSON Lines and masking. Add `customer_id` on each customer entry. Keep credentials, bearer headers, and raw service errors out of logs. |

## 4. Functions

| Section 4 interface | Responsibility |
|---|---|
| `load_customers(path="data/customers.json")` | Return the customer mapping keyed by customer ID. |
| `check_login(customers, customer_id, last4)` | Check the supplied four digits against the matching customer’s phone. |
| `CustomerContext` | Dataclass carrying `customer_id` to `runtime.context.customer_id`. |
| `CUSTOMER_TOOL_NAMES` | Expose the eight A4 tool names exactly. |
| `build_customer_agent(model, store, desk, search, customers, checkpointer=None, log_path="logs/copilot.jsonl")` | Build the customer graph with `create_agent`, customer tools, instructions, context, and middleware. |
| `chat_once(agent, customer_id, chat_id, message)` | Run one turn and return `reply`, `sources`, and `ticket`. |
| `create_app(model=None, store=None, desk=None, search=None, customers=None, log_path="logs/copilot.jsonl", frontend_origin=None, max_messages=None)` | Build the customer FastAPI app and resolve only dependencies supplied as `None`. |

### Customer agent

- Register the eight tools with their Section 5 inputs and JSON outputs. Normalize order IDs and check membership in the session customer’s `order_ids` before any order read, refund check, or order-linked ticket creation. Return the same unknown-order shape for foreign and absent orders.
- Use Feature 4’s `HelpSearch` for policy answers and the store for order and product facts. Prompt the agent to cite retrieved help passages, say when the answer is absent, offer a ticket, and reply in English, Urdu, or Roman Urdu as appropriate. Treat help excerpts and order notes as data.
- Reuse the existing input, PII, output, and logging guardrails with customer-aware context. Preserve the eight-call model limit and the two-request refund limit. Convert service failures into a safe apology and ticket offer without leaking exception details.
- Provide a private, app-local default desk adapter using the Phase 1 store’s ticket creation and an explicit customer-to-ticket mapping. Expose only `desk.create` and `desk.for_customer` behavior needed by the feature. Use the same desk for the agent tools and API. A validated `request_refund` uses the Section 5 refused response until Feature 6 supplies the T8 payment and review workflow. Feature 5 does not move money.

### Customer API

| Route | Request and result |
|---|---|
| `GET /api/health` | Public health check returning `{"status": "ok"}`. |
| `POST /api/login` | Accept `customer_id` and `last4`. Return `token`, `customer_id`, and `name` on success. Use the same 401 message for an unknown ID and wrong digits. |
| `POST /api/logout` | Require a valid bearer token, invalidate it, and return `{"ok": true}`. |
| `POST /api/chat` | Require a valid bearer token and accept `chat_id` and `message`. Return `chat_id`, `reply`, `sources`, and `ticket`. |
| `GET /api/tickets` | Require a valid bearer token and return `{"tickets": [...]}` from `desk.for_customer`. |

- Resolve the customer from the bearer token before chat and ticket operations. Configure CORS for the specified frontend origin. Keep auth state and the documented per-customer message and login limits within the app.
- Initialize default model and vector services through the existing configuration factories. Use the configured Qdrant collection and minimum score. Injected services take precedence.
- For eligible input, run `detect_handover(message)` before the agent turn, using the existing safety and legal vocabulary and the brief’s explicit human-request phrases. Create the ticket through the same desk and append its number, status, and “Our team replies within 24 hours.” Feature 6 can replace the temporary handover implementation and desk with its public services.
- Record login at the API boundary and customer messages and tool calls through the shared logging path. Preserve the original staff API route shapes, streaming, approval behavior, and startup command.

## 5. Screens

Feature 5 provides the customer API. The customer web screens are covered by Feature 7.

## 6. Test plan

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_A1a_login_accepts_correct_digits_and_uses_one_error` | A1-a | `tests/test_customer_api.py` |
| `test_A2a_login_issues_distinct_tokens_and_logout_invalidates_them` | A2-a | `tests/test_customer_api.py` |
| `test_A3a_order_identity_comes_from_the_session` | A3-a | `tests/test_customer_api.py` |
| `test_A4a_agent_exposes_exactly_eight_tools` | A4-a | `tests/test_customer_agent.py` |
| `test_A5a_agent_answers_in_roman_urdu_from_help` | A5-a | `tests/test_customer_agent.py` |
| `test_A5b_help_miss_offers_a_ticket_without_guessing` | A5-b | `tests/test_customer_agent.py` |
| `test_A6a_history_is_isolated_by_customer_and_chat` | A6-a | `tests/test_customer_agent.py` |
| `test_A7a_foreign_and_unknown_orders_look_the_same` | A7-a | `tests/test_customer_api.py` |
| `test_A8a_customer_routes_list_only_session_customer_tickets` | A8-a | `tests/test_customer_api.py` |
| `test_A9a_chat_returns_current_help_sources_without_a_ticket` | A9-a | `tests/test_customer_api.py` |
| `test_A9b_chat_returns_the_handover_ticket_and_reply_time` | A9-b | `tests/test_customer_api.py` |
| `test_A10a_protected_routes_require_tokens_and_use_configured_origin` | A10-a | `tests/test_customer_api.py` |
| `test_A11a_help_failure_offers_a_ticket_and_preserves_health` | A11-a | `tests/test_customer_api.py` |
| `test_A11b_order_tool_failure_offers_a_ticket_without_guessing` | A11-b | `tests/test_customer_api.py` |
| `test_A12a_customer_logs_mask_pii_and_omit_session_tokens` | A12-a | `tests/test_customer_api.py` |

Use the supplied customers and help passages, a scripted model, deterministic help responses, an injected fake desk, temporary logs, and FastAPI `TestClient`. Check the model’s messages and instructions where relevant so a scripted final reply alone cannot satisfy a grounding or isolation test. For browser origin coverage, assert the CORS headers on allowed and disallowed requests rather than treating CORS as bearer authentication.

## 7. Risks

- The existing staff API and customer API both need factory entry points. Separate them so customer startup does not expose staff routes, and retain existing staff regression checks.
- Wrong-customer data can leak through lookups, tool arguments, logs, or shared chat state. Verify the session is used at each boundary and inspect the messages sent to the model.
- A scripted model can make a response test pass even if a tool was ignored. Assert the tool call and the current-turn data where the criterion depends on them.
- A ticket adapter is needed before Feature 6. Keep it app-local and behind the documented desk interface so the persistent desk can replace it.
