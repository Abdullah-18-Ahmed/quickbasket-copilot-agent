"""Offline acceptance tests for the Help center knowledge base."""

from __future__ import annotations

import re
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from qdrant_client import QdrantClient, models
from qdrant_client.http.models import QueryResponse

from copilot import cli, config
from tests.fakes import fake_embeddings, memory_qdrant

HELP_FOLDER = Path(__file__).resolve().parents[1] / "data" / "help"
DELIVERY_FEES = "03-delivery-times-and-fees.md"
DELIVERY_AREAS = "02-delivery-areas.md"
PAYMENT_METHODS = "06-payment-methods.md"
REFUND_LIMITS = "08-refund-time-limits.md"
KETTLE_CARE = "12-kettle-care.md"


def _section_text(filename: str, heading: str) -> str:
    markdown = (HELP_FOLDER / filename).read_text(encoding="utf-8")
    _, section = markdown.split(f"## {heading}\n", maxsplit=1)
    return section.split("\n## ", maxsplit=1)[0].strip()


def _chunk_identity(payload: dict[str, Any]) -> tuple[str, str, str]:
    metadata = payload.get("metadata", payload)
    text = payload.get("text", payload.get("page_content"))
    assert isinstance(text, str)
    return metadata["file"], metadata["heading"], text


def _indexed_chunks(
    client: QdrantClient, collection: str
) -> list[models.Record]:
    records, next_offset = client.scroll(
        collection, limit=1000, with_payload=True, with_vectors=True
    )
    assert next_offset is None
    return records


def _assert_delivery_areas_point(client: QdrantClient, collection: str) -> None:
    expected = _section_text(DELIVERY_AREAS, "Areas we deliver to")
    matching = [
        record
        for record in _indexed_chunks(client, collection)
        if _chunk_identity(record.payload or {})
        == (DELIVERY_AREAS, "Areas we deliver to", expected)
    ]
    assert len(matching) == 1
    assert "Clifton, DHA" in expected
    assert isinstance(matching[0].vector, list)
    assert len(matching[0].vector) == 64
    assert any(matching[0].vector)


@pytest.fixture
def offline_rebuild(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "get_embeddings", fake_embeddings)
    monkeypatch.setattr(cli, "get_embeddings", fake_embeddings, raising=False)
    monkeypatch.setenv("QDRANT_URL", "")
    monkeypatch.setenv("QDRANT_API_KEY", "")
    monkeypatch.chdir(HELP_FOLDER.parents[1])


def _scored_passage(
    point_id: int, filename: str, title: str, heading: str, score: float
) -> models.ScoredPoint:
    return models.ScoredPoint(
        id=point_id,
        version=0,
        score=score,
        payload={
            "text": _section_text(filename, heading),
            "file": filename,
            "title": title,
            "heading": heading,
            "source": f"{title} › {heading}",
        },
    )


def test_K1a_rebuild_indexes_only_supplied_help_pages(tmp_path: Path) -> None:
    from copilot.knowledge import build_index

    help_copy = tmp_path / "help"
    help_copy.mkdir()
    supplied = {path.name: path.read_bytes() for path in HELP_FOLDER.glob("*.md")}
    for filename, contents in supplied.items():
        (help_copy / filename).write_bytes(contents)
    (help_copy / "unpublished.txt").write_text(
        "# Unpublished\n\n## Delivery fee\nDelivery is always free.", encoding="utf-8"
    )
    (tmp_path / "staff-policy.md").write_text(
        "# Staff policy\n\n## Delivery fee\nStaff-only fees.", encoding="utf-8"
    )

    with closing(memory_qdrant()) as client:
        counts = build_index(client, fake_embeddings(), folder=help_copy)
        indexed = _indexed_chunks(client, "quickbasket_help")

    chunks = [_chunk_identity(record.payload or {}) for record in indexed]
    delivery_fee = _section_text(DELIVERY_FEES, "Delivery fee")
    assert "Rs 150" in delivery_fee and "Rs 5,000" in delivery_fee
    assert counts == {"pages": 20, "chunks": len(chunks)}
    assert {filename for filename, _, _ in chunks} == set(supplied)
    assert (DELIVERY_FEES, "Delivery fee", delivery_fee) in chunks
    for filename, _, text in chunks:
        assert " ".join(text.split()) in " ".join(supplied[filename].decode().split())


