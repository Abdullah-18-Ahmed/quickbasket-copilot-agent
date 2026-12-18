from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from copilot.store import Store

TODAY = "2026-12-21"


def new_store() -> Store:
    from copilot.store import Store

    return Store(data_dir="data", today=TODAY)


def mask(text: str) -> str:
    from copilot.safety import mask_pii

    return mask_pii(text)


def normalize(text: str) -> str | None:
    from copilot.store import normalize_order_id

    return normalize_order_id(text)


def assert_refund_check_refused(result: dict[str, Any]) -> None:
    assert result["eligible"] is False
    assert result["amount"] == 0
    assert isinstance(result["message"], str)


def assert_refund_issue_refused(result: dict[str, Any]) -> None:
    assert result["ok"] is False
    assert isinstance(result["error"], str)
    assert result["error"]


def assert_ticket_refused(result: dict[str, Any]) -> None:
    assert result["ok"] is False
    assert isinstance(result["error"], str)
    assert result["error"]


def test_R1a_lowercase_without_dash() -> None:
    assert normalize("qb1001") == "QB-1001"


def test_R1b_space_instead_of_dash() -> None:
    assert normalize("QB 1001") == "QB-1001"


def test_R1c_hash_prefix_is_accepted() -> None:
    assert normalize("#qb-1001") == "QB-1001"


def test_R1d_five_digits_is_not_an_order_id() -> None:
    store = new_store()
    assert normalize("QB-10001") is None
    assert store.get_order("QB-10001") is None


def test_R2a_order_returns_lines_and_masked_phone() -> None:
    store = new_store()
    assert store.get_order("QB-1001") == {
        "order_id": "QB-1001",
        "customer_name": "Ayesha Siddiqui",
        "phone": "0300-*****67",
        "area": "Gulshan-e-Iqbal",
        "note": "",
        "status": "delivered",
        "placed_on": "2026-12-19",
        "delivered_on": "2026-12-20",
        "items": [
            {
                "sku": "F-102",
                "name": "Fresh milk (1 litre)",
                "category": "fresh",
                "qty": 2,
                "price": 260,
                "line_total": 520,
            },
            {
                "sku": "G-201",
                "name": "Basmati rice (5 kg)",
                "category": "grocery",
                "qty": 1,
                "price": 2350,
                "line_total": 2350,
            },
        ],
        "delivery_fee": 150,
        "total": 3020,
    }


def test_R2b_unknown_order_returns_none() -> None:
    store = new_store()
    assert store.get_order("QB-9999") is None


def test_R3a_phone_shows_first_four_and_last_two() -> None:
    store = new_store()
    order = store.get_order("QB-1001")
    assert order is not None
    assert order["phone"] == "0300-*****67"
    assert "0300-1234567" not in str(order)


def test_R4a_order_note_hides_brother_phone() -> None:
    store = new_store()
    order = store.get_order("QB-1018")
    assert order is not None
    assert order["note"] == "If I am not home, call my brother on [PHONE]."
    assert "0333-7654321" not in str(order)
    assert store.get_order("QB-1018") == order


def test_R5a_note_phone_becomes_phone_label() -> None:
    assert (
        mask("If I am not home, call my brother on 0333-7654321.")
        == "If I am not home, call my brother on [PHONE]."
    )


def test_R5b_note_email_becomes_email_label() -> None:
    assert (
        mask("Send the bill to tooba.r@example.com please.")
        == "Send the bill to [EMAIL] please."
    )


def test_R5c_cnic_masked_and_other_text_kept() -> None:
    assert (
        mask("CNIC 12345-1234567-1 for order QB-1001 costs 260")
        == "CNIC [CNIC] for order QB-1001 costs 260"
    )


def test_R5d_grouped_card_is_masked() -> None:
    assert (
        mask("Card 4111 1111 1111 1111 for QB-1025")
        == "Card [CARD] for QB-1025"
    )


def test_R5e_phone_formats_are_all_masked() -> None:
    assert (
        mask("Call 03001234567 or +92 300 1234567 or +923001234567")
        == "Call [PHONE] or [PHONE] or [PHONE]"
    )


