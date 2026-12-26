# Tasks: Vercel deployment with Supabase

- [X] 1. Add the initial Postgres schema and explicit migration command. Verify the migration is rerunnable, the database enforces ticket and refund constraints, and the offline suite is green.
- [X] 2. Wire hosted ticket and refund storage into the customer API and staff desk. Verify concurrent approvals, ticket reuse, and SQLite compatibility.
- [X] 3. Wire hosted session, chat, limit, and audit storage. Verify authorization, chat isolation, and guardrail boundaries across two app instances.
- [X] 4. Import the local SQLite records and verify preserved IDs and counts.
- [X] 5. Add the customer-only Vercel entry point, verify the web chat, commit the redesign separately, and push `feature/vercel-supabase`.