def test_K2a_splits_sections_and_preserves_source_metadata() -> None:
    from copilot.knowledge import load_help_pages, split_pages

    pages = load_help_pages(HELP_FOLDER)
    page = next(page for page in pages if page.metadata["file"] == REFUND_LIMITS)
    chunks = {chunk.metadata["heading"]: chunk for chunk in split_pages([page])}

    for heading, time_limit in (("Fresh items", "within 1 day"), ("Electronics", "within 7 days")):
        chunk = chunks[heading]
        assert chunk.page_content.strip() == _section_text(REFUND_LIMITS, heading)
        assert time_limit in chunk.page_content
        assert chunk.metadata == {
            "file": REFUND_LIMITS,
            "title": "Refund time limits",
            "heading": heading,
            "source": f"Refund time limits › {heading}",
        }


def test_K2b_long_section_chunks_fit_and_overlap(tmp_path: Path) -> None:
    from copilot.knowledge import load_help_pages, split_pages

    heading = "Removing limescale"
    paragraph = _section_text(KETTLE_CARE, heading)
    body = "\n\n".join(f"Passage {number}. {paragraph}" for number in range(1, 10))
    assert len(body) > 800
    (tmp_path / KETTLE_CARE).write_text(
        f"# Electric kettle care\n\n## {heading}\n{body}\n", encoding="utf-8"
    )

    chunks = split_pages(load_help_pages(tmp_path))
    assert len(chunks) > 1
    for chunk in chunks:
        assert 0 < len(chunk.page_content) <= 800
        assert chunk.metadata == {
            "file": KETTLE_CARE,
            "title": "Electric kettle care",
            "heading": heading,
            "source": "Electric kettle care › Removing limescale",
        }

    texts = ["".join(chunk.page_content.split()) for chunk in chunks]
    reconstructed = texts[0]
    for previous, current in zip(texts, texts[1:]):
        overlap = next(
            (
                length
                for length in range(min(len(previous), len(current)) - 1, 0, -1)
                if previous[-length:] == current[:length]
            ),
            0,
        )
        assert 0 < overlap < min(len(previous), len(current)) / 2
        reconstructed += current[overlap:]
    assert reconstructed == "".join(body.split())


def test_K3a_uses_same_embeddings_for_index_and_query() -> None:
    from copilot.knowledge import HelpSearch, build_index

    deterministic = fake_embeddings()
    embeddings = Mock(spec=type(deterministic), wraps=deterministic)
    question = "Do you deliver on Sundays?"
    with closing(memory_qdrant()) as client:
        counts = build_index(client, embeddings, folder=HELP_FOLDER)
        indexed = _indexed_chunks(client, "quickbasket_help")
        HelpSearch(client, embeddings).search(question)

    embedded = [
        text
        for call in embeddings.embed_documents.call_args_list
        for text in call.args[0]
    ]
    delivery_hours = _section_text(DELIVERY_FEES, "Delivery hours")
    assert "9:00 AM to 9:00 PM" in delivery_hours
    assert delivery_hours in embedded
    assert len(embedded) == counts["chunks"]
    assert Counter(embedded) == Counter(
        _chunk_identity(record.payload or {})[2] for record in indexed
    )
    embeddings.embed_query.assert_called_once_with(question)


