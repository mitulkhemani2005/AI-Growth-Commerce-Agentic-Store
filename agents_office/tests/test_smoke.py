"""Exercise the Office API actually mounted by Nova."""
import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
base = "/api/v1/office/"


@pytest.mark.parametrize("path", ["agent-registry", "conversations", "costs/summary", "costs/by-agent",
                                  "costs/by-model", "products", "agent-config", "tasks", "events"])
def test_office_api(path):
    response = client.get(base + path)
    assert response.status_code == 200
    assert response.json()["data"] is not None and not response.json().get("error")


def test_office_access_and_model(monkeypatch):
    monkeypatch.setenv("NOVA_ADMIN_TOKEN", "a" * 32)
    assert client.get(base + "models").status_code == 401
    headers = {"Authorization": "Bearer " + "a" * 32}
    models = client.get(base + "models", headers=headers).json()["data"]["models"]
    assert [m["model_name"] for m in models] == ["ollama/qwen3:0.6b"]
    for path in ["uploads", "user-tables"]:
        assert client.get(base + path, headers=headers).status_code == 404