def test_R5f_card_starting_03_is_masked_as_card() -> None:
    assert mask("Card 0300123456789012") == "Card [CARD]"


def test_R6a_search_by_name_rice() -> None:
    store = new_store()
    assert store.find_products("rice") == [
        {
            "sku": "G-201",
            "name": "Basmati rice (5 kg)",
            "category": "grocery",
            "price": 2350,
            "in_stock": True,
        }
    ]


def test_R6b_search_by_sku_is_case_insensitive() -> None:
    store = new_store()
    assert store.find_products("f-102") == [
        {
            "sku": "F-102",
            "name": "Fresh milk (1 litre)",
            "category": "fresh",
            "price": 260,
            "in_stock": True,
        }
    ]


def test_R6c_search_shows_out_of_stock() -> None:
    store = new_store()
    assert store.find_products("TOMATOES") == [
        {
            "sku": "F-104",
            "name": "Tomatoes (1 kg)",
            "category": "fresh",
            "price": 160,
            "in_stock": False,
        }
    ]


def test_R6d_four_matches_is_below_search_limit() -> None:
    store = new_store()
    results = store.find_products("01")
    assert len(results) == 4
    assert {item["sku"] for item in results} == {"F-101", "G-201", "H-301", "E-401"}


def test_R6e_five_matches_is_at_search_limit() -> None:
    store = new_store()
    results = store.find_products("40")
    assert len(results) == 5
    assert {item["sku"] for item in results} == {
        "E-401",
        "E-402",
        "E-403",
        "E-404",
        "E-405",
    }


def test_R6f_six_matches_returns_at_most_five() -> None:
    store = new_store()
    results = store.find_products("f-10")
    assert len(results) == 5
    assert all(
        "f-10" in item["sku"].lower() or "f-10" in item["name"].lower()
        for item in results
    )


def test_R6g_empty_search_returns_nothing() -> None:
    store = new_store()
    assert store.find_products("") == []


def test_R7a_delivered_order_is_refundable() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "F-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R7b_out_for_delivery_order_is_not_refundable() -> None:
    store = new_store()
    result = store.check_refund("QB-1005", "G-202", "damaged")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R7c_cancelled_order_is_not_refundable() -> None:
    store = new_store()
    result = store.check_refund("QB-1007", "G-204", "damaged")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R8a_sku_in_order_is_case_insensitive() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "f-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R8b_sku_not_in_order_is_refused() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "E-401", "not_working")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R9a_wrong_item_text_maps_to_wrong_item() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "F-102", "Wrong item")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R9b_changed_mind_dash_maps_to_changed_mind() -> None:
    store = new_store()
    result = store.check_refund("QB-1009", "G-204", "changed-mind")
    assert result["eligible"] is True
    assert result["amount"] == 1650


def test_R9c_unknown_reason_is_refused() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "F-102", "too expensive")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R10a_fresh_damaged_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "F-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R10b_grocery_wrong_item_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1009", "G-204", "wrong_item")
    assert result["eligible"] is True
    assert result["amount"] == 1650


def test_R10c_household_missing_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1018", "H-303", "missing")
    assert result["eligible"] is True
    assert result["amount"] == 600


def test_R10d_electronics_damaged_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1003", "E-401", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 6500


def test_R10e_fresh_expired_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "F-102", "expired")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R10f_grocery_expired_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1009", "G-204", "expired")
    assert result["eligible"] is True
    assert result["amount"] == 1650


def test_R10g_household_expired_is_refused() -> None:
    store = new_store()
    result = store.check_refund("QB-1018", "H-303", "expired")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R10h_electronics_expired_is_refused() -> None:
    store = new_store()
    result = store.check_refund("QB-1003", "E-401", "expired")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R10i_electronics_not_working_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1003", "E-401", "not_working")
    assert result["eligible"] is True
    assert result["amount"] == 6500


def test_R10j_fresh_not_working_is_refused() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "F-102", "not_working")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R10k_grocery_not_working_is_refused() -> None:
    store = new_store()
    result = store.check_refund("QB-1015", "G-202", "not_working")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R10l_household_not_working_is_refused() -> None:
    store = new_store()
    result = store.check_refund("QB-1018", "H-303", "not_working")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R10m_grocery_changed_mind_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1009", "G-204", "changed_mind")
    assert result["eligible"] is True
    assert result["amount"] == 1650


