import asyncio
import pytest
from backend.admin_agents import (
    price_manager_agent,
    inventory_manager_agent,
    order_management_agent,
    finance_manager_agent,
    dispatcher_agent,
    review_feedback_agent,
    ceo_agent,
    message_bus
)
from backend.treasury_manager import treasury_manager
from backend.inventory_manager import inventory_manager
from backend.order_manager import order_manager
from backend.policy_engine import MIN_TREASURY_RESERVE
from fastapi.testclient import TestClient
from backend.main import app


@pytest.mark.asyncio
async def test_restock_limits_apply_to_all_skus_and_retry_when_funded():
    client = TestClient(app)
    policy = "/api/admin/inventory/restock-policy"
    assert client.get(policy).json() == {"minimum": 2, "maximum": 10}
    assert client.put(policy, json={"minimum": 6, "maximum": 5}).status_code == 400
    assert client.put(policy, json={"minimum": 3, "maximum": 5}).is_success
    products = inventory_manager.get_all_products()[:2]
    for product in products:
        product.update(STOCK_REMAINING=0, BASE_PRICE=10.0)
    inventory_manager._write_inventory(products)
    treasury_manager.reset_treasury(MIN_TREASURY_RESERVE + 10)
    short = await inventory_manager_agent.run_autonomous_cycle()
    assert len(short["below_minimum"]) == 2
    assert sum(p["STOCK_REMAINING"] for p in inventory_manager.get_all_products()) == 1

    treasury_manager.deposit_sales(100, "restock-budget-test", "Funding replenished", "Test")
    assert not (await inventory_manager_agent.run_autonomous_cycle())["below_minimum"]
    assert [p["STOCK_REMAINING"] for p in inventory_manager.get_all_products()] == [3, 3]
    acquired = inventory_manager.acquire_wholesale_stock(products[0]["id"], 30, actor="CEO")
    assert acquired["quantity_acquired"] == 2
    assert acquired["product"]["STOCK_REMAINING"] == 5
    assert not inventory_manager.acquire_wholesale_stock(products[0]["id"], 1)["success"]


@pytest.mark.asyncio
async def test_admin_fleet_inter_agent_collaboration():
    # 1. Reset Treasury and Setup Clean State
    treasury_manager.reset_treasury(10000.0)
    message_bus.clear_history()
    
    # 2. Test Inventory Manager Low Stock -> Restock Request to CEO
    products = inventory_manager.get_all_products()
    assert len(products) > 0
    p = products[0]
    p_id = p["id"]
    # Temporarily set stock to 2
    inventory_manager.update_stock(p_id, 2)
    
    # Run Inventory Manager cycle
    inv_res = await inventory_manager_agent.run_autonomous_cycle()
    assert inv_res["success"] is True
    
    # Check Message Bus has RESTOCK_REQUEST sent to CEO Agent
    msgs = message_bus.get_all_messages(limit=100)
    restock_req_msgs = [m for m in msgs if m.get("subject") == "RESTOCK_REQUEST"]
    assert len(restock_req_msgs) > 0
    assert restock_req_msgs[0]["to"] == "CEO"
    
    # 3. Test CEO Agent cycle -> Approves Restock Request
    ceo_res = await ceo_agent.run_autonomous_cycle()
    assert ceo_res["success"] is True
    
    # Check Message Bus has RESTOCK_APPROVED sent to Inventory Manager Agent
    msgs = message_bus.get_all_messages(limit=100)
    restock_app_msgs = [m for m in msgs if m.get("subject") == "RESTOCK_APPROVED"]
    assert len(restock_app_msgs) > 0
    assert restock_app_msgs[0]["to"] == "Inventory Manager"
    
    # 4. Run Inventory Manager cycle again -> Executes Approved Restock
    inv_res2 = await inventory_manager_agent.run_autonomous_cycle()
    assert inv_res2["success"] is True
    assert len(inv_res2["restocked"]) > 0
    
    # Check stock incremented
    updated_p = inventory_manager.get_product_by_id(p_id)
    assert int(updated_p["STOCK_REMAINING"]) > 2
    
    # 5. Create a new Confirmed order and test Dispatcher Agent
    order_res = order_manager.create_order(
        user_id="user_alex",
        items=[{"id": p_id, "quantity": 1}],
        customer_name="Alex Rivera",
        initial_status="Confirmed"
    )
    assert order_res["success"] is True
    new_oid = order_res["order"]["order_id"]
    
    # Run Dispatcher cycle -> Should dispatch order
    disp_res = await dispatcher_agent.run_autonomous_cycle()
    assert disp_res["success"] is True
    assert disp_res["dispatched_count"] > 0
    
    # Verify order is now Dispatched with tracking number
    dispatched_order = order_manager.get_order_by_id(new_oid)
    assert dispatched_order["status"] == "Dispatched"
    assert dispatched_order["tracking_number"] is not None
    assert dispatched_order["tracking_number"].startswith("TRK-")
    
    # Check Message Bus has DISPATCH_COMPLETED
    msgs = message_bus.get_all_messages(limit=100)
    disp_msgs = [m for m in msgs if m.get("subject") == "DISPATCH_COMPLETED"]
    assert len(disp_msgs) > 0
    
    # 6. Test CEO Owner Report
    report_res = await ceo_agent.generate_owner_report()
    assert report_res["success"] is True
    assert "report_markdown" in report_res
    assert "kpis" in report_res
    assert report_res["kpis"]["bank_balance"] > 0


def test_recent_sales_and_agent_aliases():
    from datetime import datetime, timedelta, timezone

    from backend.admin_agents import price_manager_agent, recent_unit_demand
    from backend.agent_directory import AGENTS, agent_name, normalize_records
    from backend.background_workers import background_worker
    from backend.inventory_manager import inventory_manager

    assert agent_name("Order Management Agent") == "Order Manager"
    assert normalize_records("agent_messages", [{"from": "CEO Agent", "to": "Review Manager"}]) == [
        {"from": "CEO", "to": "Review and Feedback"}
    ]
    states = background_worker.get_status()["agents"]
    assert {key: states[key]["name"] for key in AGENTS} == {key: value[0] for key, value in AGENTS.items()}

    now = datetime.now(timezone.utc)
    sku = inventory_manager.get_all_products()[0]["id"]
    recent = {"created_at": now.isoformat(), "items": [{"id": sku, "quantity": 8}], "status": "Confirmed"}
    demand = recent_unit_demand([
        recent, {**recent, "status": "Refunded"}, {**recent, "status": "Pending"},
        {**recent, "created_at": (now - timedelta(days=8)).isoformat()}
    ])
    assert demand[sku] == 8
    assert price_manager_agent.estimate_optimal_price(sku, 8)["recommended_price"] > (
        price_manager_agent.estimate_optimal_price(sku, 0)["recommended_price"]
    )
