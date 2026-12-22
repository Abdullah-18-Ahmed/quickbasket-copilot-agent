# Plan: Help center knowledge base

- Spec: [spec.md](spec.md)

> The plan describes how to deliver K1–K8.

## 1. Approach

Load the supplied Markdown pages as LangChain documents in filename order. Split each page at its section headings and preserve the source metadata on every chunk.

Use the supplied embedding model for indexing and queries. Store the chunks and vectors in a cosine-scored Qdrant collection. Replace the collection on rebuild and use the highest search score to decide whether to return results.

Add the `rebuild-index` command to the existing CLI. Reuse Phase 2 configuration for the embedding model and the cloud or local Qdrant client. Keep the staff copilot entry points intact.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/knowledge.py` | New | Loads and splits help pages, rebuilds the collection, and serves ranked searches. |
| `copilot/cli.py` | Changed | Adds `rebuild-index`, uses the configured collection, prints both counts, and closes the client after use. |
| `tests/test_knowledge.py` | New | Contains one offline test for each of the 11 acceptance criteria. |

Reuse `get_embeddings()` and `get_vector_client()` from `copilot/config.py` and `fake_embeddings()` and `memory_qdrant()` from `tests/fakes.py`.

## 3. Data

| Item | Example |
|---|---|
| Page document | Markdown content with `file` = `08-refund-time-limits.md` and `title` = `Refund time limits`. |
| Chunk document | Fresh-item refund passage with the page metadata plus `heading` = `Fresh items` and `source` = `Refund time limits › Fresh items`. |
| Indexed point | One point for the chunk, with its text and metadata in the payload and the embedding as its vector. |
| Search result | `text` contains the passage, `source` and `file` identify it, and `score` carries the Qdrant similarity score. |

## 4. Functions

| Function | Input | Output | Rules |
|---|---|---|---|
| `load_help_pages(folder="data/help")` | Markdown folder | One LangChain `Document` per `.md` file, with `file` and `title` metadata. | K1 |
| `split_pages(pages, max_chars=800)` | Page documents and maximum chunk length | Chunk documents with `file`, `title`, `heading`, and `source` metadata. | K2 |
| `build_index(client, embeddings, collection="quickbasket_help", folder="data/help")` | Qdrant client, embedding model, collection name, and help folder | Page and chunk counts as integer fields `pages` and `chunks`. | K1–K5 |
| `HelpSearch(client, embeddings, collection="quickbasket_help", min_score=0.6)` | Qdrant client, same embedding model, collection name, and score cutoff | A search object with `search(query)`. | K3, K4, K6–K8 |
| `HelpSearch.search(query)` | Question text | `found`, `results`, and `error`. Result fields are `text`, `source`, `file`, and `score`. `error` is a string or `None`. | K3, K6–K8 |
| `rebuild-index` | Existing CLI command dispatcher and Phase 2 settings | Prints the page and chunk counts after a successful rebuild. | K4, K5 |

Read the page title from its `#` heading and split sections at `##` headings. Keep each short section intact. For long sections use overlapping character windows within that section, with about 10% overlap and a forward step of at least one character. Every emitted chunk fits `max_chars`, including the default of 800.

Embed the chunks as documents and derive the collection’s vector size from the embeddings before deleting any existing collection of that name. Create the replacement collection and store one point per chunk. The CLI uses `QDRANT_COLLECTION` with the documented default of `quickbasket_help`, and the existing client factory handles cloud versus local storage.

Embed the question as a query and request up to three matches. Return results best first when the best score is at least `min_score`. For an empty response or a best score below the cutoff, return `found=False`, an empty `results` list, and `error=None`. On a search failure, return `found=False` and an empty list with a clear error that omits raw service details.

## 5. Screens

The operator runs `uv run python -m copilot.cli rebuild-index` and sees the number of indexed pages and chunks. Feature 4 has no customer-facing screen.

## 6. Test plan

| Test name | Checks criterion | Test file |
|---|---|---|
| `test_K1a_rebuild_indexes_only_supplied_help_pages` | K1-a | `tests/test_knowledge.py` |
| `test_K2a_splits_sections_and_preserves_source_metadata` | K2-a | `tests/test_knowledge.py` |
| `test_K2b_long_section_chunks_fit_and_overlap` | K2-b | `tests/test_knowledge.py` |
| `test_K3a_uses_same_embeddings_for_index_and_query` | K3-a | `tests/test_knowledge.py` |
| `test_K4a_rebuild_uses_configured_cloud_collection` | K4-a | `tests/test_knowledge.py` |
| `test_K4b_rebuild_uses_configured_local_collection` | K4-b | `tests/test_knowledge.py` |
| `test_K5a_two_rebuilds_replace_stale_chunks_without_duplicates` | K5-a | `tests/test_knowledge.py` |
| `test_K6a_returns_top_three_with_source_text_and_score` | K6-a | `tests/test_knowledge.py` |
| `test_K7a_best_score_below_cutoff_returns_no_results` | K7-a | `tests/test_knowledge.py` |
| `test_K7b_best_score_at_cutoff_returns_a_result` | K7-b | `tests/test_knowledge.py` |
| `test_K8a_unavailable_search_returns_a_clear_error` | K8-a | `tests/test_knowledge.py` |

Use the supplied help pages and put edited copies in `tmp_path`. Use deterministic fake embeddings and in-memory Qdrant for indexing and retrieval tests. Observe calls to the same embedding instance for K3-a. Use controlled Qdrant responses for K6–K8 so exact scores and failures are independent of embedding similarity.

For K4-a, intercept the cloud client constructor, capture the configured URL and collection, and inspect writes through an in-memory client before closing it. For K4-b and K5-a, use a temporary on-disk collection and exercise the public CLI path. Reopen the collection to inspect the stored vectors or confirm stable counts and removal of stale data.

## 7. Risks

- Repeated rebuilds can leave stale or duplicate data. K5-a checks the stored points after two rebuilds.
- Fake embeddings are deterministic for identical text. K3-a checks how the supplied model is called, and K6–K7 use explicit scores for ranking and cutoff checks.
- Local Qdrant locks its storage folder while the client is open. Close the CLI client after each rebuild so the next invocation can open the folder.
- Search code must handle Qdrant failures without exposing internal connection details. K8-a checks the public result.