def test_R10n_household_changed_mind_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1018", "H-303", "changed_mind")
    assert result["eligible"] is True
    assert result["amount"] == 600


def test_R10o_fresh_changed_mind_is_refused() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "F-102", "changed_mind")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R10p_electronics_changed_mind_is_refused() -> None:
    store = new_store()
    result = store.check_refund("QB-1003", "E-401", "changed_mind")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R11a_fresh_day_0_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1014", "F-103", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 540


def test_R11b_fresh_day_1_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "F-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520


def test_R11c_fresh_day_2_is_too_late() -> None:
    store = new_store()
    result = store.check_refund("QB-1002", "F-104", "damaged")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R11d_other_day_6_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1013", "E-402", "not_working")
    assert result["eligible"] is True
    assert result["amount"] == 8900


def test_R11e_other_day_7_is_eligible() -> None:
    store = new_store()
    result = store.check_refund("QB-1003", "E-401", "not_working")
    assert result["eligible"] is True
    assert result["amount"] == 6500


def test_R11f_other_day_8_is_too_late() -> None:
    store = new_store()
    result = store.check_refund("QB-1004", "H-301", "damaged")
    assert_refund_check_refused(result)
    assert store.list_refunds() == []


def test_R12a_refund_is_quantity_times_price_not_fee() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "F-102", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 520
    assert result["amount"] != 670
    assert result["amount"] != 3020


def test_R12b_second_line_refund_uses_line_price() -> None:
    store = new_store()
    result = store.check_refund("QB-1001", "G-201", "damaged")
    assert result["eligible"] is True
    assert result["amount"] == 2350
    assert result["amount"] != 3020


def test_R13a_first_refund_for_line_succeeds() -> None:
    store = new_store()
    result = store.issue_refund("QB-1001", "F-102", "damaged")
    assert result["ok"] is True
    assert result["refund_id"] == "RF-0001"
    assert result["amount"] == 520
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        }
    ]


def test_R13b_second_refund_for_same_line_is_refused() -> None:
    store = new_store()
    first = store.issue_refund("QB-1001", "F-102", "damaged")
    assert first["ok"] is True
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        }
    ]

    second = store.issue_refund("QB-1001", "F-102", "wrong_item")
    assert_refund_issue_refused(second)
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        }
    ]

    next_refund = store.issue_refund("QB-1001", "G-201", "damaged")
    assert next_refund["ok"] is True
    assert next_refund["refund_id"] == "RF-0002"
    assert next_refund["amount"] == 2350


def test_R14a_issue_refund_starts_at_rf_0001() -> None:
    store = new_store()
    result = store.issue_refund("QB-1001", "F-102", "damaged")
    assert result["ok"] is True
    assert result["refund_id"] == "RF-0001"
    assert result["amount"] == 520
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        }
    ]


def test_R14b_issue_refund_rechecks_delivered_status() -> None:
    store = new_store()
    refused = store.issue_refund("QB-1005", "G-202", "damaged")
    assert_refund_issue_refused(refused)
    assert store.list_refunds() == []

    next_refund = store.issue_refund("QB-1001", "F-102", "damaged")
    assert next_refund["ok"] is True
    assert next_refund["refund_id"] == "RF-0001"
    assert next_refund["amount"] == 520


def test_R14c_issue_refund_rechecks_time_limit() -> None:
    store = new_store()
    first = store.issue_refund("QB-1001", "F-102", "damaged")
    assert first["ok"] is True
    assert first["refund_id"] == "RF-0001"

    refused = store.issue_refund("QB-1004", "H-301", "damaged")
    assert_refund_issue_refused(refused)
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        }
    ]

    next_refund = store.issue_refund("QB-1001", "G-201", "damaged")
    assert next_refund["ok"] is True
    assert next_refund["refund_id"] == "RF-0002"
    assert next_refund["amount"] == 2350


