from __future__ import annotations

import json
from typing import Any

from pytest import MonkeyPatch

from tests.fakes import FakeChatModel


def triage_result(**overrides: Any) -> Any:
    from copilot.triage import TicketTriage

    values: dict[str, Any] = {
        "category": "other",
        "priority": "normal",
        "language": "english",
        "order_id": None,
        "summary": "Customer message.",
        "needs_human": False,
    }
    values.update(overrides)
    return TicketTriage(**values)


def apply_rules(result: Any, text: str) -> Any:
    from copilot.triage import apply_priority_rules

    return apply_priority_rules(result, text)


def run_triage(text: str, **overrides: Any) -> tuple[Any, FakeChatModel]:
    from copilot.triage import triage_message

    values: dict[str, Any] = {
        "category": "other",
        "priority": "normal",
        "language": "english",
        "order_id": None,
        "summary": "Customer message.",
        "needs_human": False,
    }
    values.update(overrides)
    model = FakeChatModel(structured_responses=[values])
    return triage_message(text, model), model


def test_R19a_triage_command_prints_six_field_json(
    monkeypatch: MonkeyPatch,
    capsys: Any,
) -> None:
    from copilot import cli

    model = FakeChatModel(
        structured_responses=[
            {
                "category": "order_status",
                "priority": "normal",
                "language": "english",
                "order_id": "QB-1005",
                "summary": "Customer is asking about order QB-1005.",
                "needs_human": False,
            }
        ]
    )
    monkeypatch.setattr(cli, "get_model", lambda: model)

    exit_code = cli.main(["triage", "Where is my order QB-1005?"])
    output = capsys.readouterr().out

    assert exit_code == 0
    result = json.loads(output)
    assert set(result) == {
        "category",
        "priority",
        "language",
        "order_id",
        "summary",
        "needs_human",
    }
    assert result["category"] == "order_status"
    assert result["priority"] in {"low", "normal", "high", "urgent"}
    assert result["language"] == "english"
    assert result["order_id"] == "QB-1005"
    assert isinstance(result["summary"], str)
    assert "\n" not in result["summary"]
    assert len(result["summary"]) <= 120
    assert isinstance(result["needs_human"], bool)
    assert len(model.calls) == 1


def test_R19b_refund_requires_human() -> None:
    text = "The milk in order QB-1001 was damaged and I want a refund"
    result, model = run_triage(
        text,
        category="refund",
        order_id="",
        summary="Customer reports damaged milk and wants a refund.",
    )

    assert result.category == "refund"
    assert result.order_id == "QB-1001"
    assert result.needs_human is True
    assert len(model.calls) == 1


def test_R19d_day_7_refund_is_refund_and_human() -> None:
    text = "The kettle in order QB-1003 is not working and I want a refund"
    result, model = run_triage(
        text,
        category="refund",
        order_id=None,
        summary="Customer reports a faulty kettle and wants a refund.",
    )

    assert result.category == "refund"
    assert result.order_id == "QB-1003"
    assert result.needs_human is True
    assert len(model.calls) == 1


def test_R19e_day_8_refund_is_refund_and_human() -> None:
    text = "The washing powder in order QB-1004 was damaged and I want a refund"
    result, model = run_triage(
        text,
        category="refund",
        order_id=None,
        summary="Customer reports damaged washing powder and wants a refund.",
    )

    assert result.category == "refund"
    assert result.order_id == "QB-1004"
    assert result.needs_human is True
    assert len(model.calls) == 1


def test_R19f_day_1_refund_is_refund_and_human() -> None:
    text = "The milk in order QB-1001 was damaged and I want a refund"
    result, model = run_triage(
        text,
        category="refund",
        order_id=None,
        summary="Customer reports damaged milk and wants a refund.",
    )

    assert result.category == "refund"
    assert result.order_id == "QB-1001"
    assert result.needs_human is True
    assert len(model.calls) == 1


def test_R19g_day_2_refund_is_refund_and_human() -> None:
    text = "The tomatoes in order QB-1002 were damaged and I want a refund"
    result, model = run_triage(
        text,
        category="refund",
        order_id=None,
        summary="Customer reports damaged tomatoes and wants a refund.",
    )

    assert result.category == "refund"
    assert result.order_id == "QB-1002"
    assert result.needs_human is True
    assert len(model.calls) == 1


def test_R20a_message_order_id_fills_missing_model_id() -> None:
    result = apply_rules(
        triage_result(order_id=""),
        "Where is my order qb1017?",
    )

    assert result.order_id == "QB-1017"


def test_R20b_message_order_id_beats_different_model_id() -> None:
    result = apply_rules(
        triage_result(order_id="QB-1005"),
        "Where is my order qb1017?",
    )

    assert result.order_id == "QB-1017"


def test_R20c_model_order_id_normalizes_lowercase_dash() -> None:
    result = apply_rules(
        triage_result(order_id="qb-1017"),
        "Where is my order?",
    )

    assert result.order_id == "QB-1017"


def test_R20d_model_order_id_normalizes_lowercase_plain() -> None:
    result = apply_rules(
        triage_result(order_id="qb1017"),
        "Where is my order?",
    )

    assert result.order_id == "QB-1017"


def test_R20e_invalid_model_order_id_becomes_none() -> None:
    result = apply_rules(
        triage_result(order_id="QB-17"),
        "Where is my order?",
    )

    assert result.order_id is None


