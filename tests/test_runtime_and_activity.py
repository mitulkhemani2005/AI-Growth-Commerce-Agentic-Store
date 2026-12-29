import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend import llm_runtime, ollama_loader
from backend.admin_agents import log_agent_action, get_agent_logs


def test_docker_uses_the_host_loopback_ollama(monkeypatch):
    monkeypatch.setenv("NOVA_USE_HOST_OLLAMA", "true")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://localhost:11434/v1/")
    assert ollama_loader.get_base_host() == "http://host.docker.internal:11434"
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://off-machine.invalid:11434")
    with pytest.raises(RuntimeError, match="Only a loopback Ollama endpoint"):
        ollama_loader.get_base_host()


def test_external_ollama_uses_the_configured_service_on_the_network(monkeypatch):
    monkeypatch.setenv("NOVA_OLLAMA_EXTERNAL", "true")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434/v1/")
    assert ollama_loader.get_base_host() == "http://ollama:11434"
    for invalid in ("http://token@ollama:11434", "http://ollama:11434/api/chat", "http://ollama:invalid"):
        monkeypatch.setenv("OLLAMA_BASE_URL", invalid)
        assert not ollama_loader.ensure_ollama_ready("test:local")


def test_unavailable_external_ollama_keeps_the_api_live(monkeypatch):
    monkeypatch.setenv("NOVA_OLLAMA_EXTERNAL", "true")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    monkeypatch.setenv("AI_RUNTIME_AVAILABLE", "true")
    monkeypatch.setattr("backend.main.AI_ENABLED", True)
    monkeypatch.setattr("backend.operations.AI_ENABLED", True)
    monkeypatch.setattr(ollama_loader, "get_running_models", lambda host=None: [])
    monkeypatch.setattr(ollama_loader, "is_ollama_running", lambda host=None: False)
    assert not ollama_loader.ensure_ollama_ready("test:local")
    with TestClient(app) as client:
        assert client.get("/api/live").status_code == 200
        assert client.get("/api/health").json()["status"] == "degraded"
        assert client.get("/api/inventory").status_code == 200
        assert client.get("/api/ready").status_code == 503


def test_docker_shutdown_keeps_host_model_loaded(monkeypatch):
    monkeypatch.setenv("NOVA_USE_HOST_OLLAMA", "true")
    monkeypatch.setenv("AI_RUNTIME_AVAILABLE", "true")
    monkeypatch.setattr("backend.main.AI_ENABLED", True)
    monkeypatch.setattr("backend.main.ensure_ollama_ready", lambda: True)
    monkeypatch.setattr("backend.main.unload_model_from_vram", lambda *_: pytest.fail("Host model must stay loaded"))
    with TestClient(app) as client:
        assert client.get("/api/live").status_code == 200


@pytest.mark.parametrize(("vram", "processor"), [(500, "100% GPU"), (250, "GPU + CPU"), (0, "100% CPU")])
def test_local_model_is_ready_on_gpu_mixed_or_cpu(monkeypatch, vram, processor):
    monkeypatch.setenv("OLLAMA_MODEL", "qwen2.5:0.5b")
    monkeypatch.setattr("backend.main.AI_ENABLED", True)
    monkeypatch.setattr("backend.operations.AI_ENABLED", True)
    monkeypatch.setattr(ollama_loader, "get_running_models", lambda host=None: [
        {"name": "qwen2.5:0.5b", "size": 500, "size_vram": vram}
    ])
    monkeypatch.setattr(ollama_loader, "preload_model", lambda *_: pytest.fail("Should reuse the loaded model"))

    assert ollama_loader.ensure_ollama_ready()
    assert ollama_loader.get_loaded_model("qwen2.5:7b") is None
    client = TestClient(app)
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["ai_ready"] and health["runtime_error"] is None
    assert health["gpu"]["processor"] == processor
    assert health["gpu"]["gpu_resident"] is (vram == 500)
    assert health["gpu"]["gpu_percent"] == vram / 5
    assert client.get("/api/ready").status_code == 200
    assert client.get("/api/system/overview").json()["processor"] == processor


def test_missing_configured_model_does_not_load_an_alternative(monkeypatch):
    monkeypatch.setattr(ollama_loader, "get_running_models", lambda host=None: [])
    monkeypatch.setattr(ollama_loader, "is_ollama_running", lambda host=None: True)
    monkeypatch.setattr(ollama_loader, "get_available_models", lambda host=None: ["qwen2.5:0.5b"])
    monkeypatch.setattr(ollama_loader, "preload_model", lambda *_: pytest.fail("Unexpected model load"))
    assert not ollama_loader.ensure_ollama_ready("qwen2.5:7b")


