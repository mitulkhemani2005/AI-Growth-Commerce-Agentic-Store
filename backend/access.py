"""HTTP access boundary shared by the store and Office."""
from collections import deque
import hmac
import json
import os
import threading
import time
import uuid
from urllib.parse import urlparse

from fastapi.responses import JSONResponse
from backend.config import PAYMENT_MODE, RAZORPAY_TEST

_limits = {}
_lock = threading.Lock()
LOCAL = {"localhost", "127.0.0.1", "::1", "testclient"}
CUSTOMER = ("/api/cart", "/api/orders", "/api/checkout", "/api/chat", "/api/user",
            "/api/customer", "/api/payment/")
BLOCK = {"/api/payment/card-checkout", "/api/payment/credentials", "/api/customer/payment-details"}
OWNER = {"/api/settings", "/api/simulation/failure-test", "/api/payment/dashboard-info"}
SIMULATED_CHECKOUT = {
    "/api/checkout", "/api/payment/ap2/quote", "/api/payment/create-order",
    "/api/payment/verify",
}
INFERENCE_ACTIONS = (
    "/agents/trigger", "/buyers/trigger", "/runtime/retry", "/reviews/generate-summary",
    "/ceo/discussion", "/salaries/negotiate", "/skills/start",
    "/skills/sessions/", "/refine-prompt", "/api/simulation/failure-test",
)
STANDARD_RATES = {"inference": 30, "write": 900, "read": 900}
DEMO_RATES = {"inference": 12, "write": 90, "read": 900}
DEMO_GLOBAL_RATES = {"inference": 24, "write": 180}


def access_mode():
    mode = os.getenv("NOVA_ACCESS_MODE", "local")
    if mode == "public_demo" and PAYMENT_MODE == "demo":
        return mode
    if mode == "local" and (PAYMENT_MODE == "demo" or RAZORPAY_TEST):
        return mode
    return "server"


def secured():
    return access_mode() == "server"


def cors_origins():
    defaults = os.getenv("FRONTEND_URL") or "http://localhost:5173,http://127.0.0.1:5173"
    return [origin.strip() for origin in (os.getenv("CORS_ORIGINS") or defaults).split(",") if origin.strip()]


def customers():
    try:
        data = json.loads(os.getenv("NOVA_CUSTOMER_TOKENS") or "{}")
    except json.JSONDecodeError:
        raise RuntimeError("NOVA_CUSTOMER_TOKENS must be a JSON object mapping customer IDs to tokens.") from None
    if not isinstance(data, dict) or any(not isinstance(t, str) or len(t) < 32 or not uid or uid.upper() == "ALL"
                                        for uid, t in data.items()) or len(set(data.values())) != len(data):
        raise RuntimeError("Each customer must have a distinct token of at least 32 characters.")
    return data


def demo_features():
    return PAYMENT_MODE == "demo" and not secured()


def buyer_mode():
    if demo_features():
        return "demo"
    if RAZORPAY_TEST and not secured():
        return "razorpay_test"
    return "unavailable"


def store_reset_available():
    return buyer_mode() in {"demo", "razorpay_test"} and os.getenv("NOVA_WORKER_MODE", "embedded") == "embedded"


