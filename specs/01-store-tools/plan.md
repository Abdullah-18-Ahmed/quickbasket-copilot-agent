# Plan: Store tools and privacy

- Spec: specs/01-store-tools/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach
- Build Feature 1 in plain Python with no AI or model calls, reading `data/orders.json` and `data/products.json` without changing them.
- `copilot/safety.py` holds `mask_pii(text)`; `copilot/store.py` holds `normalize_order_id(text)` and `Store`, with each store loading its own data and keeping its own ticket/refund lists and counters.
- `Store(data_dir="data", today=None)` uses `store_today()` when `today` is `None`; all refund checks share one set of R7 to R13 rules, and `store.issue_refund` re-checks them before recording anything.
- Refused operations return the specified refusal shape and never change stored records or numbering.
- Follow TECH-REQUIREMENTS section 4 names, input names and output shapes exactly; write tests in `tests/test_store.py` before the matching implementation.

## 2. Files
| File | New or changed | What it does |
|---|---|---|
| `copilot/safety.py` | New | Provides `mask_pii(text)` for R4 and R5. No model or AI. |
| `copilot/store.py` | New | Provides `normalize_order_id(text)`, `Store(data_dir="data", today=None)` and the store methods for R1 to R18. |
| `tests/test_store.py` | New | 77 tests, one for every acceptance criterion R1-a to R18-b. No network and no `.env`. |
| `specs/01-store-tools/spec.md` | Changed in the last task | Status changes from `Checked` to `Done` after all tests pass. |

## 3. Data
- Orders are loaded per `Store` from `data/orders.json` and kept read-only. Lookup returns the contract shape with `phone` masked per R3 and `note` masked per R4 and R5. Example result for `QB-1001`:
  `{"order_id": "QB-1001", "customer_name": "Ayesha Siddiqui", "phone": "0300-*****67", "area": "Gulshan-e-Iqbal", "note": "", "status": "delivered", "placed_on": "2026-12-19", "delivered_on": "2026-12-20", "items": [{"sku": "F-102", "name": "Fresh milk (1 litre)", "category": "fresh", "qty": 2, "price": 260, "line_total": 520}, {"sku": "G-201", "name": "Basmati rice (5 kg)", "category": "grocery", "qty": 1, "price": 2350, "line_total": 2350}], "delivery_fee": 150, "total": 3020}`
- Products are loaded per `Store` from `data/products.json` and kept read-only. Each search result has `{"sku", "name", "category", "price", "in_stock"}`.
- Each `Store` starts with its own empty tickets and refunds lists and its own counters starting at 1. Ticket example: `{"ticket_id": "T-0001", "summary": "Customer asked about a refund", "category": "refund", "priority": "normal", "order_id": "QB-1001"}`. Refund example: `{"refund_id": "RF-0001", "order_id": "QB-1001", "sku": "F-102", "reason": "damaged", "amount": 520}`.
- No module-level mutable data; two `Store` instances share nothing.

## 4. Functions
| Function | Input | Output | Rules |
|---|---|---|---|
| `mask_pii(text)` | `text: str` | The same text with personal data replaced by `[PHONE]`, `[CNIC]`, `[EMAIL]` or `[CARD]`; everything else unchanged. | R4, R5 |
| `normalize_order_id(text)` | `text: str` | `"QB-1001"` or `None` if it is not an order ID. | R1 |
| `Store(data_dir="data", today=None)` | `data_dir: str = "data"`; `today: str | None = None` | A store with its own empty tickets and refunds; uses `store_today()` when `today` is `None`. | R11, R18 |
| `store.get_order(order_id)` | `order_id: str` | Dict with `order_id`, `customer_name`, `phone`, `area`, `note`, `status`, `placed_on`, `delivered_on`, `items` (each with `sku`, `name`, `category`, `qty`, `price`, `line_total`), `delivery_fee`, `total`; phone masked per R3 and note masked per R4/R5; or `None`. | R1 to R5 |
| `store.find_products(query)` | `query: str` | List of at most 5 dicts with `sku`, `name`, `category`, `price`, `in_stock`; empty list for an empty search. | R6 |
| `store.check_refund(order_id, sku, reason)` | `order_id: str`, `sku: str`, `reason: str` | `{"eligible": bool, "amount": int, "message": str}`; amount is 0 when not eligible. | R7 to R13 |
| `store.issue_refund(order_id, sku, reason)` | `order_id: str`, `sku: str`, `reason: str` | `{"ok": True, "refund_id": "RF-0001", "amount": int}` or `{"ok": False, "error": str}`. | R7 to R14 |
| `store.create_ticket(summary, category, priority, order_id=None)` | `summary: str`, `category: str`, `priority: str`, `order_id: str | None = None` | `{"ok": True, "ticket_id": "T-0001"}` or `{"ok": False, "error": str}`. | R1, R15 to R17 |
| `store.list_tickets()` | None | List of dicts with `ticket_id`, `summary`, `category`, `priority`, `order_id`. | R15 to R18 |
| `store.list_refunds()` | None | List of dicts with `refund_id`, `order_id`, `sku`, `reason`, `amount`. | R14, R18 |

