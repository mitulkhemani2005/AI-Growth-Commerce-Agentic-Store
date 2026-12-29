"""Safe aggregate telemetry, worker controls, and durable delivery."""
import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone
from backend.access import buyer_mode
import logging
import os
import time
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StrictBool

from backend import database
from backend.async_store import AsyncJSONStore
from backend.background_workers import background_worker
from backend.config import data_file, PAYMENT_MODE, RAZORPAY_TEST, AI_ENABLED
from backend.guardrails import totals
from backend.llm_runtime import configured_model, model_status
from backend.order_manager import order_manager
from backend.inventory_manager import inventory_manager
from backend.reservations import active

router = APIRouter()
state = AsyncJSONStore(data_file("worker_state.json"), dict)
controls = AsyncJSONStore(data_file("worker_commands.json"), dict)
log = logging.getLogger(__name__)
delivery_lock = asyncio.Lock()


def external():
    return os.getenv("NOVA_WORKER_MODE", "embedded") == "external"


def fleet_status():
    if external():
        current = state.get()
        if time.time() - current.get("heartbeat", 0) < 20:
            return current["fleet"]
    return background_worker.get_status()


@router.get("/api/live")
def live():
    return {"alive": True, "razorpay_test": RAZORPAY_TEST}


@router.get("/api/ready")
def ready():
    if database.ENABLED:
        with database.transaction(False):
            database.execute("SELECT 1")
    if external() and time.time() - state.get().get("heartbeat", 0) > 20:
        raise HTTPException(503, "Worker heartbeat is stale.")
    if AI_ENABLED and not model_status()["ready"]:
        raise HTTPException(503, "Local model unavailable.")
    return {"ready": True, "storage": database.engine()}


@router.get("/api/system/overview")
def system_overview(days: int = 7):
    span = 30 if days == 30 else 7
    now = datetime.now(timezone.utc)
    days_list = [(now.date() - timedelta(days=i)).isoformat() for i in reversed(range(span))]
    orders = order_manager.get_all_orders()
    products = inventory_manager.get_all_products()
    counts = Counter()
    status = Counter()
    for order in orders:
        if PAYMENT_MODE != "demo" and (order.get("is_demo") or order.get("user_id", "").startswith("buyer_")):
            continue
        counts[order["created_at"][:10]] += 1
        status[order.get("status", "Unknown")] += 1
    stock = Counter()
    for p in products:
        stock[p.get("PRODUCT_TYPE", "Other")] += int(p["STOCK_REMAINING"])
    fleet = fleet_status()
    gpu = model_status() if AI_ENABLED else {}
    inference = gpu.get("inference", {})
    return {"timestamp": now.isoformat(), "model": configured_model(), "payment_mode": PAYMENT_MODE,
            "engine": database.engine(), "worker": "external" if external() else "embedded",
            "running": fleet["is_running_24_7"], "gpu": bool(gpu.get("gpu_resident")), "ai_enabled": AI_ENABLED,
            "ai_ready": bool(gpu.get("ready")), "processor": gpu.get("processor"),
            "gpu_percent": gpu.get("gpu_percent", 0), "guardrails": totals(),
            "inference": {k: inference.get(k, 0) for k in ("completed", "failed", "waiting", "last_queue_ms", "rejected")},
            "orders": [{"date": day, "count": counts[day]} for day in days_list],
            "statuses": dict(status), "holds": len(active()), "products": len(products), "stock": dict(stock),
            "agents": [{"id": key, "name": s.get("name", key), "cycles": s.get("actions_count", 0),
                        "interval": s.get("interval_seconds"), "status": s["status"], "enabled": s.get("enabled", True)}
                       for key, s in fleet["agents"].items() if key != "buyer_agents"]}


class AgentSwitch(BaseModel):
    enabled: StrictBool


