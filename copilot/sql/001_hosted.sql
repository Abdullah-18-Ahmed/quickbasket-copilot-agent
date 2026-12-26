CREATE SCHEMA IF NOT EXISTS quickbasket;
REVOKE ALL ON SCHEMA quickbasket FROM PUBLIC;

CREATE TABLE IF NOT EXISTS quickbasket.record_counters (
    kind text PRIMARY KEY CHECK (kind IN ('refund', 'customer_ticket', 'staff_ticket')),
    last_id bigint NOT NULL DEFAULT 0 CHECK (last_id >= 0)
);

INSERT INTO quickbasket.record_counters (kind)
VALUES ('refund'), ('customer_ticket'), ('staff_ticket')
ON CONFLICT (kind) DO NOTHING;

CREATE TABLE IF NOT EXISTS quickbasket.refunds (
    id bigint PRIMARY KEY CHECK (id > 0),
    order_id text NOT NULL CHECK (order_id ~ '^QB-[0-9]{4}$'),
    sku text NOT NULL,
    reason text NOT NULL,
    amount integer NOT NULL CHECK (amount >= 0)
);

CREATE UNIQUE INDEX IF NOT EXISTS refunds_one_per_line
    ON quickbasket.refunds (order_id, upper(sku));

CREATE TABLE IF NOT EXISTS quickbasket.staff_tickets (
    id bigint PRIMARY KEY CHECK (id > 0),
    summary text NOT NULL,
    category text NOT NULL,
    priority text NOT NULL,
    order_id text
);

CREATE TABLE IF NOT EXISTS quickbasket.customer_tickets (
    id bigint PRIMARY KEY CHECK (id > 0),
    customer_id text NOT NULL,
    order_id text,
    category text NOT NULL,
    priority text NOT NULL,
    status text NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'in_progress', 'waiting_on_customer', 'resolved', 'closed')),
    reason text NOT NULL,
    summary text NOT NULL,
    chat_summary text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    staff_reply text NOT NULL DEFAULT '',
    internal_note text NOT NULL DEFAULT '',
    sku text,
    amount integer CHECK (amount >= 0),
    refund_reason text,
    CHECK (num_nonnulls(sku, amount, refund_reason) IN (0, 3))
);

CREATE UNIQUE INDEX IF NOT EXISTS customer_active_order
    ON quickbasket.customer_tickets (customer_id, order_id)
    WHERE order_id IS NOT NULL AND status IN ('open', 'in_progress', 'waiting_on_customer');

CREATE UNIQUE INDEX IF NOT EXISTS customer_active_reason
    ON quickbasket.customer_tickets (customer_id, reason)
    WHERE order_id IS NULL AND status IN ('open', 'in_progress', 'waiting_on_customer');

CREATE INDEX IF NOT EXISTS customer_ticket_history
    ON quickbasket.customer_tickets (customer_id, id);

CREATE TABLE IF NOT EXISTS quickbasket.customer_sessions (
    token_hash bytea PRIMARY KEY CHECK (octet_length(token_hash) = 32),
    customer_id text NOT NULL,
    expires_at timestamptz NOT NULL
);

CREATE INDEX IF NOT EXISTS customer_session_expiration
    ON quickbasket.customer_sessions (expires_at);

CREATE TABLE IF NOT EXISTS quickbasket.customer_limits (
    customer_id text PRIMARY KEY,
    message_times timestamptz[] NOT NULL DEFAULT '{}',
    failed_login_times timestamptz[] NOT NULL DEFAULT '{}',
    locked_until timestamptz
);

CREATE TABLE IF NOT EXISTS quickbasket.chat_leases (
    customer_id text NOT NULL,
    chat_id text NOT NULL,
    holder uuid NOT NULL,
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (customer_id, chat_id)
);

CREATE TABLE IF NOT EXISTS quickbasket.audit_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    record jsonb NOT NULL CHECK (jsonb_typeof(record) = 'object')
);
