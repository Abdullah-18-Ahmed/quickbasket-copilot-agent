# Tasks: Customer web chat

- Plan: [plan.md](plan.md)

> Each task takes 30 minutes or less. Finish the test tasks before feature code. Tick a task only after its check passes and report it for review as required by AGENTS.md.

Use `uv run --offline --no-sync pytest -q tests/test_web_chat.py` for the feature tests. Use the existing Playwright and FastAPI test fixtures as patterns. Keep missing feature behavior separate from browser or fixture setup errors.

- [X] 1 (W1, W2, 30 min). Set up the offline browser fixture and write the login and pending-send tests. Files `tests/test_web_chat.py`. **Done when** selecting `W1a or W1b or W2a` collects three tests with the fixture able to launch the browser and reach the fake-backed app.
- [X] 2 (W3, W4, W5, 25 min). Write the source, chat ticket, and My tickets tests. Files `tests/test_web_chat.py`. **Done when** selecting `W3a or W4a or W5a` collects three tests, with the help response and private ticket data prepared offline.
- [X] 3 (W6, W7, 25 min). Write the human handover, New chat, and logout tests. Files `tests/test_web_chat.py`. **Done when** selecting `W6a or W7a or W7b` collects three tests, with checks for the handover reason, chat ID, and old token.
- [X] 4 (W8, 25 min). Write the 375-pixel layout and browser request and asset tests. Files `tests/test_web_chat.py`. **Done when** selecting `W8a or W8b` collects two tests, with external destinations blocked and only fake secrets used.
- [X] 5 (W1–W8, 10 min). Record the red baseline. **Done when** `--collect-only` reports exactly 11 tests and the feature run fails for missing web chat behavior.
- [X] 6 (W1–W8, 25 min). Add the customer page and local assets, and serve them from `create_app` after the customer routes. Files `web/index.html`, `web/styles.css`, `web/app.js`, and `copilot/api.py`. **Done when** the fake-backed app serves the login page and assets and the existing customer API tests pass.
- [X] 7 (W1, W7, 25 min). Connect the login form to `POST /api/login`, validate the two inputs, and keep the token in page memory. Files `web/index.html` and `web/app.js`. **Done when** `W1a or W1b` passes.
- [X] 8 (W2, W3, W4, 30 min). Wire chat submission, pending and error feedback, and reply rendering with per-turn sources and ticket details. Files `web/index.html`, `web/app.js`, and `web/styles.css`. **Done when** `W2a or W3a or W4a` passes and a failed chat request restores Send.
- [X] 9 (W5, W6, 25 min). Load My tickets and send the human handover message through the current chat. Files `web/index.html` and `web/app.js`. **Done when** `W5a or W6a` passes.
- [X] 10 (W7, 25 min). Connect New chat and Log out, handle expired sessions, and discard late responses that belong to the previous chat or session. Files `web/app.js`. **Done when** `W7a or W7b` passes and an offline check confirms a delayed old reply stays out of a fresh chat.
- [X] 11 (W8, 25 min). Finish the responsive layout and check the public assets and browser requests. Files `web/styles.css` and `web/app.js`. **Done when** `W8a or W8b` passes.
- [X] 12 (W1–W8, 20 min). Read the diff and run the feature tests and the full regression suite. **Done when** all 11 feature tests pass, `uv run --offline --no-sync pytest -q` is green, and the diff stays within the feature scope. Keep the spec status for the review and merge workflow.