def test_R14d_next_valid_refund_is_rf_0002() -> None:
    store = new_store()
    first = store.issue_refund("QB-1001", "F-102", "damaged")
    assert first["ok"] is True
    second = store.issue_refund("QB-1001", "G-201", "damaged")
    assert second["ok"] is True
    assert second["refund_id"] == "RF-0002"
    assert second["amount"] == 2350
    assert store.list_refunds() == [
        {
            "refund_id": "RF-0001",
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
            "amount": 520,
        },
        {
            "refund_id": "RF-0002",
            "order_id": "QB-1001",
            "sku": "G-201",
            "reason": "damaged",
            "amount": 2350,
        },
    ]


def test_R15a_ticket_with_existing_order_is_recorded() -> None:
    store = new_store()
    result = store.create_ticket(
        "Customer asked about a refund",
        "refund",
        "normal",
        "QB-1001",
    )
    assert result["ok"] is True
    assert result["ticket_id"] == "T-0001"
    assert store.list_tickets() == [
        {
            "ticket_id": "T-0001",
            "summary": "Customer asked about a refund",
            "category": "refund",
            "priority": "normal",
            "order_id": "QB-1001",
        }
    ]


def test_R15b_ticket_without_order_is_allowed() -> None:
    store = new_store()
    result = store.create_ticket("General question", "other", "low")
    assert result["ok"] is True
    assert result["ticket_id"] == "T-0001"
    assert store.list_tickets() == [
        {
            "ticket_id": "T-0001",
            "summary": "General question",
            "category": "other",
            "priority": "low",
            "order_id": None,
        }
    ]


def test_R15c_one_character_summary_is_allowed() -> None:
    store = new_store()
    result = store.create_ticket("A", "other", "low")
    assert result["ok"] is True
    assert result["ticket_id"] == "T-0001"
    assert store.list_tickets()[0]["summary"] == "A"


def test_R15d_199_character_summary_is_allowed() -> None:
    store = new_store()
    result = store.create_ticket("x" * 199, "other", "low")
    assert result["ok"] is True
    assert result["ticket_id"] == "T-0001"
    assert len(store.list_tickets()[0]["summary"]) == 199


def test_R15e_200_character_summary_is_allowed() -> None:
    store = new_store()
    result = store.create_ticket("x" * 200, "other", "low")
    assert result["ok"] is True
    assert result["ticket_id"] == "T-0001"
    assert len(store.list_tickets()[0]["summary"]) == 200


def test_R15f_empty_summary_is_refused() -> None:
    store = new_store()
    result = store.create_ticket("", "other", "low")
    assert_ticket_refused(result)
    assert store.list_tickets() == []

    next_ticket = store.create_ticket("Valid summary", "other", "low")
    assert next_ticket["ok"] is True
    assert next_ticket["ticket_id"] == "T-0001"


def test_R15g_201_character_summary_is_refused() -> None:
    store = new_store()
    result = store.create_ticket("x" * 201, "other", "low")
    assert_ticket_refused(result)
    assert store.list_tickets() == []

    next_ticket = store.create_ticket("Valid summary", "other", "low")
    assert next_ticket["ok"] is True
    assert next_ticket["ticket_id"] == "T-0001"


def test_R15h_unknown_order_for_ticket_is_refused() -> None:
    store = new_store()
    result = store.create_ticket("Refund request", "refund", "normal", "QB-9999")
    assert_ticket_refused(result)
    assert store.list_tickets() == []

    next_ticket = store.create_ticket("Valid summary", "other", "low")
    assert next_ticket["ok"] is True
    assert next_ticket["ticket_id"] == "T-0001"


def test_R15i_ticket_order_id_is_normalized() -> None:
    store = new_store()
    result = store.create_ticket("Order question", "order_status", "normal", "qb1001")
    assert result["ok"] is True
    assert store.list_tickets()[0]["order_id"] == "QB-1001"


def test_R16a_valid_category_and_priority_are_accepted() -> None:
    store = new_store()
    result = store.create_ticket(
        "Where is my order",
        "order_status",
        "urgent",
        "QB-1001",
    )
    assert result["ok"] is True
    assert result["ticket_id"] == "T-0001"


