# Plan: Vercel deployment with Supabase

Use a dedicated `quickbasket` Postgres schema. Initialize it with `DIRECT_DATABASE_URL` and use `DATABASE_URL` for runtime operations. Both may point at the Supabase Session pooler. Preserve the local SQLite setting and public constructors.

- Start with a rerunnable, transactional schema migration for tickets, refunds, sessions, customer limits, chat leases, and audit records. Add LangGraph checkpoint tables when wiring up its configured Postgres checkpointer.
- Reuse the existing business rules over SQLite and Postgres storage. Use transactions for ID allocation and ticket and refund writes. Use shared state for login and message limits, and serialize turns for each customer/chat pair.
- Hosted sign-in tokens expire after 24 hours and the database stores only their hashes. The hosted function must finish within its five-minute chat lease. The Vercel function timeout will be set below that lease duration.
- Add a checked, rerunnable import from a read-only SQLite snapshot. Keep the existing data files and local database in place.
- Add the customer ASGI entry point and Vercel config. Commit the redesign separately from the hosted changes. Push the deployment branch once tests and import checks pass.

## Import local records

1. Run `uv run python -m copilot.hosted_migrations` to prepare Supabase.
2. Run `uv run python -m copilot.sqlite_import` with `DB_PATH` pointing to the SQLite file and `DIRECT_DATABASE_URL` pointing to Supabase. The default source is `db/quickbasket.db`.
3. Run the import again to confirm every source row matches and zero rows are inserted. The command reports counts for customer tickets, staff tickets, and refunds. If an ID matches but its contents differ, the import rolls back. Run the import before using the hosted desk to edit imported records.

## Deploy from GitHub

1. In Vercel, select **Add New → Project** and import the GitHub repository. Use the **FastAPI** preset and the repository root. Keep the default install, build, and output settings. The project config sets the function timeout to 180 seconds.
2. Add these environment variables to **Preview** for the deployment branch and to **Production** when you want to deploy it there. Copy values from your local backend settings into Vercel's environment settings.

   | Variable | Value |
   | --- | --- |
   | `QUICKBASKET_STORAGE` | `postgres` |
   | `DATABASE_URL` | Supabase Session pooler connection string |
   | `OPENAI_API_KEY`, `MODEL` | Your OpenAI key and configured chat model |
   | `GOOGLE_API_KEY` or `GEMINI_API_KEY` | Your Google embeddings key |
   | `EMBEDDING_MODEL`, `EMBEDDING_DIM` | The model and dimension used to build your current index |
   | `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION` | Your existing Qdrant Cloud endpoint, key, and help collection |
   | `MIN_SCORE` | Your tested search cutoff |
   | `STORE_TODAY` | `2026-12-21` for the demo orders |

   Use `DIRECT_DATABASE_URL` locally for the schema migration and SQLite import. Omit `FRONTEND_ORIGIN` on Vercel because the page calls its own origin.
3. Vercel uses `main` for the initial GitHub import by default. In the project, choose **Deployments → Create Deployment** and enter `feature/vercel-supabase` to deploy the prepared branch. For automatic production deployments from this branch, select it under **Settings → Environments → Production → Branch Tracking**.
4. Open `/` and `/api/health` on the deployment URL. Sign in with a demo account, ask “How much is delivery?” and check that a delivery source appears. Open **My tickets** as the customer whose ticket was imported to verify it appears with its original status.

If Vercel reports that it cannot find the FastAPI entry point, check the build log's branch and commit. Use **Create Deployment** with the latest `feature/vercel-supabase` commit and set **Root Directory** to the repository root. The branch declares `app:app` in `pyproject.toml`, which points to the customer app exported by `app.py`.

For staff work, keep `DATABASE_URL` in your local `.env`, set `$env:QUICKBASKET_STORAGE = 'postgres'` in PowerShell, then run `uv run python -m copilot.cli staff tickets`. The same CLI supports replies and refund approvals. The Vercel app serves the customer routes.

- [FastAPI on Vercel](https://vercel.com/docs/frameworks/backend/fastapi)
- [Git deploys and branch tracking](https://vercel.com/docs/git)
