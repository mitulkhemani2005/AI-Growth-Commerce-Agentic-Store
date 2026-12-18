import pytest
from fastapi.testclient import TestClient
from backend.main import app
import asyncio
import os
import json
from backend.treasury_manager import treasury_manager
from backend.inventory_manager import inventory_manager
from backend.salary_manager import salary_manager
from backend.buyer_agents import buyer_agents_fleet
from backend.admin_agents import ceo_agent, message_bus
from backend.order_manager import order_manager

@pytest.fixture(autouse=True)
def setup_treasury():
    # Reset treasury to initial capital
    treasury_manager.reset_treasury(1000.0)
    yield

def test_treasury_initial_state():
    summary = treasury_manager.get_summary()
    assert summary["bank_balance"] == 1000.0
    assert summary["total_sales_revenue"] == 0.0
    assert summary["net_profit"] == 0.0

def test_wholesale_stock_acquisition():
    treasury_manager.reset_treasury(500000.0)
    # Find first product
    products = inventory_manager.get_all_products()
    assert len(products) > 0
    p = products[0]
    p_id = p["id"]
    base_price = float(p.get("BASE_PRICE") or p.get("PRICE"))
    initial_stock = 3
    inventory_manager.update_stock(p_id, initial_stock)
    
    initial_summary = treasury_manager.get_summary()
    initial_balance = initial_summary["bank_balance"]
    # The request fills only the space below the stock ceiling.
    res = inventory_manager.acquire_wholesale_stock(p_id, 10, actor="CEO Test")
    assert res["success"] is True
    assert res["quantity_acquired"] == 7
    assert res["base_price"] == base_price
    assert res["total_cost"] == 7 * base_price


    # Verify inventory stock incremented
    updated_p = inventory_manager.get_product_by_id(p_id)
    assert updated_p["STOCK_REMAINING"] == 10

    # Verify treasury balance deducted
    new_summary = treasury_manager.get_summary()
    assert new_summary["bank_balance"] == initial_balance - (7 * base_price)
    assert new_summary["total_wholesale_stock_spend"] == 7 * base_price

def test_sales_deposit_and_profit_realization():
    # Acquire 5 units
    products = inventory_manager.get_all_products()
    p = products[0]
    base_price = float(p.get("BASE_PRICE") or 2000.0)
    selling_price = float(p.get("PRICE") or (base_price + 500.0))

    inventory_manager.acquire_wholesale_stock(p["id"], 5, actor="CEO Test")
    
    summary_before = treasury_manager.get_summary()
    bal_before = summary_before["bank_balance"]

    # Sell 2 units at selling price
    order_total = 2 * selling_price
    treasury_manager.deposit_sales(
        amount=order_total,
        order_id="TEST-ORD-001",
        items_summary=f"2x {p['PRODUCT_NAME']}",
        customer="Test Customer"
    )

    summary_after = treasury_manager.get_summary()
    assert summary_after["bank_balance"] == bal_before + order_total
    assert summary_after["total_sales_revenue"] == order_total

@pytest.mark.asyncio
async def test_owner_sets_ceo_salary_and_accepts_only_the_current_specialist_offer(monkeypatch):
    monkeypatch.setenv("NOVA_ACCESS_MODE", "server")
    monkeypatch.setenv("NOVA_ADMIN_TOKEN", "a" * 32)
    monkeypatch.setenv("NOVA_CUSTOMER_TOKENS", '{"buyer":"' + "b" * 32 + '"}')
    client = TestClient(app)
    owner = {"Authorization": "Bearer " + "a" * 32}
    customer = {"Authorization": "Bearer " + "b" * 32}
    update = "/api/admin/salaries/update"
    negotiate = "/api/admin/salaries/negotiate"
    ceo_rate = {"agent_name": "CEO Agent", "new_salary": 625.25}
    assert client.post(update, headers=customer, json={**ceo_rate, "actor": "Store Owner"}).status_code == 401
    assert client.put("/api/admin/inventory/restock-policy", headers=customer,
                      json={"minimum": 2, "maximum": 8}).status_code == 401
    assert not (await ceo_agent._execute_ceo_tool("owner_set_ceo_salary", {"new_salary": 900})).get("success")
    assert not salary_manager.update_agent_salary("CEO", 900)["success"]
    assert client.post(update, headers=owner, json=ceo_rate).is_success
    saved = salary_manager.get_agent_salary("CEO")
    assert saved["current_salary"] == saved["salary_per_100_cycles"] == 625.25
    assert saved["negotiation_history"][0]["speaker"] == "Store Owner"
    assert client.post(negotiate, headers=owner, json={"agent_name": "CEO", "proposed_salary": 700}).status_code == 400

    assert client.post(update, headers=owner, json={"agent_name": "Price Manager", "new_salary": 100}).is_success
    request = {"agent_name": "Price Manager", "proposed_salary": 50}
    stale = client.post(negotiate, headers=owner, json=request).json()
    offer = client.post(negotiate, headers=owner, json=request).json()
    assert not offer["agreed"] and offer["final_salary"] == 90
    assert salary_manager.get_agent_salary("Price Manager")["current_salary"] == 100
    accepted = {"agent_name": "Price Manager", "new_salary": offer["final_salary"], "offer_id": offer["offer_id"]}
    assert client.post(update, headers=owner, json={**accepted, "offer_id": stale["offer_id"]}).status_code == 409
    assert client.post(update, headers=owner, json={**accepted, "new_salary": 50}).status_code == 409
    assert client.post(update, headers=owner, json=accepted).is_success
    assert salary_manager.get_agent_salary("Price Manager")["current_salary"] == 90


def test_salary_manager_and_disbursal():
    salaries_data = salary_manager.get_all_salaries()
    assert len(salaries_data["salaries"]) == 7
    assert salaries_data["total_payroll_per_cycle"] > 0

    bal_before = treasury_manager.get_summary()["bank_balance"]

    # Disburse single agent salary
    res = salary_manager.pay_salaries("Price Manager Agent", actor="CEO Test")
    assert res["success"] is True
    assert res["total_disbursed"] > 0

    bal_after = treasury_manager.get_summary()["bank_balance"]
    assert bal_after == bal_before - res["total_disbursed"]

def test_5_ai_buyers_fleet_structure():
    buyers = buyer_agents_fleet.get_all_buyers()
    assert len(buyers) == 5
    buyer_ids = [b["id"] for b in buyers]
    assert "buyer_alex" in buyer_ids
    assert "buyer_sophia" in buyer_ids
    assert "buyer_david" in buyer_ids
    assert "buyer_elena" in buyer_ids
    assert "buyer_marcus" in buyer_ids

@pytest.mark.asyncio
async def test_ai_buyer_step_execution():
    # Restock all items with some units so buyers can purchase
    for p in inventory_manager.get_all_products()[:3]:
        inventory_manager.acquire_wholesale_stock(p["id"], 10, actor="CEO Test")

    # Run buyer step for Alex
    res = await buyer_agents_fleet.execute_buyer_step("buyer_alex")
    assert res["success"] is True
    assert res["buyer_id"] == "buyer_alex"
    assert "buyer_name" in res


@pytest.mark.asyncio
async def test_ceo_discussion_meeting():
    # Conduct CEO multi-agent roundtable meeting
    topic = "Wholesale stock restock budget and Q1 margin strategy"
    res = await ceo_agent.conduct_ceo_discussion(topic, participants="ALL_AGENTS")
    assert res["success"] is True
    assert res["topic"] == topic
    assert len(res["transcript"]) >= 2
    assert "conclusion" in res
    assert "discussion_id" in res
