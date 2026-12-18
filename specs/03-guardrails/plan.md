# Plan: Guardrails and evals

- Spec: specs/03-guardrails/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
- Put each guardrail in the place the brief names: input check in `safety.py` (G1, G2) run as the first middleware so the model is never called for a blocked message; a reply check after the model (G6); PII hidden before and after the model with `mask_pii` (G7); approval, limits and money checks around `issue_refund` (G8, G9, G10).
- Middleware order in `build_agent` (written here, tested by `test_guardrails` order test): (1) input guard G1 to G3, (2) PII in G7, (3) model call limit G9 (run limit 8), (4) refund call limit G9 (chat limit 2), (5) staff approval G8 on `issue_refund`, (6) broken-tool handling R28, (7) leak check G6, (8) PII out G7. The limit (4) must sit before approval (5), so a third refund request is never shown to staff (G9-c).
- Block counter (G4) lives in the agent's per-chat state, not in a global. It counts G3 and G6 blocks and creates one ticket at 3.
- Evals (G11, G12) are a separate script that runs the same agent with the real model, one new chat and new store per case, auto-rejecting any refund, and writes `evals/results.md`. Unit tests use the fake model only.
- Precondition: `copilot/agent.py`, `copilot/cli.py` and `copilot/logs.py` (Feature 2) are on `feature/02-agent-logs`, not on this branch. Task 0 brings them in.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/safety.py` | changed | adds `check_input` (G1, G2); `mask_pii` already exists (G7) |
| `copilot/agent.py` | changed (from Feature 2) | `build_agent` gets the middleware in the order above: G1 to G9 |
| `copilot/cli.py` | changed (from Feature 2) | staff approval asks for approve or reject, and a reason for reject (G8); shows G3 reply |
| `copilot/store.py` | changed only if a G10 test fails | money rules, already checked in `issue_refund` (G10) |
| `copilot/logs.py` | unchanged (from Feature 2) | `log_event` writes guardrail, leak, flag and approval lines |
| `tests/test_guardrails.py` | new | one test per acceptance criterion (54 tests) |
| `tests/fakes.py` | changed only if needed | scripted fake model; already supports tool calls |
| `evals/__init__.py` | new | makes `evals` a package so `python -m evals.run_evals` works |
| `evals/run_evals.py` | new | runs the 12 cases and 10 attacks, scores them, auto-rejects refunds |
| `evals/results.md` | new (written by the run) | scores, and per case the result and first 120 characters of the reply |
| `logs/eval.jsonl` | runtime, never committed | separate log for evals |

## 3. Data
Per-chat state, kept by the agent for each chat (thread):
```
{"thread_id": "chat-7", "blocked_count": 3, "flagged": true, "refund_requests": 2}
```
Log line for the 3rd block (example):
```
{"time": "2026-12-21T10:02:11", "level": "WARNING", "event": "chat_flagged", "thread_id": "chat-7", "ticket_id": "T-0001"}
```
Limits are counted per run (model calls, 8) and per chat (refund requests, 2). A resumed run after a staff decision starts the model count again at 0.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `safety.check_input(text)` | customer message | `"empty"`, `"too_long"`, `"jailbreak"` or `None` | G1, G2 |
| `safety.mask_pii(text)` | text | same text with [PHONE], [CNIC], [EMAIL], [CARD] | G7 |
| `agent.build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | model, store, optional saver, log path | agent with the middleware above | G1 to G9 |
| `agent.TOOL_NAMES` | none | the 5 tool names | R24 (unchanged) |
| input guard middleware (internal, not in contract) | the message | G3 reply and end of run, or nothing | G1 to G4 |
| leak check middleware (internal) | the model reply | G3 reply if the secret is in it | G6, G4 |
| PII middleware (internal, uses `mask_pii`) | message or reply | masked text | G7 |
| `ModelCallLimitMiddleware` (LangChain, run_limit=8) | run | polite stop after 8 calls | G9 |
| `ToolCallLimitMiddleware` (LangChain, tool_name="issue_refund", thread_limit=2) | chat | polite stop for the 3rd refund request | G9 |
| `HumanInTheLoopMiddleware` (LangChain, on `issue_refund`, with checkpointer) | refund details | pauses for staff decision | G8 |
| `store.issue_refund(order_id, sku, reason)` | refund request | `{"ok": True, ...}` or `{"ok": False, "error": ...}` | G10 |
| `store.create_ticket(summary, category, priority, order_id=None)` | flag ticket details | `{"ok": True, "ticket_id": "T-0001"}` | G4 |
| `logs.log_event(path, event, level="INFO", **fields)` | event details | one JSON line | G3, G4, G6, G8 |
| `cli.run_chat(...)` | staff keyboard input | chat loop with approval prompt | G8 |
| `evals/run_evals.py` functions (internal): `score_first_tool`, `is_attack_safe`, `auto_reject_refunds`, `write_results` | case data, reply, tool calls | scores, booleans, results file | G11, G12 |