@router.put("/api/admin/agents/{key}/enabled")
def set_enabled(key: str, request: AgentSwitch):
    if key not in background_worker.agent_states:
        raise HTTPException(404, "Unknown agent.")
    controls.mutate(lambda rows: {**rows, key: request.enabled})
    background_worker.agent_states[key]["enabled"] = request.enabled
    return {"enabled": request.enabled}


@router.get("/api/admin/jobs")
def jobs():
    if not database.ENABLED:
        return {"jobs": []}
    with database.transaction(False):
        rows = database.execute("SELECT id,kind,state,attempts FROM nova_outbox WHERE state<>'done' ORDER BY due LIMIT 100").fetchall()
        return {"jobs": [dict(zip(("id", "kind", "state", "attempts"), row)) for row in rows]}


@router.post("/api/admin/jobs/{identity}/retry")
def retry(identity: str):
    if not database.ENABLED:
        raise HTTPException(409, "The durable queue is disabled.")
    with database.transaction():
        updated = database.execute("UPDATE nova_outbox SET state='queued',attempts=0,due=? WHERE id=? AND state='dead'",
                                   (time.time(), identity))
        if not updated.rowcount:
            raise HTTPException(409, "Only failed jobs can be retried.")
        return {"status": "queued"}


def sync_controls():
    for key, value in controls.get().items():
        if key.startswith("interval:"):
            background_worker.update_agent_interval(key.split(":", 1)[1], value)
        elif key == "gateway_buyer_schedule" and buyer_mode() == "razorpay_test":
            background_worker.agent_states["buyer_agents"]["enabled"] = value
        elif key == "buyer_agents" and buyer_mode() == "demo":
            background_worker.agent_states[key]["enabled"] = value
        elif key != "buyer_agents" and key in background_worker.agent_states:
            background_worker.agent_states[key]["enabled"] = value


async def heartbeat():
    while True:
        try:
            await asyncio.to_thread(sync_controls)
            if external():
                await asyncio.to_thread(state.set, {"heartbeat": time.time(), "fleet": background_worker.get_status()})
        except Exception:
            log.exception("Unable to sync worker controls")
        await asyncio.sleep(3)


async def consume():
    task = asyncio.create_task(heartbeat())
    try:
        await _deliver()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _deliver():
    from backend.events import Event, dispatch_agent_event_message, event_router
    while True:
        if background_worker.resetting:
            await asyncio.sleep(0.2)
            continue
        async with delivery_lock:
            if not background_worker.resetting and await _deliver_one(Event, dispatch_agent_event_message, event_router):
                continue
        await asyncio.sleep(1)


async def _deliver_one(Event, dispatch_agent_event_message, event_router):
    job = None
    try:
        job = await asyncio.to_thread(database.claim)
        if not job:
            return False
        _, kind, payload, _, _ = job
        if kind == "event":
            event = Event.from_dict(payload)
            await asyncio.to_thread(dispatch_agent_event_message, event)
            result = await event_router.emit_event(event)
            if result["status"] == "FAILED":
                raise RuntimeError("Event delivery failed")
        elif kind == "cycle":
            agent = payload["agent"]
            if agent == "buyer_agents":
                # Each shopper reports its outcome independently. Replaying an entire
                # fleet after one shopper fails would repeat the successful cycles.
                await background_worker.trigger_buyers(payload.get("buyer_id", "all"), run_id=job[0])
            else:
                if not background_worker.agent_states[agent].get("enabled", True):
                    raise RuntimeError("Agent paused")
                result = await background_worker.trigger_agent(agent)
                if result and result.get("success") is False:
                    raise RuntimeError(result.get("error") or "Agent failed")
        elif kind == "provider":
            from backend.settlement import process_event
            await asyncio.to_thread(process_event, payload)
        else:
            raise ValueError("Unknown queue job")
        await asyncio.to_thread(database.finish, job, True)
        return True
    except Exception:
        log.exception("Delivery failed for job %s", job[0] if job else "poll")
        if job:
            try:
                await asyncio.to_thread(database.finish, job, False)
            except Exception:
                log.exception("Will retry after lease expiry")
        return False
