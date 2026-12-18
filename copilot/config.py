"""OpenAI model and store settings loaded from the environment."""

from __future__ import annotations

import os
from typing import cast

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter

load_dotenv()


def store_today() -> str:
    """Return the store's current date as text, like "2026-12-21"."""
    today = os.getenv("STORE_TODAY")
    if not today or not today.strip():
        raise RuntimeError(
            "STORE_TODAY is not set. Copy .env.example to .env and set STORE_TODAY."
        )
    return today.strip()


def _requests_per_minute() -> float:
    raw = os.getenv("REQUESTS_PER_MINUTE", "6")
    try:
        rpm = float(raw)
    except ValueError as exc:
        raise RuntimeError(
            f"REQUESTS_PER_MINUTE must be a positive number, got {raw!r}."
        ) from exc
    if rpm <= 0:
        raise RuntimeError(
            f"REQUESTS_PER_MINUTE must be a positive number, got {raw!r}."
        )
    return rpm


def get_model() -> BaseChatModel:
    """Create the OpenAI chat model named by MODEL, with retries and a rate limiter."""
    model_name = os.getenv("MODEL")
    if not model_name or not model_name.strip():
        raise RuntimeError(
            "MODEL is not set. Copy .env.example to .env and set MODEL "
            "(for example openai:gpt-5.4-nano)."
        )
    model_name = model_name.strip()
    if ":" not in model_name:
        model_name = f"openai:{model_name}"
    elif not model_name.startswith("openai:"):
        raise RuntimeError(
            f"MODEL must use the openai provider, got {model_name!r} "
            "(for example openai:gpt-5.4-nano)."
        )

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key or not api_key.strip():
        raise RuntimeError(
            "OPENAI_API_KEY is not set. Copy .env.example to .env and add your "
            "OpenAI API key."
        )

    requests_per_minute = _requests_per_minute()
    rate_limiter = InMemoryRateLimiter(
        requests_per_second=requests_per_minute / 60.0,
    )

    model = init_chat_model(
        model_name,
        api_key=api_key.strip(),
        max_retries=3,
        rate_limiter=rate_limiter,
    )
    return cast(BaseChatModel, model)


def _main() -> None:
    model = get_model()
    reply = model.invoke("Reply with one short sentence saying QuickBasket setup works.")
    content = getattr(reply, "content", reply)
    print(content)


if __name__ == "__main__":
    _main()
