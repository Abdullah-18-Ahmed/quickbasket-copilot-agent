from __future__ import annotations

import re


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
