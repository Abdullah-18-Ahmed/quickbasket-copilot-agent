"""Load, index, and search the customer help center."""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from qdrant_client import QdrantClient, models


def load_help_pages(folder: str | Path = "data/help") -> list[Document]:
    """Load Markdown help pages in filename order with their original titles."""
    directory = Path(folder)
    if not directory.is_dir():
        raise FileNotFoundError(f"Help page folder does not exist: {directory}")

    pages = []
    for path in sorted(directory.glob("*.md")):
        if not path.is_file():
            continue
        markdown = path.read_text(encoding="utf-8-sig")
        heading = re.search(r"(?m)^#[ \t]+([^\n]+)", markdown)
        title = heading.group(1).strip() if heading else path.stem
        pages.append(
            Document(page_content=markdown, metadata={"file": path.name, "title": title})
        )
    return pages


def split_pages(pages: Iterable[Document], max_chars: int = 800) -> list[Document]:
    """Split sections into bounded, overlapping chunks with source metadata."""
    if max_chars < 1:
        raise ValueError("max_chars must be positive.")

    chunks = []
    overlap = max(1, max_chars // 10) if max_chars > 1 else 0
    for page in pages:
        title = page.metadata["title"]
        body = re.sub(r"(?m)^#[ \t]+[^\n]*\n?", "", page.page_content, count=1)
        sections = re.split(r"(?m)^##[ \t]+([^\n]+)\n?", body)
        headings = [title, *sections[1::2]]
        for name, section in zip(headings, sections[::2], strict=True):
            heading = name.strip()
            text = section.strip()
            metadata = {
                "file": page.metadata["file"],
                "title": title,
                "heading": heading,
                "source": f"{title} › {heading}",
            }
            start = 0
            while start < len(text):
                end = min(start + max_chars, len(text))
                chunks.append(Document(page_content=text[start:end], metadata=metadata))
                if end == len(text):
                    break
                start = end - overlap
    return chunks


def build_index(
    client: QdrantClient,
    embeddings: Embeddings,
    collection: str = "quickbasket_help",
    folder: str | Path = "data/help",
) -> dict[str, int]:
    """Replace the named collection with all current help chunks."""
    pages = load_help_pages(folder)
    chunks = split_pages(pages)
    texts = [chunk.page_content for chunk in chunks]
    vectors = embeddings.embed_documents(texts) if texts else []
    if len(vectors) != len(chunks):
        raise ValueError("The embedding model did not return a vector for every help chunk.")

    # An empty collection still needs a vector size in Qdrant.
    vector_size = len(vectors[0]) if vectors else len(embeddings.embed_query("QuickBasket help"))
    if not vector_size or any(len(vector) != vector_size for vector in vectors):
        raise ValueError("The help index requires nonempty embeddings of the same size.")

    points = [
        models.PointStruct(
            id=point_id,
            vector=vector,
            payload={"text": chunk.page_content, **chunk.metadata},
        )
        for point_id, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
    ]
    if client.collection_exists(collection):
        # Local Qdrant on Windows can leave its SQLite file behind when it deletes
        # a collection. Clear the old points before reopening it with a new size.
        if client.init_options.get("path"):
            client.delete(collection, points_selector=models.Filter(), wait=True)
        client.delete_collection(collection)
    client.create_collection(
        collection,
        vectors_config=models.VectorParams(size=vector_size, distance=models.Distance.COSINE),
    )
    if points:
        client.upsert(collection, points=points)
    return {"pages": len(pages), "chunks": len(chunks)}


class HelpSearch:
    """Search one help collection with the model used to build it."""

    def __init__(
        self,
        client: QdrantClient,
        embeddings: Embeddings,
        collection: str = "quickbasket_help",
        min_score: float = 0.6,
    ) -> None:
        self.client = client
        self.embeddings = embeddings
        self.collection = collection
        self.min_score = min_score

    def search(self, query: str) -> dict[str, Any]:
        """Return ranked passages, a normal miss, or an unavailable result."""
        try:
            query_vector = self.embeddings.embed_query(query)
            response = self.client.query_points(
                collection_name=self.collection,
                query=query_vector,
                limit=3,
                with_payload=True,
            )
            ranked = sorted(response.points, key=lambda point: point.score, reverse=True)
            if not ranked or ranked[0].score < self.min_score:
                return {"found": False, "results": [], "error": None}

            results = []
            for point in ranked[:3]:
                payload = point.payload or {}
                results.append(
                    {
                        "text": payload["text"],
                        "source": payload["source"],
                        "file": payload["file"],
                        "score": point.score,
                    }
                )
        except Exception:
            return {
                "found": False,
                "results": [],
                "error": "Help center search is unavailable. Please try again.",
            }
        return {"found": True, "results": results, "error": None}
