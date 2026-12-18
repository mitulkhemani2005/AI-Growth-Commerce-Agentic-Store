"""Transactional store for local SQLite and PostgreSQL. Legacy JSON is import-only in SQL mode."""
import json
import os
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from backend.config import DATA_DIR

URL = os.getenv("NOVA_DATABASE_URL", "").strip()
ENABLED = os.getenv("NOVA_STORAGE", "sql") == "sql"
if URL and not URL.startswith(("postgresql://", "postgres://")):
    raise RuntimeError("Expected a PostgreSQL URL. Leave NOVA_DATABASE_URL empty for SQLite.")
DB_PATH = DATA_DIR / "nova.sqlite3"
_local = threading.local()
_init = threading.RLock()
_ready = False
COLLECTIONS = {"orders": "order_id", "inventory": "id", "users": "user_id", "payment_intents": None}
DOCUMENTS = {"retired_test_payments", "chat_sessions", "treasury", "reservations", "webhook_receipts", "refund_requests", "worker_state", "restock_policy",
             "agent_tasks", "idempotency_records", "campaigns", "reviews", "buyer_agents", "agents_office",
             "office_products", "agent_logs", "agent_messages", "agent_conversations", "agent_salaries",
             "agent_memory", "agent_rl", "agent_alerts", "checkout_keys", "worker_commands"}


def paise(value):
    return int((Decimal(str(value)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def source(path):
    p = Path(path)
    if ENABLED and p.parent == DATA_DIR and p.suffix == ".json" and (p.stem in COLLECTIONS or p.stem in DOCUMENTS):
        return p.stem
    return None


def engine():
    return ("PostgreSQL" if URL else "SQLite") if ENABLED else "JSON"


def execute(query, args=()):
    return _local.conn.execute(query.replace("?", "%s") if URL else query, args)


def connected():
    return getattr(_local, "conn", None) is not None


def connect():
    if URL:
        import psycopg
        return psycopg.connect(URL, connect_timeout=5)
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=12)
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA journal_mode=WAL")
    return db


def migrate():
    global _ready
    if _ready:
        return
    with _init:
        if _ready:
            return
        for statement in Path(__file__).with_name("schema.sql").read_text(encoding="utf-8").split(";"):
            if statement.strip():
                execute(statement)
        execute("INSERT INTO nova_migrations(version) VALUES(1) ON CONFLICT DO NOTHING")
        _local.migrating = True


@contextmanager
def transaction(write=True):
    global _ready
    if not ENABLED or connected():
        yield
        return
    conn = connect()
    _local.conn = conn
    _local.migrating = False
    try:
        if URL:
            if write or not _ready:
                execute("SELECT pg_advisory_xact_lock(71800131)")
        else:
            execute("BEGIN IMMEDIATE" if write or not _ready else "BEGIN")
        migrate()
        yield
        conn.commit()
        if _local.migrating:
            _ready = True
    except BaseException:
        conn.rollback()
        raise
    finally:
        _local.conn = None
        conn.close()


def _json(value):
    return json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":"))


def read(key, factory):
    with transaction(write=False):
        record = execute("SELECT body FROM nova_documents WHERE name=?", (key,)).fetchone()
        if record is None:
            path = DATA_DIR / (key + ".json")
            seed = json.loads(path.read_text(encoding="utf-8")) if path.exists() else factory()
            if key == "inventory" and not seed:
                raise RuntimeError("Seed inventory.json before initializing the database.")
            return seed
        if key not in COLLECTIONS:
            return json.loads(record[0])
        rows = execute("SELECT entity_id,body FROM nova_entities WHERE kind=? ORDER BY position", (key,)).fetchall()
        if key == "payment_intents":
            return {k: json.loads(body) for k, body in rows}
        return [json.loads(body) for _, body in rows]


