import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import access
from backend.main import app


def test_open_mode_allows_store_and_admin_without_tokens(monkeypatch):
    monkeypatch.setenv("NOVA_ACCESS_MODE", "open")
    monkeypatch.setenv("NOVA_ADMIN_TOKEN", "old-owner-token")
    monkeypatch.setenv("NOVA_CUSTOMER_TOKENS", "{}")
    client = TestClient(app, client=("203.0.113.10", 4000), base_url="https://api.example.com")
    headers = {"Origin": "https://ai-growth-commerce-agentic-store.vercel.app"}
    assert client.get("/api/health", headers=headers).json()["access_mode"] == "open"
    assert client.get("/api/inventory", headers=headers).status_code == 200
    assert client.get("/api/user?user_id=user_sarah", headers=headers).status_code == 200
    assert client.get("/api/admin/overview", headers=headers).status_code == 200
    assert client.get("/api/v1/office/models", headers=headers).status_code == 200
    product = client.get("/api/inventory").json()["products"][0]
    response = client.post("/api/admin/inventory/update", json={"product_id": product["id"], "stock": 17}, headers=headers)
    assert response.status_code == 200
    assert client.post("/api/payment/card-checkout", headers=headers).status_code == 404


def test_open_gateway_config_can_start_without_keys(monkeypatch):
    monkeypatch.setenv("NOVA_ACCESS_MODE", "open")
    monkeypatch.setenv("NOVA_STORAGE", "sql")
    monkeypatch.setattr(access, "PAYMENT_MODE", "razorpay")
    for name in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"):
        monkeypatch.delenv(name, raising=False)
    access.check_config()
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_example")
    with pytest.raises(RuntimeError, match="Configure all Razorpay credentials"):
        access.check_config()


def test_open_gateway_startup_and_persistence(tmp_path):
    root = Path(__file__).resolve().parents[1]
    shutil.copy(root / "data" / "inventory.json", tmp_path / "inventory.json")
    env = os.environ.copy()
    env.update(NOVA_DATA_DIR=str(tmp_path), NOVA_STORAGE="sql", NOVA_DATABASE_URL="",
               NOVA_ACCESS_MODE="open", NOVA_ADMIN_TOKEN="", NOVA_CUSTOMER_TOKENS="{}",
               PAYMENT_MODE="razorpay", RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="",
               RAZORPAY_WEBHOOK_SECRET="", AI_ENABLED="false", BACKGROUND_AGENTS_ENABLED="false")
    script = '''
from fastapi.testclient import TestClient
from backend.main import app
import sys
with TestClient(app, client=("203.0.113.10", 4000), base_url="https://api.example.com") as client:
    health = client.get("/api/health").json()
    assert health["access_mode"] == "open" and not health["payment_configured"]
    assert not client.get("/api/payment/config").json()["configured"]
    assert client.get("/api/admin/overview").status_code == 200
    products = client.get("/api/inventory").json()["products"]
    if sys.argv[1] == "write":
        assert client.post("/api/admin/inventory/update", json={"product_id": products[0]["id"], "stock": 17}).status_code == 200
    else:
        assert products[0]["STOCK_REMAINING"] == 17
'''
    for phase in ("write", "read"):
        subprocess.run([sys.executable, "-c", script, phase], cwd=root, env=env, check=True, timeout=60)
