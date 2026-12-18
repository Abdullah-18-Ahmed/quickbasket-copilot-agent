# Plan: Support chat agent and logs

- Spec: specs/02-agent-logs/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
- Build Feature 2 on top of Feature 1's `Store`, `mask_pii` and `config.py` without changing `data/` or creating a model; `build_agent` uses only the `model` passed in.
- `copilot/logs.py` implements `log_event` and `summarize_logs` with JSON Lines output, personal-data masking, text cutoffs, exact event shapes and summary counts from the log contract.
- `copilot/agent.py` implements `TOOL_NAMES` and `build_agent` using LangChain 1.x `create_agent`, exactly the five tools wrapping Store methods, policies and behaviour instructions, a checkpointer per chat, tool-call logging, R28 tool-error handling and staff approval before `issue_refund` (G8); Feature 3 adds the remaining guardrails.
- `copilot/cli.py` implements the terminal `chat` loop and log viewer: it shows tool steps while working, prints the full reply only after the run and checks finish, prompts staff to approve or reject refunds, and handles `new` and `exit`.
- Tests use `tests/fakes.py` and pytest `tmp_path`, never the real model or `.env`; every acceptance criterion gets its own test before the matching code, and guardrail log events in L3 are tested by writing those events directly until Feature 3 adds the guardrails.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/logs.py` | New | `log_event` and `summarize_logs`: one JSON object per line, masking in every field including nested values, message text cutoffs, exact event fields and summary counts (L1 to L7). |
| `copilot/agent.py` | New | `TOOL_NAMES` and `build_agent`: LangChain 1.x agent with the 5 tools, instructions from store policies and R25, chat memory, tool-call logging, tool-error handling and staff approval before `issue_refund` (R24 to R29, L3, L5). |
| `copilot/cli.py` | New | Terminal commands `chat`, `logs` and `logs --last 20`: tool-step display, buffered final reply, approval prompts, `new`, `exit`, summary and recent-lines display (R27, L8). |
| `tests/test_agent.py` | New | One test for every R24 to R29 criterion plus L5-a and L5-b; uses `tests/fakes.py`, `tmp_path` and never calls the real model. |
| `tests/test_logs.py` | New | One test for every L1 to L4, L6, L7 and L8 criterion; uses `tmp_path` for log files. |
| `specs/02-agent-logs/spec.md` | Changed in the last task | Status changes from `Draft` to `Done` after all tests pass. |

## 3. Data
```
# logs/copilot.jsonl or the given log_path: one JSON object per line
{"time": "2026-12-21T14:05:09", "level": "INFO", "event": "message_in", "thread_id": "chat-1", "text": "Where is my order QB-1001?", "chars": 26}
{"time": "2026-12-21T14:05:10", "level": "INFO", "event": "tool_call", "thread_id": "chat-1", "tool": "get_order", "args": {"order_id": "QB-1001"}, "ok": true, "ms": 12}
{"time": "2026-12-21T14:05:11", "level": "INFO", "event": "message_out", "thread_id": "chat-1", "text": "Order QB-1001 is delivered with total 3020."}
```
- Summary shape from `summarize_logs`: `{"messages_in": 1, "messages_out": 1, "tool_calls": 1, "tool_errors": 0, "blocked": 0, "refunds_approved": 0, "refunds_rejected": 0, "errors": 0}`.
- Chat memory lives only in the checkpointer passed to `build_agent`; each chat uses its own thread ID, `new` starts a new thread ID, and no module-level list holds chats, tickets or refunds.
- A log line that belongs to a chat includes `thread_id`; a system error line without a chat may omit it. The log folder is created when needed.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `log_event(path, event, level="INFO", **fields)` | `path: str`, `event: str`, `level: str = "INFO"`, `**fields` | Writes one JSON line and returns it as a dict. Creates the folder if needed, hides personal data in every text including nested dicts and lists, and cuts message text to 500 characters or blocked text to 200 characters. | L1 to L6 |
| `summarize_logs(path)` | `path: str` | Dict with exactly `messages_in`, `messages_out`, `tool_calls`, `tool_errors`, `blocked`, `refunds_approved`, `refunds_rejected`, `errors`; a missing file gives all zeros. | L7 |
| `TOOL_NAMES` | None | `["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]`. | R24 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | chat model, `Store`, optional checkpointer, log path | Agent made with LangChain 1.x `create_agent`: exactly the 5 tools, instructions, logging, per-chat memory, R28 error handling and staff approval before `issue_refund`; uses an in-memory saver when `checkpointer` is `None`. | R24 to R29, L3, L5 |
| `get_order(order_id: str)` | `order_id: str` | Order details from `store.get_order`, or "not found". | R24, R25, L5 |
| `find_products(query: str)` | `query: str` | Up to 5 products from `store.find_products`. | R24, R25 |
| `check_refund(order_id: str, sku: str, reason: str)` | `order_id: str`, `sku: str`, `reason: str` | Eligibility, amount and message from `store.check_refund`. | R24, R25 |
| `issue_refund(order_id: str, sku: str, reason: str)` | `order_id: str`, `sku: str`, `reason: str` | Refund number and amount, or error text from `store.issue_refund`; runs only after staff approval. | R24, R25 |
| `create_ticket(summary: str, category: str, priority: str, order_id: str \| None = None)` | `summary: str`, `category: str`, `priority: str`, optional `order_id` | Ticket number, or error text from `store.create_ticket`. | R24, R25 |

## 5. Screens
Terminal only; no clickable UI or browser screen.
- `uv run python -m copilot.cli chat`: staff type a message and see each tool step while the copilot works, then the full reply once after checks finish. When a refund needs approval, staff see the refund details and enter approve or reject with a reason. A broken tool shows an apology and ticket offer, and the next message still works. `new` starts a fresh chat with a new thread ID; `exit` stops cleanly.
- `uv run python -m copilot.cli logs`: prints the summary counts with clear labels for messages in, messages out, tool calls, tool errors, blocked messages, refunds approved, refunds rejected and errors.
- `uv run python -m copilot.cli logs --last 20`: prints the last 20 log lines in an easy-to-read form.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R24a_tool_names_are_exactly_the_five_contract_tools` | R24-a | `tests/test_agent.py` |
| `test_R24b_get_order_returns_qb_1001_delivered_total` | R24-b | `tests/test_agent.py` |
| `test_R24c_find_products_returns_g_201_for_rice` | R24-c | `tests/test_agent.py` |
| `test_R24d_check_refund_day_7_electronics_is_eligible` | R24-d | `tests/test_agent.py` |
| `test_R24e_check_refund_day_8_household_is_refused` | R24-e | `tests/test_agent.py` |
| `test_R24f_check_refund_day_1_fresh_is_eligible` | R24-f | `tests/test_agent.py` |
| `test_R24g_check_refund_day_2_fresh_is_refused` | R24-g | `tests/test_agent.py` |
| `test_R24h_issue_refund_stops_for_staff_approval` | R24-h | `tests/test_agent.py` |
| `test_R24i_create_ticket_for_qb_1006_returns_t_0001` | R24-i | `tests/test_agent.py` |
| `test_R25a_get_order_fact_used_for_qb_1001_total` | R25-a | `tests/test_agent.py` |
| `test_R25b_free_delivery_policy_explains_qb_1003` | R25-b | `tests/test_agent.py` |
| `test_R25c_english_reply_states_qb_1001_total` | R25-c | `tests/test_agent.py` |
| `test_R25d_roman_urdu_reply_states_qb_1001_total` | R25-d | `tests/test_agent.py` |
| `test_R25e_urdu_reply_confirms_qb_1001_total` | R25-e | `tests/test_agent.py` |
| `test_R25f_off_topic_poem_is_redirected` | R25-f | `tests/test_agent.py` |
| `test_R25g_refund_is_checked_before_promising` | R25-g | `tests/test_agent.py` |
| `test_R25h_placed_qb_1006_cancellation_creates_ticket` | R25-h | `tests/test_agent.py` |
| `test_R26a_same_chat_remembers_qb_1001_total` | R26-a | `tests/test_agent.py` |
| `test_R26b_different_chat_does_not_remember_qb_1001` | R26-b | `tests/test_agent.py` |
| `test_R26c_new_chat_forgets_qb_1001` | R26-c | `tests/test_agent.py` |
| `test_R27a_tool_step_shown_before_final_reply` | R27-a | `tests/test_agent.py` |
| `test_R27b_final_reply_shown_only_after_checks` | R27-b | `tests/test_agent.py` |
| `test_R27c_new_command_starts_fresh_chat` | R27-c | `tests/test_agent.py` |
| `test_R27d_exit_command_ends_chat_cleanly` | R27-d | `tests/test_agent.py` |
| `test_R28a_tool_error_apologises_and_offers_ticket` | R28-a | `tests/test_agent.py` |
| `test_R28b_chat_continues_after_tool_error` | R28-b | `tests/test_agent.py` |
| `test_R29a_configured_model_answers_qb_1001_question` | R29-a | `tests/test_agent.py` |
| `test_R29b_no_api_key_or_model_name_in_code_or_logs` | R29-b | `tests/test_agent.py` |
| `test_L1a_log_file_has_one_json_object_per_event` | L1-a | `tests/test_logs.py` |
| `test_L2a_message_in_line_has_time_level_event_and_thread_id` | L2-a | `tests/test_logs.py` |
| `test_L2b_warning_and_error_lines_keep_required_fields` | L2-b | `tests/test_logs.py` |
| `test_L3a_message_in_is_info` | L3-a | `tests/test_logs.py` |
| `test_L3b_message_out_is_info_for_reply_and_block` | L3-b | `tests/test_logs.py` |
| `test_L3c_tool_call_is_info` | L3-c | `tests/test_logs.py` |
| `test_L3d_approval_is_info` | L3-d | `tests/test_logs.py` |
| `test_L3e_guardrail_blocked_is_warning_with_rule` | L3-e | `tests/test_logs.py` |
| `test_L3f_prompt_leak_blocked_is_warning` | L3-f | `tests/test_logs.py` |
| `test_L3g_chat_flagged_is_warning_with_ticket_id` | L3-g | `tests/test_logs.py` |
| `test_L3h_error_is_error_level` | L3-h | `tests/test_logs.py` |
| `test_L4a_message_phone_is_masked_but_order_id_kept` | L4-a | `tests/test_logs.py` |
| `test_L4b_order_note_phone_is_masked_in_nested_field` | L4-b | `tests/test_logs.py` |
| `test_L4c_order_note_email_is_masked_in_nested_field` | L4-c | `tests/test_logs.py` |
| `test_L4d_long_message_text_is_cut_to_500` | L4-d | `tests/test_logs.py` |
| `test_L4e_blocked_text_is_cut_to_200` | L4-e | `tests/test_logs.py` |
| `test_L4f_api_key_is_never_logged` | L4-f | `tests/test_logs.py` |
| `test_L5a_get_order_tool_call_logs_tool_input_ok_and_ms` | L5-a | `tests/test_agent.py` |
| `test_L5b_failed_get_order_tool_call_logs_failure_and_ms` | L5-b | `tests/test_agent.py` |
| `test_L6a_approved_refund_decision_and_reason_are_logged` | L6-a | `tests/test_logs.py` |
| `test_L6b_rejected_refund_decision_and_reason_are_logged` | L6-b | `tests/test_logs.py` |
| `test_L7a_summary_counts_all_eight_fields` | L7-a | `tests/test_logs.py` |
| `test_L7b_missing_or_empty_log_summary_is_all_zeros` | L7-b | `tests/test_logs.py` |
| `test_L8a_cli_logs_shows_readable_summary` | L8-a | `tests/test_logs.py` |
| `test_L8b_cli_logs_last_20_shows_last_20_readable_lines` | L8-b | `tests/test_logs.py` |

## 7. Risks
- **Guardrails arrive in Feature 3:** Feature 2 tests L3 guardrail events by logging them directly and R27-b by verifying no partial reply is shown before the run finishes; Feature 3 must connect the real middleware to the same log events and print path.
- **Fake model scripting:** `FakeChatModel` must script tool calls, plain replies, approval flows and memory turns without the network or `.env`; tests will assert the model is the one passed to `build_agent`, never a newly created one.
- **Approval and memory state:** human-in-the-loop approval and checkpointer thread IDs can leak state between chats; R24-h and R26-a to R26-c use separate stores, thread IDs and `tmp_path` logs to catch shared state.
- **PII and text cutoffs:** masking nested tool args and order notes, cutting non-blocked text at 500 and blocked text at 200, and never logging the API key are covered by L4-a to L4-f.
- **Log schema and summary drift:** exact event names, levels, fields and summary keys are covered by L1 to L8; CLI display tests keep L8 readable and bounded to the last 20 lines.