@pytest.mark.parametrize("loaded", [False, True])
def test_preload_uses_automatic_placement_and_checks_the_loaded_model(monkeypatch, loaded):
    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def generate(request, **kwargs):
        payload = json.loads(request.data)
        assert payload["model"] == "qwen2.5:0.5b"
        assert payload["keep_alive"] == -1
        assert "num_gpu" not in payload["options"]
        return Response()

    monkeypatch.setattr(ollama_loader._ollama_http, "open", generate)
    monkeypatch.setattr(ollama_loader, "get_running_models", lambda host=None: [
        {"name": "qwen2.5:0.5b", "size": 500, "size_vram": 0}
    ] if loaded else [])
    assert ollama_loader.preload_model("qwen2.5:0.5b") is loaded


def test_cpu_model_can_complete_inference(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "test:local")
    monkeypatch.setattr(ollama_loader, "get_running_models", lambda host=None: [
        {"name": "test:local", "size": 500, "size_vram": 0}
    ])

    def chat(request):
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["model"] == "test:local"
        assert "num_gpu" not in payload["options"]
        return httpx.Response(200, json={"model": "test:local", "message": {"role": "assistant", "content": "Ready"}})

    client = httpx.Client(transport=httpx.MockTransport(chat))
    monkeypatch.setattr(llm_runtime.httpx, "Client", lambda **kw: client)
    response = llm_runtime.complete_chat(model="test:local", messages=[{"role": "user", "content": "Hello"}])
    assert response.choices[0].message.content == "Ready"


def test_unavailable_model_prevents_an_inference_request(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "test:local")
    monkeypatch.setattr(llm_runtime, "ensure_ollama_ready", lambda model: False)
    monkeypatch.setattr(llm_runtime.httpx, "Client", lambda **kw: pytest.fail("Unavailable model must not receive inference"))
    with pytest.raises(RuntimeError, match="Configured local model 'test:local' is unavailable"):
        llm_runtime.complete_chat(model="test:local", messages=[])


def test_manual_run_is_scheduled_on_the_application_event_loop(monkeypatch):
    called = []

    async def run(key):
        called.append(key)
        log_agent_action("Dispatcher Agent", "Verification cycle completed", "Manual scheduling works.")
        return {"success": True}

    monkeypatch.setattr("backend.main.background_worker.trigger_agent", run)
    with TestClient(app) as client:
        result = client.post("/api/admin/agents/trigger", json={"agent_key": "dispatcher"})
        assert result.status_code == 200, result.text
        assert result.json()["status"] == "QUEUED"
        for _ in range(20):
            if called:
                break
            time.sleep(0.01)
        assert called == ["dispatcher"]
        logs = client.get("/api/admin/agent-logs").json()["logs"]
        assert any(item["action"] == "Verification cycle completed" for item in logs)


def test_activity_api_keeps_newest_actions_and_all_details():
    first = log_agent_action("QA Agent", "First action", "First detail")
    second = log_agent_action("QA Agent", "Second action", "Second detail")
    logs = get_agent_logs(2)
    assert [entry["id"] for entry in logs] == [second["id"], first["id"]]
    assert logs[0]["details"] == "Second detail"


@pytest.mark.asyncio
async def test_discovery_respects_category_and_budget_without_model_hallucinations():
    from backend.agent import commerce_agent
    result = await commerce_agent.run_prompt("Show me laptops under 5000 rupees.", user_id="grounded_discovery")
    assert result["response_source"] == "live_inventory"
    products = result["action_data"]["searched_products"]
    assert products
    assert all(product["PRODUCT_TYPE"] == "Laptops" and product["PRICE"] <= 5000 for product in products)
    assert "Mouse" not in result["response"]
    assert result["checkout_payload"] is None


@pytest.mark.asyncio
async def test_repeated_scarcity_cycles_do_not_compound_prices(monkeypatch):
    from backend.admin_agents import PriceManagerAgent, inventory_manager, message_bus
    product = dict(inventory_manager.get_all_products()[0])
    product.update(BASE_PRICE=100, PRICE=135, STOCK_REMAINING=2)
    inventory_manager._write_inventory([product])
    monkeypatch.setattr(message_bus, "get_inbox", lambda *_: [])
    manager = PriceManagerAgent()
    for _ in range(30):
        await manager.run_autonomous_cycle()
    assert inventory_manager.get_product_by_id(product["id"])["PRICE"] == 155.25


@pytest.mark.asyncio
async def test_scarcity_does_not_overwrite_higher_owner_price(monkeypatch):
    from backend.admin_agents import PriceManagerAgent, inventory_manager, message_bus
    product = dict(inventory_manager.get_all_products()[0])
    product.update(BASE_PRICE=100, PRICE=190, STOCK_REMAINING=2)
    inventory_manager._write_inventory([product])
    monkeypatch.setattr(message_bus, "get_inbox", lambda *_: [])
    await PriceManagerAgent().run_autonomous_cycle()
    assert inventory_manager.get_product_by_id(product["id"])["PRICE"] == 190
