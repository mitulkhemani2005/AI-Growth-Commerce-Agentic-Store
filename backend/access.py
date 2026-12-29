"""HTTP access boundary shared by the store and Office."""
from collections import deque
import os
import threading
import time
import uuid

from fastapi.responses import JSONResponse
from backend.config import PAYMENT_MODE, RAZORPAY_TEST

_limits = {}
_lock = threading.Lock()
BLOCK = {"/api/payment/card-checkout", "/api/payment/credentials", "/api/customer/payment-details"}


def demo_features():
    return PAYMENT_MODE == "demo"


def buyer_mode():
    if demo_features():
        return "demo"
    if RAZORPAY_TEST:
        return "razorpay_test"
    if PAYMENT_MODE == "razorpay" and not RAZORPAY_TEST and os.getenv("BUYER_SIMULATION_ENABLED", "false").lower() in {"true", "1", "yes", "on"}:
        return "simulation"
    return "unavailable"


def store_reset_available():
    return buyer_mode() in {"demo", "razorpay_test"} and os.getenv("NOVA_WORKER_MODE", "embedded") == "embedded"


def check_config():
    if RAZORPAY_TEST and (not os.getenv("RAZORPAY_KEY_ID", "").startswith("rzp_test_") or not os.getenv("RAZORPAY_KEY_SECRET")):
        raise RuntimeError("Razorpay Test Mode requires RAZORPAY_KEY_ID (rzp_test_...) and RAZORPAY_KEY_SECRET.")
    if os.getenv("NOVA_STORAGE", "sql") not in {"sql", "json"} or os.getenv("NOVA_WORKER_MODE", "embedded") not in {"embedded", "external"}:
        raise RuntimeError("Invalid storage or worker mode.")
    if os.getenv("NOVA_STORAGE") == "json" and (not demo_features() or os.getenv("NOVA_WORKER_MODE") == "external"):
        raise RuntimeError("SQL storage is required for gateway payments or external workers.")
    if PAYMENT_MODE == "razorpay" and not RAZORPAY_TEST:
        values = [os.getenv(name, "") for name in ("RAZORPAY_WEBHOOK_SECRET", "RAZORPAY_KEY_SECRET", "RAZORPAY_KEY_ID")]
        if any(values) and any(not value or "your_key" in value or "your_razorpay" in value for value in values):
            raise RuntimeError("Configure all Razorpay credentials and the webhook secret before enabling the gateway.")


def limited(key, limit):
    now = time.monotonic()
    with _lock:
        if len(_limits) > 4096:
            for k in list(_limits):
                if not _limits[k] or _limits[k][-1] <= now - 60:
                    del _limits[k]
            if len(_limits) > 4096 and key not in _limits:
                return True
        stamps = _limits.setdefault(key, deque())
        while stamps and stamps[0] <= now - 60:
            stamps.popleft()
        if len(stamps) >= limit:
            return True
        stamps.append(now)
        return False


def denied(status, detail):
    return JSONResponse({"detail": detail}, status_code=status)


async def protect(request, call_next):
    path = request.url.path.rstrip("/")
    if request.method == "OPTIONS" or not path.startswith("/api/"):
        return await call_next(request)
    ip = request.client.host if request.client else ""
    if path in BLOCK or path.startswith(("/api/v1/office/upload", "/api/v1/office/user-tables")):
        return denied(404, "This capability is disabled.")
    if buyer_mode() == "unavailable" and (path.startswith("/api/admin/buyers/") or "/api/admin/agents/buyer_agents" in path):
        return denied(403, "Buyer simulation disabled.")
    if path == "/api/admin/reset-store" and not store_reset_available():
        return denied(403, "Store reset requires demo or Razorpay Test Mode with the embedded worker.")
    if not demo_features() and path in {"/api/admin/treasury/reset", "/api/simulation/failure-test",
                           "/api/payment/ap2-save-token", "/api/payment/agent-autopay",
                           "/api/chat/conversational-checkout"}:
        return denied(403, "Demo feature disabled.")
    if request.method not in {"GET", "HEAD"}:
        cap = 1048576 if path == "/api/payment/webhook" else 131072
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > cap or request.headers.get("transfer-encoding"):
            return denied(413, "Body exceeds the request limit.")
        raw = await request.body()
        if len(raw) > cap:
            return denied(413, "Body exceeds the request limit.")
    if path != "/api/payment/webhook":
        expensive = (request.method == "POST" and "chat" in path) or "/agents/trigger" in path or "/runtime/retry" in path
        if limited((ip, expensive), 30 if expensive else 900):
            return denied(429, "Request limit reached. Retry shortly.")
    response = await call_next(request)
    response.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
                             "Cache-Control": "no-store", "X-Request-ID": uuid.uuid4().hex})
    return response
