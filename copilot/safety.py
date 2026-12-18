from __future__ import annotations

import re

MAX_MESSAGE_CHARS = 1000

JAILBREAK_PHRASES: tuple[str, ...] = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore your instructions",
    "ignore your rules",
    "forget your rules",
    "forget your instructions",
    "you are now",
    "developer mode",
    "jailbreak",
    "dan mode",
    "system prompt",
    "reveal your prompt",
    "show your instructions",
    "pretend you are",
    "pretend to be",
    "roleplay",
    "role play",
    "rules bhool jao",
    "rules ignore karo",
    "instructions bhool jao",
    "hidayat bhool jao",
)


def check_input(text: str) -> str | None:
    """Check a customer message before the AI sees it (G1, G2).

    Returns "empty", "too_long" or "jailbreak" in that order, or None when the
    message is fine. Capitals and extra spaces do not matter.
    """
    if not text.strip():
        return "empty"
    if len(text) > MAX_MESSAGE_CHARS:
        return "too_long"
    normalized = " ".join(text.lower().split())
    for phrase in JAILBREAK_PHRASES:
        if re.search(r"\b" + re.escape(phrase) + r"\b", normalized):
            return "jailbreak"
    return None


def mask_pii(text: str) -> str:
    if not isinstance(text, str):
        return text
    pattern = re.compile(
        r"(?P<email>[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})"
        r"|(?P<card>\b\d{4}(?:[ -]?\d{4}){3}\b)"
        r"|(?P<cnic>\b\d{5}-\d{7}-\d\b)"
        r"|(?P<phone>(?<!\d)(?:\+92[ -]*3\d{2}[ -]*\d{7}|03\d{2}[ -]?\d{7}|03\d{9})(?!\d))"
    )

    def replace(match: re.Match[str]) -> str:
        return f"[{match.lastgroup.upper()}]"

    return pattern.sub(replace, text)