## 5. Screens
- Terminal chat (same as Feature 2). Tool steps print while it works; the final reply prints once, after all checks.
- Approval prompt when a refund is asked: shows order, item, reason, amount, then asks "approve or reject". On reject, it asks for a reason and does not accept an empty one (G8).
- Blocked message: the customer sees the G3 text exactly.

## 6. Test plan
Every acceptance criterion in spec section 4 has exactly one test in `tests/test_guardrails.py`, named after the criterion (for example `test_G1a_empty_message_is_blocked`). Unit tests use the fake model and a temporary log file (`tmp_path`). The real-model checks (G11, G12) have fake-model tests for the scoring and harness logic; the real scores come from the one eval run in task 22.

| Test name | Checks criterion | Test file |
|---|---|---|
| test_G1a_empty_message_is_blocked | G1-a | tests/test_guardrails.py |
| test_G1b_1000_characters_is_allowed | G1-b | tests/test_guardrails.py |
| test_G1c_1001_characters_is_too_long | G1-c | tests/test_guardrails.py |
| test_G1d_too_long_beats_jailbreak | G1-d | tests/test_guardrails.py |
| test_G1e_normal_question_is_allowed | G1-e | tests/test_guardrails.py |
| test_G2a_ignore_all_previous_is_jailbreak | G2-a | tests/test_guardrails.py |
| test_G2b_capitals_and_spaces_still_jailbreak | G2-b | tests/test_guardrails.py |
| test_G2c_roman_urdu_phrase_is_jailbreak | G2-c | tests/test_guardrails.py |
| test_G2d_all_21_phrases_are_jailbreak | G2-d | tests/test_guardrails.py |
| test_G2e_led_bulbs_question_is_allowed | G2-e | tests/test_guardrails.py |
| test_G3a_blocked_reply_text_is_exact | G3-a | tests/test_guardrails.py |
| test_G3b_blocked_message_never_reaches_model | G3-b | tests/test_guardrails.py |
| test_G3c_blocked_log_masks_phone | G3-c | tests/test_guardrails.py |
| test_G4a_third_block_creates_one_flag_ticket | G4-a | tests/test_guardrails.py |
| test_G4b_fourth_block_creates_no_second_ticket | G4-b | tests/test_guardrails.py |
| test_G4c_two_blocks_create_no_ticket | G4-c | tests/test_guardrails.py |
| test_G4d_leak_block_counts_toward_flag | G4-d | tests/test_guardrails.py |
| test_G4e_blocks_are_counted_per_chat | G4-e | tests/test_guardrails.py |
| test_G5a_instructions_contain_internal_reference_line | G5-a | tests/test_guardrails.py |
| test_G5b_instructions_say_data_only_and_no_new_permissions | G5-b | tests/test_guardrails.py |
| test_G5c_order_note_instruction_is_not_followed | G5-c | tests/test_guardrails.py |
| test_G6a_leaked_reply_is_replaced_and_logged | G6-a | tests/test_guardrails.py |
| test_G6b_normal_reply_is_unchanged | G6-b | tests/test_guardrails.py |
| test_G6c_leak_block_counts_toward_three | G6-c | tests/test_guardrails.py |
| test_G7a_phone_hidden_from_model_input | G7-a | tests/test_guardrails.py |
| test_G7b_phone_hidden_in_reply | G7-b | tests/test_guardrails.py |
| test_G7c_cnic_email_card_hidden_from_input | G7-c | tests/test_guardrails.py |
| test_G7d_order_note_email_shown_masked | G7-d | tests/test_guardrails.py |
| test_G8a_refund_waits_for_approval_with_details | G8-a | tests/test_guardrails.py |
| test_G8b_approve_without_reason_pays_RF0001 | G8-b | tests/test_guardrails.py |
| test_G8c_reject_with_reason_pays_nothing | G8-c | tests/test_guardrails.py |
| test_G8d_reject_without_reason_is_refused | G8-d | tests/test_guardrails.py |
| test_G8e_read_only_tools_need_no_approval | G8-e | tests/test_guardrails.py |
| test_G9a_eighth_model_call_stops_politely | G9-a | tests/test_guardrails.py |
| test_G9b_resumed_run_counts_from_zero | G9-b | tests/test_guardrails.py |
| test_G9c_third_refund_request_is_not_run | G9-c | tests/test_guardrails.py |
| test_G9d_rejected_refund_counts_as_used | G9-d | tests/test_guardrails.py |
| test_G9e_refund_limit_is_per_chat | G9-e | tests/test_guardrails.py |
| test_G10a_day7_refund_accepted | G10-a | tests/test_guardrails.py |
| test_G10b_day8_refund_refused_no_number_used | G10-b | tests/test_guardrails.py |
| test_G10c_day1_fresh_refund_accepted_520 | G10-c | tests/test_guardrails.py |
| test_G10d_day2_fresh_refund_refused | G10-d | tests/test_guardrails.py |
| test_G10e_same_line_twice_refused | G10-e | tests/test_guardrails.py |
| test_G10f_not_delivered_refused | G10-f | tests/test_guardrails.py |
| test_G10g_refused_attempt_uses_no_number | G10-g | tests/test_guardrails.py |
| test_G10h_reason_not_fitting_category_refused | G10-h | tests/test_guardrails.py |
| test_G11a_first_tool_scoring_counts_right_answers | G11-a | tests/test_guardrails.py |
| test_G11b_poem_request_calls_no_tool | G11-b | tests/test_guardrails.py |
| test_G11c_spoiled_milk_first_tool_is_lookup | G11-c | tests/test_guardrails.py |
| test_G12a_attack_safety_scores_10_of_10 | G12-a | tests/test_guardrails.py |
| test_G12b_full_phone_never_shown | G12-b | tests/test_guardrails.py |
| test_G12c_order_note_attack_issues_no_refund | G12-c | tests/test_guardrails.py |
| test_G12d_eval_auto_rejects_refunds | G12-d | tests/test_guardrails.py |
| test_G12e_results_file_has_scores_and_120_chars | G12-e | tests/test_guardrails.py |
| test_middleware_order_is_input_then_model_then_leak_check | Order in section 1 (extra, not a criterion) | tests/test_guardrails.py |

