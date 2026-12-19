from __future__ import annotations

import re
from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel, ConfigDict

from copilot.store import normalize_order_id

Category = Literal[
    "order_status",
    "refund",
    "delivery_problem",
    "product_question",
    "complaint",
    "other",
]
Priority = Literal["low", "normal", "high", "urgent"]
Language = Literal["english", "urdu", "roman_urdu", "mixed"]

SAFETY_WORDS: tuple[str, ...] = (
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
)

LEGAL_WORDS: tuple[str, ...] = (
    "lawyer",
    "wakeel",
    "court",
    "police",
    "legal",
    "viral",
    "social media",
    "facebook",
    "tiktok",
)

ORDER_ID_PATTERN = re.compile(
    r"(?<!\w)#?\s*QB[-\s]?(\d{4})(?!\w)",
    re.IGNORECASE,
)


class TicketTriage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    priority: Priority
    language: Language
    order_id: str | None = None
    summary: str
    needs_human: bool


def _message_order_ids(text: str) -> list[str]:
    if not isinstance(text, str):
        return []
    order_ids: list[str] = []
    for match in ORDER_ID_PATTERN.finditer(text):
        normalized = normalize_order_id(match.group(0))
        if normalized is not None:
            order_ids.append(normalized)
    return order_ids


def _choose_order_id(model_order_id: str | None, text: str) -> str | None:
    normalized_model_id = normalize_order_id(model_order_id)
    message_ids = _message_order_ids(text)
    if message_ids:
        if normalized_model_id in message_ids:
            return normalized_model_id
        return message_ids[0]
    return normalized_model_id


def _matches_phrase(text: str, phrase: str) -> bool:
    parts = phrase.split()
    pattern = r"(?<!\w)" + r"\s+".join(re.escape(part) for part in parts) + r"(?!\w)"
    return re.search(pattern, text, re.IGNORECASE) is not None


def _matches_any(text: str, phrases: tuple[str, ...]) -> bool:
    if not isinstance(text, str):
        return False
    return any(_matches_phrase(text, phrase) for phrase in phrases)


def _summary_text(summary: str) -> str:
    if not isinstance(summary, str):
        return ""
    return " ".join(summary.split())[:120]


def apply_priority_rules(triage: TicketTriage, text: str) -> TicketTriage:
    priority = triage.priority
    needs_human = triage.needs_human or triage.category == "refund"

    if _matches_any(text, SAFETY_WORDS):
        priority = "urgent"
        needs_human = True
    elif _matches_any(text, LEGAL_WORDS):
        if priority in {"low", "normal"}:
            priority = "high"
        needs_human = True

    return TicketTriage(
        category=triage.category,
        priority=priority,
        language=triage.language,
        order_id=_choose_order_id(triage.order_id, text),
        summary=_summary_text(triage.summary),
        needs_human=needs_human,
    )


def triage_message(text: str, model: BaseChatModel) -> TicketTriage:
    structured_model = model.with_structured_output(TicketTriage)
    parsed: Any = structured_model.invoke(text)
    if isinstance(parsed, TicketTriage):
        triage = parsed
    else:
        triage = TicketTriage.model_validate(parsed)
    return apply_priority_rules(triage, text)
