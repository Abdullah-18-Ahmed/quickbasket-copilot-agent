# Tasks: Help center knowledge base

- Plan: [plan.md](plan.md)

> Each task takes 30 minutes or less. Write all 11 tests before implementing feature code. Tick a task only when its check is satisfied. Report changed files, exact checks, and results, then wait for approval before starting the next task.

Keep imports of the unbuilt knowledge module inside tests or their fixtures so pytest can collect the tests before implementation.

- [X] 1 (K1, K2, 25 min). Write the three acceptance tests K1-a, K2-a, and K2-b. **Files** `tests/test_knowledge.py`. **Done when** `uv run --offline --no-sync pytest -q tests/test_knowledge.py -k "K1 or K2"` collects exactly three tests and they fail for the missing feature.
- [X] 2 (K3, K4, 30 min). Write the three acceptance tests K3-a, K4-a, and K4-b with a recording embedding fake and offline cloud and local fixtures. **Files** `tests/test_knowledge.py`. **Done when** `uv run --offline --no-sync pytest -q tests/test_knowledge.py -k "K3 or K4"` collects exactly three tests and they fail for the missing feature.
- [X] 3 (K5, K6, 25 min). Write K5-a for two rebuilds against a stale collection and K6-a for the ranked three-result response. **Files** `tests/test_knowledge.py`. **Done when** `uv run --offline --no-sync pytest -q tests/test_knowledge.py -k "K5 or K6"` collects exactly two tests and they fail for the missing feature.
- [X] 4 (K7, K8, 20 min). Write K7-a, K7-b, and K8-a using controlled best scores and a Qdrant failure. **Files** `tests/test_knowledge.py`. **Done when** `uv run --offline --no-sync pytest --collect-only -q tests/test_knowledge.py` finds 11 tests, one per criterion, and `uv run --offline --no-sync pytest -q tests/test_knowledge.py -k "K7 or K8"` runs exactly three tests that fail for the missing feature.
- [X] 5 (K1, K2, 25 min). Implement `load_help_pages(folder="data/help")` and `split_pages(pages, max_chars=800)`. **Files** `copilot/knowledge.py`. **Done when** `uv run --offline --no-sync pytest -q tests/test_knowledge.py -k K2` passes both chunking tests. K1-a is checked with the index in task 6.
- [X] 6 (K1, K3, K4, K5, 25 min). Implement `build_index(client, embeddings, collection="quickbasket_help", folder="data/help")`. **Files** `copilot/knowledge.py`. **Done when** `uv run --offline --no-sync pytest -q tests/test_knowledge.py -k "K1 or K2"` passes all three loading and splitting tests, including the indexed corpus check.
- [X] 7 (K3, K4, K6, K7, K8, 30 min). Implement `HelpSearch(client, embeddings, collection="quickbasket_help", min_score=0.6)` and `HelpSearch.search(query)`. **Files** `copilot/knowledge.py`. **Done when** `uv run --offline --no-sync pytest -q tests/test_knowledge.py -k "K3 or K6 or K7 or K8"` passes all five search tests.
- [X] 8 (K4, K5, 25 min). Wire `rebuild-index` into the existing CLI and Phase 2 settings, print counts, and close the Qdrant client. **Files** `copilot/cli.py`. **Done when** `uv run --offline --no-sync pytest -q tests/test_knowledge.py -k "K4 or K5"` passes the three CLI tests.
- [X] 9 (K1–K8, 15 min). Run the feature tests and full regression suite. **Files** `tests/test_knowledge.py` and the existing suite. **Done when** `uv run --offline --no-sync pytest -q tests/test_knowledge.py` passes all 11 tests and `uv run --offline --no-sync pytest -q` passes the full suite. Mark the spec Done after merge per the spec template.
