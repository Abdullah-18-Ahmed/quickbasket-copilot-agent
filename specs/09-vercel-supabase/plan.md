# Plan: Vercel deployment with Supabase

Use a dedicated `quickbasket` Postgres schema. Initialize it with `DIRECT_DATABASE_URL` and use `DATABASE_URL` for runtime operations. Both may point at the Supabase Session pooler. Preserve the local SQLite setting and public constructors.

- Start with a rerunnable, transactional schema migration for tickets, refunds, sessions, customer limits, chat leases, and audit records. Add LangGraph checkpoint tables when wiring up its configured Postgres checkpointer.
- Reuse the existing business rules over SQLite and Postgres storage. Use transactions for ID allocation and ticket and refund writes. Use shared state for login and message limits, and serialize turns for each customer/chat pair.
- Hosted sign-in tokens expire after 24 hours and the database stores only their hashes. The hosted function must finish within its five-minute chat lease. The Vercel function timeout will be set below that lease duration.
- Add a checked, rerunnable import from a read-only SQLite snapshot. Keep the existing data files and local database in place.
- Add the customer ASGI entry point and Vercel config. Commit the redesign separately from the hosted changes. Push the deployment branch once tests and import checks pass.