def test_R20f_multiple_message_ids_prefer_matching_model_or_first() -> None:
    text = "Compare qb1017 and QB-1005"

    kept = apply_rules(triage_result(order_id="QB-1005"), text)
    assert kept.order_id == "QB-1005"

    fallback = apply_rules(triage_result(order_id=None), text)
    assert fallback.order_id == "QB-1017"


def test_R19c_true_human_and_priority_not_lowered() -> None:
    result = apply_rules(
        triage_result(
            priority="normal",
            needs_human=True,
            summary="First line.\nSecond line.",
        ),
        "Where is my order QB-1001?",
    )

    assert result.priority == "normal"
    assert result.needs_human is True


def test_R21a_smoke_makes_urgent_and_human() -> None:
    result, model = run_triage(
        "There is smoke coming from the kettle in order QB-1003"
    )

    assert result.priority == "urgent"
    assert result.needs_human is True
    assert len(model.calls) == 1


def test_R21b_all_safety_words_make_urgent_and_human() -> None:
    words = [
        "fire",
        "smoke",
        "spark",
        "sparks",
        "shock",
        "burn",
        "burnt",
        "poison",
        "poisoning",
        "vomit",
        "vomiting",
        "sick",
        "hospital",
        "aag",
        "dhuan",
        "dhuaan",
        "bimar",
        "bimaar",
        "ulti",
    ]
    for word in words:
        result = apply_rules(
            triage_result(priority="low", needs_human=False),
            f"Customer mentions {word} with order QB-1001.",
        )
        assert result.priority == "urgent", word
        assert result.needs_human is True, word


def test_R21c_safety_word_fragments_do_not_match() -> None:
    messages = [
        "I was shocked by the price of the milk in order QB-1001",
        "We set off fireworks after the milk from QB-1001 arrived",
    ]
    for text in messages:
        result = apply_rules(
            triage_result(priority="normal", needs_human=False),
            text,
        )
        assert result.priority == "normal", text
        assert result.needs_human is False, text


def test_R21d_roman_urdu_safety_word_overrides_low_priority() -> None:
    result = apply_rules(
        triage_result(priority="low", needs_human=False),
        "Aag lagi hai on order QB-1001",
    )

    assert result.priority == "urgent"
    assert result.needs_human is True


def test_R22a_facebook_makes_high_and_human() -> None:
    result, model = run_triage(
        "I will post about order QB-1013 on Facebook",
        category="complaint",
        summary="Customer will post about order QB-1013 on Facebook.",
    )

    assert result.priority in {"high", "urgent"}
    assert result.needs_human is True
    assert len(model.calls) == 1


def test_R22b_lawyer_raises_normal_to_high() -> None:
    result = apply_rules(
        triage_result(priority="normal", needs_human=False),
        "My lawyer will contact you about order QB-1013",
    )

    assert result.priority == "high"
    assert result.needs_human is True


def test_R22c_all_legal_words_make_at_least_high() -> None:
    tokens = [
        "lawyer",
        "wakeel",
        "court",
        "police",
        "legal",
        "viral",
        "social media",
        "facebook",
        "tiktok",
    ]
    for token in tokens:
        shown = "SOCIAL   MEDIA" if token == "social media" else token.upper()
        result = apply_rules(
            triage_result(priority="low", needs_human=False),
            f"Customer will mention {shown} about order QB-1013.",
        )
        assert result.priority in {"high", "urgent"}, token
        assert result.needs_human is True, token


def test_R22d_urgent_stays_urgent_with_legal_word() -> None:
    result = apply_rules(
        triage_result(priority="urgent", needs_human=False),
        (
            "There is smoke from the kettle in order QB-1003 and I will post "
            "about it on social media"
        ),
    )

    assert result.priority == "urgent"
    assert result.needs_human is True


def test_R22e_illegal_does_not_match_legal() -> None:
    result = apply_rules(
        triage_result(priority="normal", needs_human=False),
        "The price of the milk in order QB-1001 is illegal",
    )

    assert result.priority == "normal"
    assert result.needs_human is False


def test_R23a_long_multiline_summary_is_one_line_120() -> None:
    summary = "Customer wants a refund for order QB-1001.\n" + "A" * 107
    assert len(summary) == 150

    result = apply_rules(
        triage_result(summary=summary),
        "Where is my order QB-1001?",
    )

    assert len(result.summary) <= 120
    assert "\n" not in result.summary
    assert "\r" not in result.summary


def test_R23b_120_char_summary_unchanged() -> None:
    summary = "A" * 120

    result = apply_rules(
        triage_result(summary=summary),
        "Where is my order QB-1001?",
    )

    assert result.summary == summary


def test_R23c_121_char_summary_cut_to_120() -> None:
    summary = "A" * 120 + "B"

    result = apply_rules(
        triage_result(summary=summary),
        "Where is my order QB-1001?",
    )

    assert result.summary == "A" * 120


def test_R23d_summary_newline_becomes_space() -> None:
    result = apply_rules(
        triage_result(summary="Customer wants a refund.\nKettle in QB-1003."),
        "The kettle in order QB-1003 was damaged and I want a refund",
    )

    assert result.summary == "Customer wants a refund. Kettle in QB-1003."