def test_K4a_rebuild_uses_configured_cloud_collection(
    offline_rebuild: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "https://qdrant.example.com:6333"
    collection = "cloud_help_test"
    monkeypatch.setenv("QDRANT_URL", url)
    monkeypatch.setenv("QDRANT_COLLECTION", collection)
    monkeypatch.setenv("QDRANT_API_KEY", "test-qdrant-key")

    with closing(memory_qdrant()) as client:
        cloud_client = Mock(wraps=client)
        cloud_client.close = Mock()
        constructor = Mock(return_value=cloud_client)
        monkeypatch.setattr(config, "QdrantClient", constructor)

        assert cli.main(["rebuild-index"]) == 0

        constructor.assert_called_once_with(url=url, api_key="test-qdrant-key")
        _assert_delivery_areas_point(client, collection)


def test_K4b_rebuild_uses_configured_local_collection(
    offline_rebuild: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "vectors"
    collection = "local_help_test"
    monkeypatch.setenv("QDRANT_PATH", str(path))
    monkeypatch.setenv("QDRANT_COLLECTION", collection)

    assert cli.main(["rebuild-index"]) == 0

    assert path.is_dir()
    with closing(QdrantClient(path=str(path))) as client:
        _assert_delivery_areas_point(client, collection)


def test_K5a_two_rebuilds_replace_stale_chunks_without_duplicates(
    offline_rebuild: None,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = str(tmp_path / "vectors")
    collection = "rebuild_help_test"
    obsolete_text = "Obsolete delivery fee: Rs 999."
    monkeypatch.setenv("QDRANT_PATH", path)
    monkeypatch.setenv("QDRANT_COLLECTION", collection)
    vector = fake_embeddings().embed_query(obsolete_text)[:32]
    with closing(QdrantClient(path=path)) as client:
        client.create_collection(
            collection,
            vectors_config=models.VectorParams(size=len(vector), distance=models.Distance.COSINE),
        )
        client.upsert(
            collection,
            [
                models.PointStruct(
                    id="73e715a8-2d2f-4d6f-b7ef-62f5cf15f79a",
                    vector=vector,
                    payload={
                        "text": obsolete_text,
                        "file": DELIVERY_FEES,
                        "heading": "Delivery fee",
                        "source": "Delivery times and fees › Delivery fee",
                    },
                )
            ],
        )

    reports = []
    snapshots = []
    for _ in range(2):
        assert cli.main(["rebuild-index"]) == 0
        reports.append(capsys.readouterr().out)
        with closing(QdrantClient(path=path)) as client:
            snapshots.append(
                Counter(
                    _chunk_identity(record.payload or {})
                    for record in _indexed_chunks(client, collection)
                )
            )

    from copilot.knowledge import load_help_pages, split_pages

    expected = Counter(
        (chunk.metadata["file"], chunk.metadata["heading"], chunk.page_content)
        for chunk in split_pages(load_help_pages(HELP_FOLDER))
    )
    assert snapshots == [expected, expected]
    assert (DELIVERY_FEES, "Delivery fee", obsolete_text) not in snapshots[0]
    assert (DELIVERY_FEES, "Delivery fee", _section_text(DELIVERY_FEES, "Delivery fee")) in expected
    for report in reports:
        assert Counter(int(value) for value in re.findall(r"\b\d+\b", report)) == Counter(
            [20, expected.total()]
        )


def test_K6a_returns_top_three_with_source_text_and_score() -> None:
    from copilot.knowledge import HelpSearch

    ranked_sections = [
        ("Card on delivery", 0.92),
        ("Cash on delivery", 0.84),
        ("What we do not accept yet", 0.75),
        ("Your card is safe", 0.68),
    ]
    points = [
        _scored_passage(index, PAYMENT_METHODS, "Payment methods", heading, score)
        for index, (heading, score) in enumerate(ranked_sections)
    ]

    def query_points(*args: Any, limit: int = 10, **kwargs: Any) -> QueryResponse:
        return QueryResponse(points=points[:limit])

    client = Mock(spec=QdrantClient)
    client.query_points.side_effect = query_points

    result = HelpSearch(client, fake_embeddings(), min_score=0.60).search(
        "How can I pay the rider?"
    )

    assert result == {
        "found": True,
        "results": [
            {
                "text": _section_text(PAYMENT_METHODS, heading),
                "source": f"Payment methods › {heading}",
                "file": PAYMENT_METHODS,
                "score": score,
            }
            for heading, score in ranked_sections[:3]
        ],
        "error": None,
    }


def test_K7a_best_score_below_cutoff_returns_no_results() -> None:
    from copilot.knowledge import HelpSearch

    client = Mock(spec=QdrantClient)
    client.query_points.return_value = QueryResponse(
        points=[_scored_passage(0, KETTLE_CARE, "Electric kettle care", "Removing limescale", 0.59)]
    )

    result = HelpSearch(client, fake_embeddings(), min_score=0.60).search(
        "Do you repair microwaves?"
    )

    assert result == {"found": False, "results": [], "error": None}


def test_K7b_best_score_at_cutoff_returns_a_result() -> None:
    from copilot.knowledge import HelpSearch

    client = Mock(spec=QdrantClient)
    client.query_points.return_value = QueryResponse(
        points=[_scored_passage(0, KETTLE_CARE, "Electric kettle care", "Removing limescale", 0.60)]
    )

    result = HelpSearch(client, fake_embeddings(), min_score=0.60).search(
        "How do I remove limescale from my kettle?"
    )

    assert result == {
        "found": True,
        "results": [
            {
                "text": _section_text(KETTLE_CARE, "Removing limescale"),
                "source": "Electric kettle care › Removing limescale",
                "file": KETTLE_CARE,
                "score": 0.60,
            }
        ],
        "error": None,
    }


def test_K8a_unavailable_search_returns_a_clear_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from copilot.knowledge import HelpSearch, build_index

    embeddings = fake_embeddings()
    with closing(memory_qdrant()) as client:
        build_index(client, embeddings, folder=HELP_FOLDER)
        monkeypatch.setattr(
            client, "query_points", Mock(side_effect=ConnectionError("internal-qdrant-host"))
        )

        result = HelpSearch(client, embeddings).search("How much is delivery?")

    assert result["found"] is False
    assert result["results"] == []
    assert isinstance(result["error"], str)
    assert re.search(r"qdrant|help center|search", result["error"], flags=re.IGNORECASE)
    assert re.search(r"unavailable|failed|could not|couldn't|unable", result["error"], flags=re.IGNORECASE)
    assert "internal-qdrant-host" not in result["error"]
