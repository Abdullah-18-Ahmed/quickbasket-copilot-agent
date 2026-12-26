# Spec: Vercel deployment with Supabase

- Status: Ready for Vercel deployment

The customer website and FastAPI should run from one Vercel project. Hosted instances share Supabase Postgres for tickets, refunds, login sessions, chat history, customer limits, and masked audit events. The help center uses the existing Qdrant Cloud collection.

## Acceptance criteria

- The hosted schema allows only one paid refund per order item, including alternate SKU casing. A customer has at most one active ticket per order or per reason when there is no order.
- The customer API keeps its public contract and derives the acting customer from the login session. Sessions, limits, and chat history work across app instances. Concurrent requests for one chat cannot overwrite its history.
- Staff can manage hosted tickets using the terminal desk. Approval rechecks eligibility, pays once, and resolves the ticket in a single transaction. Existing local SQLite and scripted test workflows remain available.
- Import the existing SQLite tickets and refunds into Supabase with their original IDs and statuses. Report the verified counts. Repeating the import must not duplicate records or silently overwrite conflicts.
- Vercel serves the web chat and customer API on the same origin. Secrets stay on the backend. Hosted audit events retain the existing redaction rules and log fields.