def write(key, data):
    with transaction():
        body = "null" if key in COLLECTIONS else _json(data)
        execute("INSERT INTO nova_documents(name,body) VALUES(?,?) ON CONFLICT(name) DO UPDATE SET body=excluded.body", (key, body))
        if key in COLLECTIONS:
            previous = {row[0]: row[1:] for row in execute(
                "SELECT entity_id,body,position FROM nova_entities WHERE kind=?", (key,)).fetchall()}
            pairs = data.items() if key == "payment_intents" else ((entry[COLLECTIONS[key]], entry) for entry in data)
            seen = set()
            for pos, (identity, entry) in enumerate(pairs):
                if not identity or identity in seen:
                    raise ValueError("Missing or duplicate identifier in " + key)
                seen.add(identity)
                raw = _json(entry)
                if previous.pop(identity, None) == (raw, pos):
                    continue
                stock = entry.get("STOCK_REMAINING") if key == "inventory" else None
                amount = entry.get("amount") if key == "payment_intents" else paise(entry.get("total", entry.get("PRICE", 0)))
                pid = entry.get("razorpay_payment_id") if key == "orders" and not entry.get("payment_details", {}).get("is_demo") else None
                execute("""INSERT INTO nova_entities(kind,entity_id,body,position,owner_id,stock,amount_paise,payment_id,created)
                        VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(kind,entity_id) DO UPDATE SET body=excluded.body,
                        position=excluded.position,owner_id=excluded.owner_id,stock=excluded.stock,
                        amount_paise=excluded.amount_paise,payment_id=excluded.payment_id,created=excluded.created""",
                        (key, identity, raw, pos, entry.get("user_id"), stock, amount, pid, str(entry.get("created_at", ""))))
            for identity in previous:
                execute("DELETE FROM nova_entities WHERE kind=? AND entity_id=?", (key, identity))
        if key == "treasury":
            for tx in data.get("transactions", []):
                execute("""INSERT INTO nova_ledger(tx_id,kind,order_id,amount_paise,balance_paise,created)
                        VALUES(?,?,?,?,?,?) ON CONFLICT(tx_id) DO NOTHING""",
                        (tx["id"], tx["type"], tx.get("order_id"), paise(tx["amount"]),
                         paise(tx.get("balance_after", 0)), tx["timestamp"]))


def import_snapshots():
    """One atomic, idempotent migration. Files remain available for rollback."""
    if not ENABLED:
        return
    with transaction():
        for key in sorted(set(COLLECTIONS) | DOCUMENTS):
            if execute("SELECT 1 FROM nova_documents WHERE name=?", (key,)).fetchone():
                continue
            path = DATA_DIR / (key + ".json")
            if path.exists():
                rows = json.loads(path.read_text(encoding="utf-8"))
                write(key, rows)
                if read(key, dict) != rows:
                    raise RuntimeError("Migration validation failed for " + key)


def orders_page(owner, offset, limit):
    """Use the indexed owner column and only deserialize the requested page."""
    with transaction(False):
        where = " FROM nova_entities WHERE kind='orders' AND owner_id=?"
        count = execute("SELECT COUNT(*)" + where, (owner,)).fetchone()[0]
        page = execute("SELECT body" + where + " ORDER BY created DESC,position DESC LIMIT ? OFFSET ?",
                       (owner, limit, offset)).fetchall()
        return count, [json.loads(row[0]) for row in page]


def enqueue(kind, payload, identity=None):
    with transaction():
        uid = identity or uuid.uuid4().hex
        execute("""INSERT INTO nova_outbox(id,kind,body,due,state,attempts)
                   VALUES(?,?,?,?,'queued',0) ON CONFLICT(id) DO NOTHING""", (uid, kind, _json(payload), time.time()))
        return uid


def claim():
    with transaction():
        now = time.time()
        job = execute("""SELECT id,kind,body,attempts FROM nova_outbox
                         WHERE state IN ('queued','running') AND due<=? ORDER BY CASE WHEN kind='provider' THEN 0 ELSE 1 END,due LIMIT 1""", (now,)).fetchone()
        if not job:
            return None
        token = uuid.uuid4().hex
        execute("UPDATE nova_outbox SET state='running',due=?,lease=?,attempts=attempts+1 WHERE id=?",
                (now + 300, token, job[0]))
        return job[0], job[1], json.loads(job[2]), job[3] + 1, token


def finish(job, ok):
    with transaction():
        state = "done" if ok else ("dead" if job[3] >= 5 else "queued")
        execute("UPDATE nova_outbox SET state=?,due=?,lease=NULL,body=CASE WHEN ?='done' THEN '{}' ELSE body END WHERE id=? AND lease=?",
                (state, time.time() + 2 ** min(job[3], 8), state, job[0], job[4]))
