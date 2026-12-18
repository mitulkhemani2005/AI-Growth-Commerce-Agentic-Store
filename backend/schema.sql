CREATE TABLE IF NOT EXISTS nova_migrations (version INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS nova_documents (name TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS nova_entities (
 kind TEXT NOT NULL REFERENCES nova_documents(name), entity_id TEXT NOT NULL, body TEXT NOT NULL,
 position INTEGER NOT NULL, owner_id TEXT, stock INTEGER CHECK(stock >= 0),
 amount_paise BIGINT CHECK(amount_paise >= 0), payment_id TEXT UNIQUE, created TEXT NOT NULL,
 PRIMARY KEY(kind,entity_id)
);
CREATE INDEX IF NOT EXISTS nova_owner_orders ON nova_entities(kind,owner_id,created DESC);
CREATE INDEX IF NOT EXISTS nova_stock ON nova_entities(kind,stock);
CREATE TABLE IF NOT EXISTS nova_ledger (
 tx_id TEXT PRIMARY KEY, kind TEXT NOT NULL, order_id TEXT, amount_paise BIGINT NOT NULL,
 balance_paise BIGINT NOT NULL, created TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS nova_ledger_order ON nova_ledger(order_id);
CREATE TABLE IF NOT EXISTS nova_outbox (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL, due DOUBLE PRECISION NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('queued','running','done','dead')), attempts INTEGER NOT NULL, lease TEXT
);
CREATE INDEX IF NOT EXISTS nova_outbox_due ON nova_outbox(state,due);
