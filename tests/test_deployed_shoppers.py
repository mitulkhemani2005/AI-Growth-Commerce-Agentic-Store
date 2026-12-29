import os
import shutil
import subprocess
import sys
from pathlib import Path


def test_deployed_shoppers_work_without_gateway_transactions(tmp_path):
    root = Path(__file__).resolve().parents[1]
    shutil.copy(root / "data" / "inventory.json", tmp_path / "inventory.json")
    env = os.environ.copy()
    env.update(NOVA_DATA_DIR=str(tmp_path), NOVA_STORAGE="sql", NOVA_DATABASE_URL="",
               NOVA_ACCESS_MODE="open", NOVA_ADMIN_TOKEN="", NOVA_CUSTOMER_TOKENS="{}",
               PAYMENT_MODE="razorpay", RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="",
               RAZORPAY_WEBHOOK_SECRET="", BUYER_SIMULATION_ENABLED="true",
               AI_ENABLED="false", BACKGROUND_AGENTS_ENABLED="false")
    script = '''
import asyncio, json
from pathlib import Path
import os
path = Path(os.environ["NOVA_DATA_DIR"]) / "inventory.json"
rows = json.loads(path.read_text(encoding="utf-8"))
for row in rows:
    row.update(STOCK_REMAINING=30, PRICE=2000, BASE_PRICE=1200)
path.write_text(json.dumps(rows), encoding="utf-8")
from fastapi.testclient import TestClient
from backend.main import app
from backend.buyer_agents import buyer_agents_fleet
from backend.payment_manager import payment_manager
from backend.order_manager import order_manager
from backend.treasury_manager import treasury_manager
class NoGateway:
    def __getattr__(self, name):
        raise AssertionError("Synthetic shoppers must never call a real gateway")
async def review(*args):
    return "A useful product for my workspace.", 5
buyer_agents_fleet._generate_persona_review = review
with TestClient(app) as client:
    fleet = client.get("/api/admin/buyers").json()
    assert fleet["mode"] == "simulation" and fleet["count"] == 5
    payment_manager.client = NoGateway()
    before = treasury_manager.get_summary()
    revenue = client.get("/api/admin/overview").json()["kpis"]["total_revenue"]
    result = asyncio.run(buyer_agents_fleet.execute_buyer_step("buyer_alex"))
    assert result["success"], result
    order = order_manager.get_order_by_id(result["order_id"])
    assert order["is_demo"] and order["payment_details"]["is_synthetic"]
    assert client.get("/api/admin/overview").json()["kpis"]["total_revenue"] == revenue
    assert treasury_manager.get_summary()["bank_balance"] == before["bank_balance"]
    refund = payment_manager.process_refund(result["order_id"])
    assert refund["success"], refund
    assert treasury_manager.get_summary()["bank_balance"] == before["bank_balance"]
'''
    subprocess.run([sys.executable, "-c", script], cwd=root, env=env, check=True, timeout=90)
