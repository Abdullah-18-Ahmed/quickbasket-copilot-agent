# Plan: Ticket triage

- Spec: specs/04-triage/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
- Add `copilot/triage.py` as a small, store-free module with the Pydantic `TicketTriage` model, plain-Python `apply_priority_rules` and `triage_message`.
- `triage_message` calls `model.with_structured_output(TicketTriage)` once with the customer message, then passes the parsed result and original text to `apply_priority_rules`. It never creates a model and does not create tickets, refunds or order changes.
- `apply_priority_rules` returns a new `TicketTriage`: it enforces R19's `refund` -> `needs_human` rule, R20 order ID precedence, R21/R22 whole-word priority and human rules, and R23 summary flattening and truncation. It never mutates the input and never lowers priority or `needs_human`.
- Reuse `normalize_order_id` from `copilot/store.py` for individual IDs. Private helpers extract valid IDs from the message in order and match whole words/phrases case-insensitively.
- Add the `triage` subcommand to `copilot/cli.py` using `get_model()`, and print one JSON object with the six fields. Existing `chat` and `logs` commands stay unchanged.
- Write tests first in `tests/test_triage.py`; use the existing `FakeChatModel(structured_responses=[...])` and never the real model or `.env`. The CLI test monkeypatches `copilot.cli.get_model` to return the fake.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/triage.py` | New | Defines `TicketTriage`, `apply_priority_rules`, `triage_message`, and private order-ID/whole-word helpers. |
| `copilot/cli.py` | Changed | Adds the `triage "message"` subcommand and prints the six-field JSON result. |
| `tests/test_triage.py` | New | 26 tests, one per acceptance criterion, using only the fake model. |
| `tests/fakes.py` | Unchanged | Reuses the existing `structured_responses` and `with_structured_output` support. |

## 3. Data
No persistent data, no store, no tickets and no refunds are created. The input is one customer message and one structured result. Example result for an urgent refund message about a real order:

```json
{
  "category": "refund",
  "priority": "urgent",
  "language": "english",
  "order_id": "QB-1003",
  "summary": "Customer reports smoke from the kettle in order QB-1003 and wants a refund.",
  "needs_human": true
}
```

`category`, `priority` and `language` use only the values allowed in R19. `order_id` is `QB-1001` form or none. Triage does not read `orders.json` or check whether an order exists.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `TicketTriage` | Six fields: `category`, `priority`, `language`, `order_id` (default none), `summary`, `needs_human` | Pydantic model with exactly those six fields and allowed values | R19, R20, R23 |
| `apply_priority_rules(triage, text)` | `TicketTriage`, customer message text | A new `TicketTriage` after R19 refund-human, R20 order-ID, R21/R22 priority and human rules, and R23 summary rules | R19, R20, R21, R22, R23 |
| `triage_message(text, model)` | Message text and chat model | Calls `model.with_structured_output(TicketTriage)` once, then returns `apply_priority_rules(parsed, text)` | R19 to R23 |
| `python -m copilot.cli triage "message"` | One customer message argument | Prints one JSON object with exactly the six fields | R19 |

## 5. Screens
- Terminal command: `uv run python -m copilot.cli triage "Where is my order QB-1005?"` prints one JSON object with the six fields and no extra prompt or wrapper.
- No chat UI, approval prompt, ticket or refund is shown or created by triage.
- Existing terminal `chat` and `logs` screens are unchanged.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R19a_triage_command_prints_six_field_json` | R19-a: CLI JSON output, category/order/language, model called once | `tests/test_triage.py` |
| `test_R19b_refund_requires_human` | R19-b: refund message sets `needs_human` true for QB-1001 | `tests/test_triage.py` |
| `test_R19c_true_human_and_priority_not_lowered` | R19-c: true `needs_human` and priority are never lowered | `tests/test_triage.py` |
| `test_R19d_day_7_refund_is_refund_and_human` | R19-d: QB-1003 day-7 message is refund and human | `tests/test_triage.py` |
| `test_R19e_day_8_refund_is_refund_and_human` | R19-e: QB-1004 day-8 message is refund and human | `tests/test_triage.py` |
| `test_R19f_day_1_refund_is_refund_and_human` | R19-f: QB-1001 day-1 message is refund and human | `tests/test_triage.py` |
| `test_R19g_day_2_refund_is_refund_and_human` | R19-g: QB-1002 day-2 message is refund and human | `tests/test_triage.py` |
| `test_R20a_message_order_id_fills_missing_model_id` | R20-a: qb1017 fills a missing model ID as QB-1017 | `tests/test_triage.py` |
| `test_R20b_message_order_id_beats_different_model_id` | R20-b: message QB-1017 beats model QB-1005 | `tests/test_triage.py` |
| `test_R20c_model_order_id_normalizes_lowercase_dash` | R20-c: model qb-1017 becomes QB-1017 | `tests/test_triage.py` |
| `test_R20d_model_order_id_normalizes_lowercase_plain` | R20-d: model qb1017 becomes QB-1017 | `tests/test_triage.py` |
| `test_R20e_invalid_model_order_id_becomes_none` | R20-e: model QB-17 becomes none | `tests/test_triage.py` |
| `test_R20f_multiple_message_ids_prefer_matching_model_or_first` | R20-f: matching model ID kept, else first message ID | `tests/test_triage.py` |
| `test_R21a_smoke_makes_urgent_and_human` | R21-a: smoke with QB-1003 gives urgent and human | `tests/test_triage.py` |
| `test_R21b_all_safety_words_make_urgent_and_human` | R21-b: each of the 19 words gives urgent and human | `tests/test_triage.py` |
| `test_R21c_safety_word_fragments_do_not_match` | R21-c: shocked and fireworks do not match shock/fire | `tests/test_triage.py` |
| `test_R21d_roman_urdu_safety_word_overrides_low_priority` | R21-d: aag with QB-1001 overrides low to urgent/human | `tests/test_triage.py` |
| `test_R22a_facebook_makes_high_and_human` | R22-a: Facebook post about QB-1013 gives at least high/human | `tests/test_triage.py` |
| `test_R22b_lawyer_raises_normal_to_high` | R22-b: lawyer raises normal to high and human | `tests/test_triage.py` |
| `test_R22c_all_legal_words_make_at_least_high` | R22-c: each of the 9 words/phrases gives at least high/human | `tests/test_triage.py` |
| `test_R22d_urgent_stays_urgent_with_legal_word` | R22-d: smoke plus social media stays urgent/human | `tests/test_triage.py` |
| `test_R22e_illegal_does_not_match_legal` | R22-e: illegal does not match legal | `tests/test_triage.py` |
| `test_R23a_long_multiline_summary_is_one_line_120` | R23-a: 150-char multiline summary becomes one line <=120 | `tests/test_triage.py` |
| `test_R23b_120_char_summary_unchanged` | R23-b: exactly 120-char summary is unchanged | `tests/test_triage.py` |
| `test_R23c_121_char_summary_cut_to_120` | R23-c: 121-char summary is cut to 120 | `tests/test_triage.py` |
| `test_R23d_summary_newline_becomes_space` | R23-d: newline in QB-1003 summary becomes one space | `tests/test_triage.py` |

## 7. Risks
- Whole-word and whole-phrase matching is easy to get wrong: fragments such as `shocked`, `fireworks` and `illegal` must not trigger, while extra spaces in `social media` must still match. Covered by R21-c and R22-e.
- Extracting several order IDs from free text must keep message order and the model-match preference. Covered by R20-a to R20-f.
- R21 and R22 must compose with `refund` and existing priority: `urgent` stays `urgent`, and true `needs_human` never becomes false. Covered by R19-c, R21-d and R22-d.
- Summary flattening must happen before the 120-character cut. Covered by R23-a to R23-d.
- `triage_message` must make exactly one structured-output model call and must never create a model. The fake model must be used in every test; the CLI test monkeypatches `get_model`.
- The bonus eval category score in TECH-REQUIREMENTS section 9 is not an R19-R23 acceptance criterion. After unit tests pass, a separate eval-runner change can score the 12 normal messages with `triage_message` and update `evals/results.md`.
