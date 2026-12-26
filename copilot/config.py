"""Chat model, embeddings, vector client, and store settings."""

from __future__ import annotations

import argparse
import os
from contextlib import closing
from typing import cast

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from qdrant_client import QdrantClient

load_dotenv()


def ticket_db_path() -> str:
    return os.getenv("DB_PATH", "").strip() or "db/quickbasket.db"


def postgres_migration_url() -> str:
    """Read the Postgres connection used by explicit migration commands."""
    url = os.getenv("DIRECT_DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("Set DIRECT_DATABASE_URL in .env before running the Postgres migration.")
    return url


def hosted_database_url() -> str | None:
    """Select hosted storage explicitly, independently of local migration settings."""
    storage = os.getenv("QUICKBASKET_STORAGE", "sqlite").strip().lower()
    if storage == "sqlite":
        return None
    if storage != "postgres":
        raise RuntimeError("QUICKBASKET_STORAGE must be sqlite or postgres.")
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("Set DATABASE_URL for hosted Postgres storage.")
    return url


def require_hosted_services() -> None:
    """Prevent the deployed app from falling back to local storage."""
    if hosted_database_url() is None:
        raise RuntimeError("Set QUICKBASKET_STORAGE=postgres for the Vercel application.")
    for name in ("QDRANT_URL", "QDRANT_API_KEY"):
        if not os.getenv(name, "").strip():
            raise RuntimeError(f"Set {name} for the Vercel application.")


def sensitive_settings() -> tuple[str, ...]:
    names = (
        "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "QDRANT_API_KEY",
        "DATABASE_URL", "DIRECT_DATABASE_URL",
    )
    values = {value for name in names if (value := os.getenv(name, "").strip())}
    return tuple(sorted(values, key=len, reverse=True))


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
            "MODEL is not set. Copy .env.example to .env and set MODEL to the "
            "provider and model name from your provider settings."
        )
    model_name = model_name.strip()
    if ":" not in model_name:
        model_name = f"openai:{model_name}"
    elif not model_name.startswith("openai:"):
        raise RuntimeError(
            f"MODEL must use the openai provider, got {model_name!r}."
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


def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    """Create the embedding model configured for the help center."""
    model_name = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001").strip()
    if not model_name:
        raise RuntimeError("EMBEDDING_MODEL must name an embedding model.")

    raw_dimension = os.getenv("EMBEDDING_DIM", "768")
    try:
        dimension = int(raw_dimension)
    except ValueError as exc:
        raise RuntimeError("EMBEDDING_DIM must be a positive integer.") from exc
    if dimension <= 0:
        raise RuntimeError("EMBEDDING_DIM must be a positive integer.")

    api_key = os.getenv("GOOGLE_API_KEY", "").strip() or os.getenv(
        "GEMINI_API_KEY", ""
    ).strip()
    if not api_key:
        raise RuntimeError("Set GOOGLE_API_KEY or GEMINI_API_KEY in .env for embeddings.")

    return GoogleGenerativeAIEmbeddings(
        model=model_name, output_dimensionality=dimension, api_key=api_key
    )


def get_vector_client() -> QdrantClient:
    """Connect to the configured Qdrant server or local directory."""
    url = os.getenv("QDRANT_URL", "").strip()
    if url:
        api_key = os.getenv("QDRANT_API_KEY", "").strip() or None
        return QdrantClient(url=url, api_key=api_key)
    path = os.getenv("QDRANT_PATH", "").strip() or "qdrant_data"
    return QdrantClient(path=path)


def _main() -> None:
    parser = argparse.ArgumentParser(description="Check QuickBasket configuration.")
    parser.add_argument("mode", nargs="?", choices=["rag"])
    if parser.parse_args().mode == "rag":
        embedding = get_embeddings().embed_query("QuickBasket setup check")
        print(len(embedding))
        with closing(get_vector_client()) as client:
            client.get_collections()
        print("Qdrant OK")
        return

    model = get_model()
    reply = model.invoke("Reply with one short sentence saying QuickBasket setup works.")
    content = getattr(reply, "content", reply)
    print(content)


if __name__ == "__main__":
    _main()