def check_config():
    mode = os.getenv("NOVA_ACCESS_MODE", "local")
    if mode not in {"local", "public_demo", "server"}:
        raise RuntimeError("NOVA_ACCESS_MODE must be local, public_demo or server.")
    if mode == "public_demo":
        if PAYMENT_MODE != "demo":
            raise RuntimeError("Public demo requires PAYMENT_MODE=demo.")
        if os.getenv("NOVA_STORAGE", "sql") != "sql" or os.getenv("NOVA_DATABASE_URL", "").strip():
            raise RuntimeError("Public demo requires a dedicated SQLite store.")
        if any(os.getenv(name) for name in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET")):
            raise RuntimeError("Remove Razorpay credentials from the public demo environment.")
        for origin in cors_origins():
            url = urlparse(origin)
            if url.scheme not in {"http", "https"} or not url.hostname or origin != f"{url.scheme}://{url.netloc}" or url.username is not None:
                raise RuntimeError("Public demo CORS_ORIGINS must contain exact HTTP(S) origins.")
    if RAZORPAY_TEST and (not os.getenv("RAZORPAY_KEY_ID", "").startswith("rzp_test_") or not os.getenv("RAZORPAY_KEY_SECRET")):
        raise RuntimeError("Local Razorpay testing requires an rzp_test_ key and a test secret.")
    if os.getenv("NOVA_STORAGE", "sql") not in {"sql", "json"} or os.getenv("NOVA_WORKER_MODE", "embedded") not in {"embedded", "external"}:
        raise RuntimeError("Invalid storage or worker mode.")
    if os.getenv("NOVA_STORAGE") == "json" and (not demo_features() or os.getenv("NOVA_WORKER_MODE") == "external"):
        raise RuntimeError("SQL storage is required for protected access or external workers.")
    if secured():
        owner = os.getenv("NOVA_ADMIN_TOKEN", "")
        tokens = customers()
        if len(owner) < 32 or not tokens or owner in tokens.values():
            raise RuntimeError("Server mode requires distinct owner and customer tokens of at least 32 characters.")
        if PAYMENT_MODE == "demo":
            raise RuntimeError("Protected server mode requires PAYMENT_MODE=razorpay.")
        if PAYMENT_MODE == "razorpay":
            values = [os.getenv(name, "") for name in ("RAZORPAY_WEBHOOK_SECRET", "RAZORPAY_KEY_SECRET", "RAZORPAY_KEY_ID")]
            if any(not value or "your_key" in value or "your_razorpay" in value for value in values):
                raise RuntimeError("Configure Razorpay credentials and a webhook secret before enabling the gateway.")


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
    mode = access_mode()
    demo = mode == "public_demo"
    strict = mode == "server"
    origin = request.headers.get("origin")
    if mode == "local":
        if ip not in LOCAL or (request.url.hostname not in LOCAL and not (ip == "testclient" and request.url.hostname == "testserver")):
            return denied(403, "Local demo accepts loopback connections only.")
        if origin and urlparse(origin).hostname not in LOCAL:
            return denied(403, "Untrusted origin.")
    if demo and origin and origin not in cors_origins():
        return denied(403, "Untrusted origin.")
    if path in BLOCK or path.startswith(("/api/v1/office/upload", "/api/v1/office/user-tables")):
        return denied(404, "This capability is disabled.")
    if buyer_mode() == "unavailable" and (path.startswith("/api/admin/buyers/") or "/api/admin/agents/buyer_agents" in path):
        return denied(403, "Buyer simulation disabled.")
    if path == "/api/admin/reset-store" and not store_reset_available():
        return denied(403, "Store reset requires a demo or local Razorpay test profile with the embedded worker.")
    if PAYMENT_MODE == "demo" and strict and (path in SIMULATED_CHECKOUT or path.startswith("/api/payment/release/")):
        return denied(403, "Simulated checkout requires demo access.")
    if not demo_features() and path in {"/api/admin/treasury/reset", "/api/simulation/failure-test",
                           "/api/settings", "/api/payment/ap2-save-token", "/api/payment/agent-autopay",
                           "/api/chat/conversational-checkout"}:
        return denied(403, "Demo feature disabled.")
    owner = path.startswith(("/api/admin", "/api/v1/office")) or path in OWNER
    supplied = request.headers.get("Authorization", "").encode()
    secret = os.getenv("NOVA_ADMIN_TOKEN", "")
    if owner and not demo and (strict or secret) and (not secret or not hmac.compare_digest(supplied, ("Bearer " + secret).encode())):
        return denied(401, "Owner access required.")
    request.state.owner = owner
    request.state.user_id = None
    if strict and not owner and path.startswith(CUSTOMER) and path not in {"/api/payment/config", "/api/payment/webhook"}:
        user = next((u for u, t in customers().items() if hmac.compare_digest(supplied, ("Bearer " + t).encode())), None)
        if user is None:
            return denied(401, "Customer access required.")
        request.state.user_id = user
        if any(x != user for x in request.query_params.getlist("user_id")):
            return denied(403, "Customer mismatch.")
        if path in {"/api/cart", "/api/cart/clear", "/api/cart/cross-sells", "/api/payment/ap2-status"} and "user_id" not in request.query_params:
            return denied(400, "Supply the signed-in customer ID.")
    if request.method not in {"GET", "HEAD"}:
        cap = 1048576 if path == "/api/payment/webhook" else 131072
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > cap or request.headers.get("transfer-encoding"):
            return denied(413, "Body exceeds the request limit.")
        raw = await request.body()
        if len(raw) > cap:
            return denied(413, "Body exceeds the request limit.")
        if request.state.user_id and path in {"/api/cart/add", "/api/cart/remove", "/api/checkout", "/api/chat",
                                               "/api/payment/create-order", "/api/payment/ap2/quote", "/api/payment/verify"}:
            try:
                obj = json.loads(raw)
            except (ValueError, UnicodeError):
                return denied(400, "Invalid JSON.")
            if not isinstance(obj, dict) or obj.get("user_id") != request.state.user_id:
                return denied(403, "Customer mismatch.")
    if path != "/api/payment/webhook":
        write = request.method not in {"GET", "HEAD"}
        expensive = write and ("chat" in path or any(action in path for action in INFERENCE_ACTIONS)
                               or path.startswith("/api/admin/jobs/"))
        bucket = "inference" if expensive else "write" if write else "read"
        per_peer = DEMO_RATES if demo else STANDARD_RATES
        if limited((ip, request.state.user_id, bucket), per_peer[bucket]) or (
            demo and bucket in DEMO_GLOBAL_RATES and limited(("public_demo", bucket), DEMO_GLOBAL_RATES[bucket])
        ):
            response = denied(429, "Request limit reached. Retry shortly.")
            response.headers["Retry-After"] = "60"
            return response
    response = await call_next(request)
    response.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
                             "Cache-Control": "no-store", "X-Request-ID": uuid.uuid4().hex})
    return response
