"""The buyer worker pays through a test order and uses the normal AP2 settlement path."""

import hashlib
import hmac
import random
import time
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import access, buyer_checkout, main, settlement
from backend.background_workers import BackgroundAgentWorker
from backend.buyer_agents import buyer_agents_fleet
from backend.inventory_manager import inventory_manager
from backend.order_manager import order_manager
from backend.payment_manager import payment_manager
from backend.treasury_manager import treasury_manager


@pytest.fixture
def gateway(monkeypatch):
    for module in (access, main, settlement):
        monkeypatch.setattr(module, "PAYMENT_MODE", "razorpay")
        monkeypatch.setattr(module, "RAZORPAY_TEST", True, raising=False)
    provider = MagicMock()
    monkeypatch.setattr(payment_manager, "mode", "razorpay")
    monkeypatch.setattr(payment_manager, "key_id", "rzp_test_unit")
    monkeypatch.setattr(payment_manager, "client", provider)
    return provider


@pytest.mark.asyncio
async def test_buyer_checkout_uses_ap2_provider_and_settles_once(gateway, monkeypatch):
    buyer = "buyer_sophia"
    ref = "order_test_buyer"
    paid = "pay_test_buyer"
    gateway.order.create.side_effect = lambda data: {**data, "id": ref}
    gateway.order.payments.return_value = {"items": []}
    stock_before = {p["id"]: p["STOCK_REMAINING"] for p in inventory_manager.get_all_products()}
    balance_before = treasury_manager.get_summary()["total_sales_revenue"]

    async def test_bank(order, intent, frontend):
        assert order == ref and frontend.startswith("http://127.0.0.1:")
        assert intent["ap2"] and intent["mandates"]["payment_signature"]
        assert intent["transaction_id"] == gateway.order.create.call_args.kwargs["data"]["notes"]["ap2_transaction_id"]
        gateway.payment.fetch.return_value = {
            "id": paid,
            "order_id": ref,
            "status": "captured",
            "currency": "INR",
            "amount": intent["amount"],
        }
        signature = hmac.new(payment_manager.key_secret.encode(), f"{ref}|{paid}".encode(), hashlib.sha256).hexdigest()
        return {"razorpay_order_id": ref, "razorpay_payment_id": paid, "razorpay_signature": signature}

    wire = AsyncMock(side_effect=test_bank)
    monkeypatch.setattr(buyer_checkout, "hosted_test_checkout", wire)
    worker = BackgroundAgentWorker()
    for _ in range(2):
        result = await worker.trigger_buyers(buyer, run_id="stable-test-job")
        assert result["success"], result
    gateway.order.create.assert_called_once()
    wire.assert_awaited_once()
    orders = order_manager.get_orders_by_user(buyer)
    assert len(orders) == 1
    order = orders[0]
    assert order["payment_details"]["ap2_transaction_id"]
    assert order["status"] == "Confirmed"
    assert order["payment_details"]["razorpay_payment_id"] == paid
    assert gateway.order.create.call_args.kwargs["data"]["receipt"] == order["order_id"]
    assert order["payment_details"]["razorpay_receipt"] == order["order_id"]
    for item in order["items"]:
        sku = item["id"]
        assert inventory_manager.get_product_by_id(sku)["STOCK_REMAINING"] == stock_before[sku] - item["quantity"]
    assert round(treasury_manager.get_summary()["total_sales_revenue"] - balance_before, 2) == order["total"]
    buyers = TestClient(main.app).get("/api/admin/buyers").json()
    assert buyers["mode"] == "razorpay_test" and buyers["count"] == 5
    shopper = next(row for row in buyers["buyers"] if row["id"] == buyer)
    assert shopper["orders_count"] == 1 and shopper["last_gateway_order"]["order_id"] == order["order_id"]
    assert shopper["last_gateway_order"]["items"] == order["items"]
    assert shopper["last_gateway_order"]["razorpay_order_id"] == ref
    assert shopper["last_gateway_order"]["razorpay_payment_id"] == paid