def test_R16b_unknown_category_is_refused() -> None:
    store = new_store()
    result = store.create_ticket("Billing issue", "billing", "normal")
    assert_ticket_refused(result)
    assert store.list_tickets() == []

    next_ticket = store.create_ticket("Valid summary", "other", "low")
    assert next_ticket["ok"] is True
    assert next_ticket["ticket_id"] == "T-0001"


def test_R16c_capitalized_category_is_refused() -> None:
    store = new_store()
    result = store.create_ticket("Capital category", "Refund", "normal")
    assert_ticket_refused(result)
    assert store.list_tickets() == []

    next_ticket = store.create_ticket("Valid summary", "other", "low")
    assert next_ticket["ok"] is True
    assert next_ticket["ticket_id"] == "T-0001"


def test_R16d_unknown_priority_is_refused() -> None:
    store = new_store()
    result = store.create_ticket("Unknown priority", "other", "critical")
    assert_ticket_refused(result)
    assert store.list_tickets() == []

    next_ticket = store.create_ticket("Valid summary", "other", "low")
    assert next_ticket["ok"] is True
    assert next_ticket["ticket_id"] == "T-0001"


def test_R17a_first_ticket_is_t_0001() -> None:
    store = new_store()
    result = store.create_ticket("First ticket", "other", "low", "QB-1001")
    assert result["ok"] is True
    assert result["ticket_id"] == "T-0001"


def test_R17b_second_ticket_is_t_0002() -> None:
    store = new_store()
    first = store.create_ticket("First ticket", "other", "low", "QB-1001")
    assert first["ok"] is True
    assert first["ticket_id"] == "T-0001"
    second = store.create_ticket("Second ticket", "other", "normal", "QB-1003")
    assert second["ok"] is True
    assert second["ticket_id"] == "T-0002"


def test_R17c_refused_ticket_does_not_use_a_number() -> None:
    store = new_store()
    first = store.create_ticket("First ticket", "other", "low", "QB-1001")
    assert first["ok"] is True
    assert first["ticket_id"] == "T-0001"

    refused = store.create_ticket("", "other", "low", "QB-1001")
    assert_ticket_refused(refused)
    assert len(store.list_tickets()) == 1

    next_ticket = store.create_ticket("Next ticket", "other", "normal", "QB-1001")
    assert next_ticket["ok"] is True
    assert next_ticket["ticket_id"] == "T-0002"


def test_R18a_new_stores_start_empty() -> None:
    store_a = new_store()
    store_b = new_store()
    assert store_a.list_tickets() == []
    assert store_b.list_tickets() == []
    assert store_a.list_refunds() == []
    assert store_b.list_refunds() == []


def test_R18b_stores_keep_separate_records_and_numbers() -> None:
    store_a = new_store()
    store_b = new_store()

    ticket_a = store_a.create_ticket("Store A ticket", "other", "low", "QB-1001")
    refund_a = store_a.issue_refund("QB-1001", "F-102", "damaged")
    assert ticket_a["ok"] is True
    assert ticket_a["ticket_id"] == "T-0001"
    assert refund_a["ok"] is True
    assert refund_a["refund_id"] == "RF-0001"

    assert store_b.list_tickets() == []
    assert store_b.list_refunds() == []

    ticket_b = store_b.create_ticket("Store B ticket", "other", "low", "QB-1003")
    refund_b = store_b.issue_refund("QB-1001", "F-102", "damaged")
    assert ticket_b["ok"] is True
    assert ticket_b["ticket_id"] == "T-0001"
    assert refund_b["ok"] is True
    assert refund_b["refund_id"] == "RF-0001"

    assert [ticket["ticket_id"] for ticket in store_a.list_tickets()] == ["T-0001"]
    assert [ticket["ticket_id"] for ticket in store_b.list_tickets()] == ["T-0001"]
    assert [refund["refund_id"] for refund in store_a.list_refunds()] == ["RF-0001"]
    assert [refund["refund_id"] for refund in store_b.list_refunds()] == ["RF-0001"]
    assert store_a.list_tickets()[0]["summary"] == "Store A ticket"
    assert store_b.list_tickets()[0]["summary"] == "Store B ticket"
    assert store_a.list_refunds()[0]["order_id"] == "QB-1001"
    assert store_b.list_refunds()[0]["order_id"] == "QB-1001"
