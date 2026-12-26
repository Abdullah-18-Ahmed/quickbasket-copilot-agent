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
