"""Exercise the owner reset entry point in demo, Razorpay test, and protected profiles."""

import asyncio
import time
from uuid import uuid4

import pytest

from fastapi.testclient import TestClient

from backend import access, main, settlement
from backend.cart_manager import cart_manager
from backend.inventory_manager import inventory_manager
from backend.payment_manager import payment_manager
from backend.reservations import holds
from backend.treasury_manager import treasury_manager


def enable_test_profile(monkeypatch):
    for module in (main, access, settlement):
        monkeypatch.setattr(module, "PAYMENT_MODE", "razorpay")
        monkeypatch.setattr(module, "RAZORPAY_TEST", True)
    monkeypatch.setattr(access, "_limits", {})


def test_razorpay_test_shoppers_start_enabled_by_default(monkeypatch):
    from backend.background_workers import BackgroundAgentWorker

    enable_test_profile(monkeypatch)
    monkeypatch.delenv("BUYER_SIMULATION_ENABLED", raising=False)
    assert BackgroundAgentWorker().agent_states["buyer_agents"]["enabled"] is True


def test_razorpay_test_reset_clears_store_records(monkeypatch):
    enable_test_profile(monkeypatch)
    client = TestClient(main.app)
    product = inventory_manager.get_all_products()[0]
    assert cart_manager.add_to_cart("reset_buyer", product["id"])["success"]
    headers = {"X-Nova-Chat-Session": str(uuid4())}
    history = "/api/chat/history?user_id=reset_buyer"
    assert client.post("/api/chat", headers=headers, json={"user_id": "reset_buyer", "prompt": "Show laptops"}).is_success
    assert client.get(history, headers=headers).json()["messages"]
    main.buyer_agents_fleet.store.mutate(
        lambda rows: [{**b, "orders_count": 2, "last_simulation": {"order_id": "SIM-OLD"}} for b in rows]
    )
    treasury_manager.deposit_sales(20, "reset-sale", "A test order", "Buyer")
    response = client.post("/api/admin/reset-store")
    assert response.is_success, response.text
    assert response.json()["bank_balance"] == 10000
    assert response.json()["products_reset"] == len(inventory_manager.get_all_products())
    assert all(p["STOCK_REMAINING"] == 0 for p in inventory_manager.get_all_products())
    assert treasury_manager.get_summary()["total_sales_revenue"] == 0
    assert not cart_manager.get_cart("reset_buyer")["items"]
    assert not client.get(history, headers=headers).json()["messages"]
    assert not main.order_manager.get_all_orders()
    assert all(b["orders_count"] == 0 and "last_simulation" not in b for b in main.buyer_agents_fleet.get_all_buyers())
    assert all(a["actions_count"] == 0 for a in main.background_worker.get_status()["agents"].values())


def test_razorpay_test_reset_retires_open_checkout_and_ignores_late_event(monkeypatch):
    enable_test_profile(monkeypatch)
    ref = "order_reset_guard"
    payment_manager._intents.mutate(
        lambda rows: {**rows, ref: {"is_sandbox": False, "user_id": "buyer", "amount": 200000}}
    )
    holds.mutate(lambda rows: {**rows, ref: {"expires_at": time.time() + 120, "owner": "buyer", "units": {}}})
    settlement.refunds.set({"pay_test": {"status": "review"}})
    response = TestClient(main.app).post("/api/admin/reset-store")
    assert response.is_success, response.text
    assert all(p["STOCK_REMAINING"] == 0 for p in inventory_manager.get_all_products())
    assert not holds.get() and not payment_manager._intents.get() and not settlement.refunds.get()
    settlement.process_event({"event": "payment.captured", "order_id": ref})
    settlement.process_event({"event": "refund.processed", "payment_id": "pay_test"})
    assert not main.order_manager.get_all_orders()
    assert not main.background_worker.resetting


def test_protected_store_reset_is_unavailable(monkeypatch):
    monkeypatch.setattr(access, "PAYMENT_MODE", "razorpay")
    monkeypatch.setattr(access, "RAZORPAY_TEST", False)
    response = TestClient(main.app).post("/api/admin/reset-store")
    assert response.status_code == 403
    assert not access.store_reset_available()


@pytest.mark.asyncio
async def test_reset_stops_inflight_shopper_before_wiping_store(monkeypatch):
    enable_test_profile(monkeypatch)
    worker = main.background_worker
    reset_signal = asyncio.Event()
    monkeypatch.setattr(worker, "reset_requested", reset_signal)
    shopper_started = asyncio.Event()

    async def shopper():
        async with main.delivery_lock:
            shopper_started.set()
            await reset_signal.wait()
            assert worker.resetting

    task = asyncio.create_task(shopper())
    await shopper_started.wait()
    response = await asyncio.wait_for(main.reset_store_complete(), timeout=3)
    await task
    assert response["success"]
    assert not reset_signal.is_set()
    assert not worker.resetting