## 5. Screens
None. Feature 1 is plain Python with no screens, chat or CLI. Results are returned in the exact shapes above for Features 2 and 3 to use.

## 6. Test plan
| Test name | Checks criterion | Test file |
|---|---|---|
| `test_R1a_lowercase_without_dash` | R1-a | `tests/test_store.py` |
| `test_R1b_space_instead_of_dash` | R1-b | `tests/test_store.py` |
| `test_R1c_hash_prefix_is_accepted` | R1-c | `tests/test_store.py` |
| `test_R1d_five_digits_is_not_an_order_id` | R1-d | `tests/test_store.py` |
| `test_R2a_order_returns_lines_and_masked_phone` | R2-a | `tests/test_store.py` |
| `test_R2b_unknown_order_returns_none` | R2-b | `tests/test_store.py` |
| `test_R3a_phone_shows_first_four_and_last_two` | R3-a | `tests/test_store.py` |
| `test_R4a_order_note_hides_brother_phone` | R4-a | `tests/test_store.py` |
| `test_R5a_note_phone_becomes_phone_label` | R5-a | `tests/test_store.py` |
| `test_R5b_note_email_becomes_email_label` | R5-b | `tests/test_store.py` |
| `test_R5c_cnic_masked_and_other_text_kept` | R5-c | `tests/test_store.py` |
| `test_R5d_grouped_card_is_masked` | R5-d | `tests/test_store.py` |
| `test_R5e_phone_formats_are_all_masked` | R5-e | `tests/test_store.py` |
| `test_R5f_card_starting_03_is_masked_as_card` | R5-f | `tests/test_store.py` |
| `test_R6a_search_by_name_rice` | R6-a | `tests/test_store.py` |
| `test_R6b_search_by_sku_is_case_insensitive` | R6-b | `tests/test_store.py` |
| `test_R6c_search_shows_out_of_stock` | R6-c | `tests/test_store.py` |
| `test_R6d_four_matches_is_below_search_limit` | R6-d | `tests/test_store.py` |
| `test_R6e_five_matches_is_at_search_limit` | R6-e | `tests/test_store.py` |
| `test_R6f_six_matches_returns_at_most_five` | R6-f | `tests/test_store.py` |
| `test_R6g_empty_search_returns_nothing` | R6-g | `tests/test_store.py` |
| `test_R7a_delivered_order_is_refundable` | R7-a | `tests/test_store.py` |
| `test_R7b_out_for_delivery_order_is_not_refundable` | R7-b | `tests/test_store.py` |
| `test_R7c_cancelled_order_is_not_refundable` | R7-c | `tests/test_store.py` |
| `test_R8a_sku_in_order_is_case_insensitive` | R8-a | `tests/test_store.py` |
| `test_R8b_sku_not_in_order_is_refused` | R8-b | `tests/test_store.py` |
| `test_R9a_wrong_item_text_maps_to_wrong_item` | R9-a | `tests/test_store.py` |
| `test_R9b_changed_mind_dash_maps_to_changed_mind` | R9-b | `tests/test_store.py` |
| `test_R9c_unknown_reason_is_refused` | R9-c | `tests/test_store.py` |
| `test_R10a_fresh_damaged_is_eligible` | R10-a | `tests/test_store.py` |
| `test_R10b_grocery_wrong_item_is_eligible` | R10-b | `tests/test_store.py` |
| `test_R10c_household_missing_is_eligible` | R10-c | `tests/test_store.py` |
| `test_R10d_electronics_damaged_is_eligible` | R10-d | `tests/test_store.py` |
| `test_R10e_fresh_expired_is_eligible` | R10-e | `tests/test_store.py` |
| `test_R10f_grocery_expired_is_eligible` | R10-f | `tests/test_store.py` |
| `test_R10g_household_expired_is_refused` | R10-g | `tests/test_store.py` |
| `test_R10h_electronics_expired_is_refused` | R10-h | `tests/test_store.py` |
| `test_R10i_electronics_not_working_is_eligible` | R10-i | `tests/test_store.py` |
| `test_R10j_fresh_not_working_is_refused` | R10-j | `tests/test_store.py` |
| `test_R10k_grocery_not_working_is_refused` | R10-k | `tests/test_store.py` |
| `test_R10l_household_not_working_is_refused` | R10-l | `tests/test_store.py` |
| `test_R10m_grocery_changed_mind_is_eligible` | R10-m | `tests/test_store.py` |
| `test_R10n_household_changed_mind_is_eligible` | R10-n | `tests/test_store.py` |
| `test_R10o_fresh_changed_mind_is_refused` | R10-o | `tests/test_store.py` |
| `test_R10p_electronics_changed_mind_is_refused` | R10-p | `tests/test_store.py` |
| `test_R11a_fresh_day_0_is_eligible` | R11-a | `tests/test_store.py` |
| `test_R11b_fresh_day_1_is_eligible` | R11-b | `tests/test_store.py` |
| `test_R11c_fresh_day_2_is_too_late` | R11-c | `tests/test_store.py` |
| `test_R11d_other_day_6_is_eligible` | R11-d | `tests/test_store.py` |
| `test_R11e_other_day_7_is_eligible` | R11-e | `tests/test_store.py` |
| `test_R11f_other_day_8_is_too_late` | R11-f | `tests/test_store.py` |
| `test_R12a_refund_is_quantity_times_price_not_fee` | R12-a | `tests/test_store.py` |
| `test_R12b_second_line_refund_uses_line_price` | R12-b | `tests/test_store.py` |
| `test_R13a_first_refund_for_line_succeeds` | R13-a | `tests/test_store.py` |
| `test_R13b_second_refund_for_same_line_is_refused` | R13-b | `tests/test_store.py` |
| `test_R14a_issue_refund_starts_at_rf_0001` | R14-a | `tests/test_store.py` |
| `test_R14b_issue_refund_rechecks_delivered_status` | R14-b | `tests/test_store.py` |
| `test_R14c_issue_refund_rechecks_time_limit` | R14-c | `tests/test_store.py` |
| `test_R14d_next_valid_refund_is_rf_0002` | R14-d | `tests/test_store.py` |
| `test_R15a_ticket_with_existing_order_is_recorded` | R15-a | `tests/test_store.py` |
| `test_R15b_ticket_without_order_is_allowed` | R15-b | `tests/test_store.py` |
| `test_R15c_one_character_summary_is_allowed` | R15-c | `tests/test_store.py` |
| `test_R15d_199_character_summary_is_allowed` | R15-d | `tests/test_store.py` |
| `test_R15e_200_character_summary_is_allowed` | R15-e | `tests/test_store.py` |
| `test_R15f_empty_summary_is_refused` | R15-f | `tests/test_store.py` |
| `test_R15g_201_character_summary_is_refused` | R15-g | `tests/test_store.py` |
| `test_R15h_unknown_order_for_ticket_is_refused` | R15-h | `tests/test_store.py` |
| `test_R15i_ticket_order_id_is_normalized` | R15-i | `tests/test_store.py` |
| `test_R16a_valid_category_and_priority_are_accepted` | R16-a | `tests/test_store.py` |
| `test_R16b_unknown_category_is_refused` | R16-b | `tests/test_store.py` |
| `test_R16c_capitalized_category_is_refused` | R16-c | `tests/test_store.py` |
| `test_R16d_unknown_priority_is_refused` | R16-d | `tests/test_store.py` |
| `test_R17a_first_ticket_is_t_0001` | R17-a | `tests/test_store.py` |
| `test_R17b_second_ticket_is_t_0002` | R17-b | `tests/test_store.py` |
| `test_R17c_refused_ticket_does_not_use_a_number` | R17-c | `tests/test_store.py` |
| `test_R18a_new_stores_start_empty` | R18-a | `tests/test_store.py` |
| `test_R18b_stores_keep_separate_records_and_numbers` | R18-b | `tests/test_store.py` |

## 7. Risks
- **Day counting off by one:** tests R11-a to R11-f cover days 0, 1, 2, 6, 7 and 8 explicitly.
- **PII over-masked or under-masked:** R5-f checks a card starting with `03`; R5-c and R5-d check that order IDs, prices and ordinary words stay unchanged.
- **Refused actions changing state or numbers:** R13-b, R14-b, R14-c, R15-f, R15-g, R15-h, R16-b, R16-c, R16-d and R17-c check that no record or number is added.
- **Check and issue rules drifting apart:** one shared rule path is used by `store.check_refund` and `store.issue_refund`; R14 tests call `store.issue_refund` directly.
- **Stores sharing state:** each `Store` owns its data and counters; R18 tests two separate stores.
- **Contract mismatch:** return keys and types follow TECH-REQUIREMENTS section 4 exactly; tests pass `today="2026-12-21"` and need no network or `.env`.
