import json
import os
import subprocess
import sys
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend import access, public_demo
from backend.cart_manager import cart_manager
from backend.main import app


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setenv("NOVA_ACCESS_MODE", "public-demo")
    monkeypatch.delenv("NOVA_ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("NOVA_CUSTOMER_TOKENS", raising=False)
    with access._lock:
        access._limits.clear()
    return TestClient(app)


def headers():
    return {"X-Nova-Demo-Session": str(uuid4())}


def test_public_startup_without_tokens_and_persistent_sqlite(tmp_path):
    env = {**os.environ, "NOVA_ACCESS_MODE": "public-demo", "NOVA_STORAGE": "sql",
           "NOVA_DATABASE_URL": "", "NOVA_DATA_DIR": str(tmp_path), "PAYMENT_MODE": "demo",
           "AI_ENABLED": "false", "BACKGROUND_AGENTS_ENABLED": "false"}
    for name in ("NOVA_ADMIN_TOKEN", "NOVA_CUSTOMER_TOKENS"):
        env.pop(name, None)
    script = """
from uuid import uuid4
from fastapi.testclient import TestClient
from backend.main import app
with TestClient(app) as client:
    assert client.get('/api/health').json()['access_mode'] == 'public-demo'
    h = {'X-Nova-Demo-Session': str(uuid4())}
    product = client.get('/api/inventory').json()['products'][0]['id']
    assert client.post('/api/cart/add', headers=h, json={'user_id':'user_alex','product_id':product}).status_code == 200
"""
    subprocess.run([sys.executable, "-c", script], env=env, check=True, capture_output=True, text=True)
    assert (tmp_path / "public-demo" / "nova.sqlite3").exists()
    assert not (tmp_path / "nova.sqlite3").exists()
    check = """
from fastapi.testclient import TestClient
from backend.main import app
from backend.cart_manager import cart_manager
with TestClient(app):
    assert any(user['cart'] for user in cart_manager._read_users())
"""
    subprocess.run([sys.executable, "-c", check], env=env, check=True, capture_output=True, text=True)


def test_public_surfaces_and_sensitive_capabilities(demo):
    assert demo.get("/api/health").json()["access_mode"] == "public-demo"
    for path in ("/api/inventory", "/api/system/overview", "/api/admin/overview",
                 "/api/admin/runtime", "/api/admin/inventory", "/api/admin/agent-logs"):
        response = demo.get(path)
        assert response.status_code == 200
        for field in ('"BASE_PRICE"', '"message_bus_snapshot"', '"last_summary"', '"last_error"'):
            assert field not in response.text
    for method, path in (("get", "/api/admin/agent-memory"), ("get", "/api/v1/office/models"),
                         ("post", "/api/settings"), ("post", "/api/payment/webhook"),
                         ("post", "/api/payment/agent-autopay"), ("post", "/api/admin/reset-store"),
                         ("post", "/api/admin/inventory/update"), ("post", "/api/payment/credentials")):
        assert getattr(demo, method)(path, headers=headers()).status_code == 403
    assert demo.get("/api/cart").status_code == 400
    assert demo.get("/api/cart", headers={"X-Nova-Demo-Session": "invalid"}).status_code == 400


def test_customer_sessions_profiles_and_simulated_checkout(demo):
    first, second = headers(), headers()
    product = demo.get("/api/inventory").json()["products"][0]["id"]
    body = {"user_id": "user_alex", "product_id": product, "quantity": 1}
    assert demo.post("/api/cart/add", headers=first, json=body).status_code == 200
    assert demo.get("/api/cart?user_id=user_alex", headers=first).json()["item_count"] == 1
    assert demo.get("/api/cart?user_id=user_alex", headers=second).json()["item_count"] == 0
    assert demo.get("/api/cart?user_id=user_sarah", headers=first).json()["item_count"] == 0
    assert demo.post("/api/cart/add", headers=first, json={**body, "user_id": "user_real"}).status_code == 400
    assert demo.post("/api/cart/add", headers=first, json={**body, "quantity": 6}).status_code == 422
    quote = demo.post("/api/payment/create-order", headers=first,
                      json={"user_id": "user_alex", "shipping_address": "Private address"}).json()
    assert quote["is_sandbox"] and not quote["is_live_sdk"]
    payment = {"user_id": "user_alex", "razorpay_order_id": quote["razorpay_order_id"],
               "razorpay_payment_id": "pay_demo_test", "razorpay_signature": "sandbox_verified"}
    assert demo.post("/api/payment/verify", headers=second, json=payment).status_code == 400
    result = demo.post("/api/payment/verify", headers=first, json=payment)
    assert result.status_code == 200, result.text
    order = result.json()["order"]
    assert order["is_demo"] and "shipping_address" not in order
    assert len(demo.get("/api/orders?user_id=user_alex", headers=first).json()["orders"]) == 1
    assert demo.get("/api/orders?user_id=user_alex", headers=second).json()["orders"] == []
    assert len(demo.get("/api/admin/orders", headers=first).json()["orders"]) == 1
    assert demo.get("/api/admin/orders", headers=second).json()["orders"] == []
    assert demo.get("/api/orders/" + order["order_id"], headers=second).status_code == 404
    assert demo.get("/api/user", headers=first).json()["user_id"] == "user_alex"


def test_owner_chat_is_scoped_and_rate_limited(demo):
    first, second = headers(), headers()
    assert demo.post("/api/admin/chat", headers=first, json={"prompt": "Summarize store performance"}).status_code == 200
    assert demo.get("/api/admin/chat/history", headers=first).json()["messages"]
    assert demo.get("/api/admin/chat/history", headers=second).json()["messages"] == []
    assert demo.delete("/api/admin/chat/history", headers=first).status_code == 200
    assert demo.get("/api/admin/chat/history", headers=first).json()["messages"] == []
    for _ in range(7):
        assert demo.post("/api/admin/chat", headers=first, json={"prompt": "Store overview"}).status_code == 200
    assert demo.post("/api/admin/chat", headers=first, json={"prompt": "Store overview"}).status_code == 429


def test_cart_limits_also_apply_to_agent_tool_writes(demo):
    session = uuid4()
    user = public_demo.customer_id(session, "user_alex")
    product = demo.get("/api/inventory").json()["products"][0]["id"]
    assert cart_manager.add_to_cart(user, product, 5)["success"]
    assert not cart_manager.add_to_cart(user, product, 1)["success"]
    assert cart_manager.get_cart(user)["item_count"] == 5
    assert not cart_manager.apply_coupon(public_demo.customer_id(uuid4(), "user_alex"), "NOVA5")["success"]


def test_public_agent_cycles_are_limited(demo, monkeypatch):
    from backend import database
    monkeypatch.setattr(database, "ENABLED", True)
    monkeypatch.setattr(database, "enqueue", lambda *args: "demo-job")
    h = headers()
    for _ in range(2):
        response = demo.post("/api/admin/agents/trigger", headers=h, json={"agent_key": "price_manager"})
        assert response.status_code == 200 and response.json()["status"] == "QUEUED"
    assert demo.post("/api/admin/agents/trigger", headers=headers(),
                     json={"agent_key": "price_manager"}).status_code == 429


def test_public_mode_rejects_gateway_and_shared_database(monkeypatch):
    monkeypatch.setenv("NOVA_ACCESS_MODE", "public-demo")
    monkeypatch.setenv("NOVA_STORAGE", "sql")
    monkeypatch.setenv("NOVA_DATABASE_URL", "postgresql://example/database")
    with pytest.raises(RuntimeError, match="isolated SQLite"):
        access.check_config()
    monkeypatch.setenv("NOVA_DATABASE_URL", "")
    monkeypatch.setattr(access, "PAYMENT_MODE", "razorpay")
    with pytest.raises(RuntimeError, match="simulated payments"):
        access.check_config()
