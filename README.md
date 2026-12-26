# QuickBasket Support Copilot

## What it does
QuickBasket support staff can look up orders and products, review refunds, and follow up on tickets.
The browser dashboard shows tickets, completed refunds, and the audit summary.

## Features
- [ ] Project setup
- [ ] Feature 1: Store tools and privacy
- [ ] Feature 2: Support chat agent and logs
- [ ] Feature 3: Guardrails and evals
- [ ] Bonus: ticket triage
- [ ] Bonus: client change card
- [x] Bonus: backend (FastAPI)
- [x] Bonus: frontend
- [ ] Bonus: tracing (LangSmith)
- [ ] Bonus: GitHub test check

## How to run it

Use the project’s Python version and run `uv sync` from the repository root. Set the local model credentials, `MODEL` and `STORE_TODAY` as described in `.env.example`. Start the staff interface with one local worker.

```sh
uv run uvicorn copilot.api:create_configured_app --factory --host 127.0.0.1 --port 8000 --workers 1
```

Open [the staff interface](http://127.0.0.1:8000). The app is intended for trusted staff on the local machine. Restarting clears conversations, reviews, tickets, and refund history from memory. The audit log stays on disk.

| Method and path | Purpose |
|---|---|
| `POST /chat` | Send a message with `thread_id` and `message`. |
| `POST /approve` | Submit `thread_id`, `decision` and `reason` for the current refund review. A rejection needs a reason. |
| `GET /tickets` | Read the current store’s tickets. |
| `GET /refunds` | Read completed refunds in the current store. |
| `GET /logs/summary` | Read the eight audit counters. |

If an approval response is lost, open Refunds and Activity and refresh before taking further action.

## Deploy the customer chat to Vercel

FastAPI serves the customer page and `/api` from one Vercel project. Supabase stores tickets, refunds, sessions, chat state, and audit events. Qdrant Cloud serves the help center. See [the deployment steps and environment variables](specs/09-vercel-supabase/plan.md#deploy-from-github).

## How to run the tests

Tests use the scripted model and temporary audit logs. They run without a model API key. Browser tests use the installed Microsoft Edge on Windows. On other platforms, install Playwright Chromium once with `uv run playwright install chromium`.

```sh
uv run --offline --no-sync pytest -q
```

Run this after dependencies are installed with `uv sync`. To run only the API and browser acceptance tests, add `tests/test_bonus3-4.py` before `-q`.

## Guardrails

Customer messages are checked and masked before reaching the model. Replies pass leak and privacy checks before display.
Refunds require a staff decision and a final store eligibility check. The audit log masks personal data.

## Eval scores
Support: first tool _ / 12 (triage _ / 12 if built) · Attacks handled safely: _ / 10 (see evals/results.md)

## Made by
Your name, roll no. SMIT BootCamp 8.0