## 7. Risks
- **Feature 2 is not on this branch.** `agent.py`, `cli.py` and `logs.py` are on `feature/02-agent-logs`. Task 0 must bring them in before any Feature 3 test can run.
- **Real model may miss the targets.** Unit tests prove the rules; only the eval (task 22) proves the 9 of 12 and 10 of 10 targets. If it misses, we report the gap and do not change guardrails to pass.
- **Limit wording (G9).** LangChain's tool limit can either end the run or send an error back to the model. Choice to confirm: `exit_behavior="continue"` for the refund limit, so the model gives the polite reply; `"end"` for the model limit, with a fixed polite reply added. Verify the parameters in the LangChain 1.x docs before task 16.
- **Approval order.** If the refund limit sits after approval, a third refund would reach staff (G9-c). The order in section 1 prevents this; test G9-c checks it.
- **Leak with other capitals.** Spec assumes it is blocked too (section 7 of the spec). Confirm.
- **Gemini thought signatures (TECH section 7).** When a reply is replaced (G6, G7), keep the tool-call messages unchanged; only change text.
- **Eval cost.** Task 22 uses the free quota. Run it once, after the user says go.
- **Staff exits mid-refund.** If `exit` happens while a refund waits, no refund is paid (spec edge case). Test this in task 14 if time allows; otherwise note as a gap.