def test_random_baskets_vary_and_respect_stock_holds_and_checkout_cap():
    products = [
        {"id": f"sku{i}", "PRICE": 2300 + i * 400, "STOCK_REMAINING": 10, "PRODUCT_TYPE": "Audio"}
        for i in range(6)
    ]
    by_id = {item["id"]: item for item in products}
    rng = random.Random(1961)
    baskets = [buyer_checkout.choose_basket(products, {"sku0": 10, "sku2": 8}, ["Audio"], rng=rng)
               for _ in range(50)]
    assert len({tuple(basket) for basket in baskets}) > 20
    assert len({len(basket) for basket in baskets}) > 1
    assert any(quantity > 1 for basket in baskets for _, quantity in basket)
    for basket in baskets:
        assert 1 <= len(basket) <= 4
        assert len({sku for sku, _ in basket}) == len(basket)
        assert sum(buyer_checkout.paise(by_id[sku]["PRICE"]) * quantity for sku, quantity in basket) <= buyer_checkout.LIMIT
        assert all(sku != "sku0" and 1 <= qty <= (2 if sku == "sku2" else 5) for sku, qty in basket)


@pytest.mark.asyncio
async def test_buyer_reconciles_capture_after_lost_callback(gateway, monkeypatch):
    buyer = buyer_agents_fleet.get_buyer_by_id("buyer_sophia")
    ref = "order_test_reconcile_buyer"
    gateway.order.create.side_effect = lambda data: {**data, "id": ref}
    _, intent = buyer_checkout.prepare(buyer, "first-job")
    payment = {
        "id": "pay_test_reconcile_buyer",
        "order_id": ref,
        "status": "captured",
        "currency": "INR",
        "amount": intent["amount"],
    }
    gateway.order.payments.return_value = {"items": [payment]}
    gateway.payment.fetch.return_value = payment
    runner = AsyncMock()
    monkeypatch.setattr(buyer_checkout, "hosted_test_checkout", runner)
    first = await buyer_checkout.run(buyer, "recovery-job", "http://127.0.0.1:5173")
    retry = await buyer_checkout.run(buyer, "recovery-job", "http://127.0.0.1:5173")
    assert first["order_id"] == retry["order_id"]
    assert len(order_manager.get_orders_by_user(buyer["id"])) == 1
    gateway.order.create.assert_called_once()
    runner.assert_not_awaited()


@pytest.mark.asyncio
async def test_due_buyer_keeps_interval_without_running_other_buyers(gateway, monkeypatch):
    action = AsyncMock(return_value={"success": True})
    monkeypatch.setattr(buyer_agents_fleet, "_gateway_buyer", action)
    now = time.time()
    buyer_agents_fleet.store.mutate(
        lambda rows: [
            {**b, "next_purchase_ts": now - 1 if b["id"] == "buyer_sophia" else now + 3600, "interval_seconds": 75}
            for b in rows
        ]
    )
    untouched = buyer_agents_fleet.get_buyer_by_id("buyer_alex")
    assert len(await buyer_agents_fleet.check_due_buyers()) == 1
    assert action.call_args.args[0] == "buyer_sophia"
    buyer = buyer_agents_fleet.get_buyer_by_id("buyer_sophia")
    assert buyer["next_purchase_ts"] == buyer["last_action_ts"] + 75
    assert buyer_agents_fleet.get_buyer_by_id("buyer_alex") == untouched
    assert await buyer_agents_fleet.check_due_buyers() == []


def test_buyer_worker_rejects_live_credentials_before_contacting_provider(gateway, monkeypatch):
    monkeypatch.setattr(payment_manager, "key_id", "rzp_live_unusable")
    with pytest.raises(HTTPException) as error:
        buyer_checkout.prepare({"id": "buyer_sophia"}, "attempt-1")
    assert error.value.status_code == 503
    assert not gateway.mock_calls
