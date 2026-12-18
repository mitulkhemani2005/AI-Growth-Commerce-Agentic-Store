"""Run real SQL paths in a new interpreter so no existing singleton can point at the store."""
import json
import os
from pathlib import Path
import subprocess
import sys


def test_sql_workflow(tmp_path):
    root = Path(__file__).resolve().parents[1]
    product = json.loads((root / "data/inventory.json").read_text(encoding="utf-8"))[0]
    product.update(STOCK_REMAINING=1, PRICE=2000.10, BASE_PRICE=1500)
    (tmp_path / "inventory.json").write_text(json.dumps([product]), encoding="utf-8")
    env = dict(os.environ, NOVA_DATA_DIR=str(tmp_path), NOVA_STORAGE="sql", PYTHONPATH=str(root),
               NOVA_DATABASE_URL=os.getenv("NOVA_TEST_POSTGRES", ""), AI_ENABLED="false")
    subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).resolve())], env=env,
                   check=True, timeout=120, cwd=root)


def exercise():
    import hashlib
    import hmac
    from unittest.mock import patch
    from concurrent.futures import ThreadPoolExecutor
    from fastapi.testclient import TestClient
    if os.environ.get("NOVA_DATABASE_URL"):
        # This test must use an empty dedicated database, including in CI.
        import psycopg
        with psycopg.connect(os.environ["NOVA_DATABASE_URL"]) as conn:
            assert not conn.execute("SELECT to_regclass('nova_documents')").fetchone()[0], "Use a fresh test database"
    from backend.main import app
    from backend import database, settlement
    from backend.order_manager import order_manager
    from backend.inventory_manager import inventory_manager
    from backend.cart_manager import cart_manager
    from backend.reservations import active

    database.import_snapshots()
    database.import_snapshots()
    client = TestClient(app, raise_server_exceptions=False)
    sku = inventory_manager.get_all_products()[0]["id"]
    for uid in ("alice", "bob"):
        assert cart_manager.add_to_cart(uid, sku)["success"]

    def checkout(user):
        return client.post("/api/payment/create-order", headers={"Idempotency-Key":"attempt-1"},
                           json={"user_id": user, "shipping_address": "123 Example Road"})

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(checkout, ["alice", "bob"]))
    assert sorted(r.status_code for r in results) == [200, 409], [r.text for r in results]
    order = next(r.json() for r in results if r.status_code == 200)
    uid = order["cart"]["user_id"]
    ref = order["razorpay_order_id"]
    assert checkout(uid).json()["razorpay_order_id"] == ref
    assert order["amount"] == 200010
    payload = dict(user_id=uid, razorpay_order_id=ref, razorpay_payment_id="pay_demo",
                   razorpay_signature="sandbox_verified", shipping_address="changed")
    with patch.object(order_manager, "_write_orders", side_effect=RuntimeError("disk failure")):
        assert client.post("/api/payment/verify", json=payload).status_code == 500
    assert inventory_manager.get_all_products()[0]["STOCK_REMAINING"] == 1
    assert ref in active() and not order_manager.get_all_orders()
    for _ in range(2):
        reply = client.post("/api/payment/verify", json=payload)
        assert reply.status_code == 200, reply.text
    assert len(order_manager.get_all_orders()) == 1 and ref not in active()
    page = client.get("/api/orders", params={"user_id":uid, "limit":1}).json()
    assert page["count"] == 1 and len(page["orders"]) == 1
    assert "payment_details" not in page["orders"][0]
    assert inventory_manager.get_all_products()[0]["STOCK_REMAINING"] == 0
    assert order_manager.get_all_orders()[0]["shipping_address"] == "123 Example Road"
    with database.transaction(False):
        assert database.execute("SELECT COUNT(*) FROM nova_ledger WHERE order_id IS NOT NULL").fetchone()[0] == 1
    job_id = database.enqueue("cycle", {"agent":"ceo"})
    while True:
        job = database.claim()
        assert job
        database.finish(job, True)
        if job[0] == job_id:
            break
    with database.transaction(False):
        assert database.execute("SELECT state,body FROM nova_outbox WHERE id=?", (job_id,)).fetchone() == ("done", "{}")
    raw = json.dumps({"event":"payment.captured", "payload":{"payment":{"entity":{"id":"fake", "amount":1}}}}).encode()
    os.environ["RAZORPAY_WEBHOOK_SECRET"] = "disposable"
    signature = hmac.new(b"disposable", raw, hashlib.sha256).hexdigest()
    with patch.object(settlement, "PAYMENT_MODE", "razorpay"):
        for sig, expected in [("invalid",401), (signature,200), (signature,200)]:
            result = client.post("/api/payment/webhook", content=raw, headers={"x-razorpay-signature":sig})
            assert result.status_code == expected
    with database.transaction(False):
        assert database.execute("SELECT COUNT(*) FROM nova_outbox WHERE kind='provider'").fetchone()[0] == 1


if __name__ == "__main__":
    exercise()
