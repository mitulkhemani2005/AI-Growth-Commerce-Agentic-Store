"""HTTP access boundary shared by the store and Office. Local demos are loopback-only."""
from collections import deque
from functools import lru_cache
import hmac
import json
import os
from pathlib import Path
import socket
import struct
import threading
import time
import uuid
from urllib.parse import urlparse

from fastapi.responses import JSONResponse
from backend.config import PAYMENT_MODE, RAZORPAY_TEST
from backend import public_demo

_limits = {}
_lock = threading.Lock()
LOCAL = {"localhost", "127.0.0.1", "::1", "testclient"}
CUSTOMER = ("/api/cart", "/api/orders", "/api/checkout", "/api/chat", "/api/user",
            "/api/customer", "/api/payment/")
BLOCK = {"/api/payment/card-checkout", "/api/payment/credentials", "/api/customer/payment-details"}
OWNER = {"/api/settings", "/api/simulation/failure-test", "/api/payment/dashboard-info"}


def public_mode():
    return os.getenv("NOVA_ACCESS_MODE", "local") == "public-demo"


def secured():
    return not public_mode() and (os.getenv("NOVA_ACCESS_MODE", "local") != "local" or (PAYMENT_MODE != "demo" and not RAZORPAY_TEST))


def customers():
    data = json.loads(os.getenv("NOVA_CUSTOMER_TOKENS") or "{}")
    if not isinstance(data, dict) or any(not isinstance(t, str) or len(t) < 32 or not uid or uid.upper() == "ALL"
                                        for uid, t in data.items()) or len(set(data.values())) != len(data):
        raise RuntimeError("Each customer must have a distinct token of at least 32 characters.")
    return data


def demo_features():
    return PAYMENT_MODE == "demo" and not secured() and not public_mode()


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
    if mode not in {"local", "public-demo", "server"}:
        raise RuntimeError("NOVA_ACCESS_MODE must be local, public-demo, or server.")
    if public_mode() and (PAYMENT_MODE != "demo" or os.getenv("NOVA_DATABASE_URL", "").strip()
                          or os.getenv("NOVA_STORAGE", "sql") != "sql"):
        raise RuntimeError("Public demo requires simulated payments and isolated SQLite storage.")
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


@lru_cache(maxsize=1)
def docker_gateway():
    """Find the peer used by Docker's loopback-published port on Linux containers."""
    try:
        routes = Path("/proc/net/route").read_text(encoding="ascii").splitlines()[1:]
        for route in routes:
            interface, destination, gateway, flags, *_ = route.split()
            if interface != "lo" and destination == "00000000" and int(flags, 16) & 0x2:
                return socket.inet_ntoa(struct.pack("=I", int(gateway, 16)))
    except (OSError, ValueError, struct.error):
        return None
    return None


async def protect(request, call_next):
    path = request.url.path.rstrip("/")
    if request.method == "OPTIONS" or not path.startswith("/api/"):
        return await call_next(request)
    ip = request.client.host if request.client else ""
    strict = secured()
    public = public_mode()
    if public:
        if not public_demo.allowed(request.method, path):
            return denied(403, "This capability is unavailable in the public demo.")
        session = public_demo.visitor_id(request)
        if public_demo.needs_session(request.method, path) and session is None:
            return denied(400, "A random demo session ID is required.")
        request.state.demo_session = session
    elif not strict:
        local_peer = ip in LOCAL or (os.getenv("NOVA_DOCKER_LOOPBACK") == "true" and ip == docker_gateway())
        local_host = request.url.hostname in LOCAL or (ip == "testclient" and request.url.hostname == "testserver")
        if not local_peer or not local_host:
            return denied(403, "Local demo accepts loopback connections only.")
    if not strict and not public and request.headers.get("origin"):
        if urlparse(request.headers["origin"]).hostname not in LOCAL:
            return denied(403, "Untrusted origin.")
    if path in BLOCK or path.startswith(("/api/v1/office/upload", "/api/v1/office/user-tables")):
        return denied(404, "This capability is disabled.")
    if buyer_mode() == "unavailable" and (path.startswith("/api/admin/buyers/") or "/api/admin/agents/buyer_agents" in path):
        return denied(403, "Buyer simulation disabled.")
    if path == "/api/admin/reset-store" and not store_reset_available():
        return denied(403, "Store reset is available in local demo and Razorpay test mode with the embedded worker.")
    if not demo_features() and path in {"/api/admin/treasury/reset", "/api/simulation/failure-test",
                           "/api/settings", "/api/payment/ap2-save-token", "/api/payment/agent-autopay",
                           "/api/chat/conversational-checkout"}:
        return denied(403, "Demo feature disabled.")
    owner = path.startswith(("/api/admin", "/api/v1/office")) or path in OWNER
    supplied = request.headers.get("Authorization", "").encode()
    secret = os.getenv("NOVA_ADMIN_TOKEN", "")
    if owner and not public and (strict or secret) and (not secret or not hmac.compare_digest(supplied, ("Bearer " + secret).encode())):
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
    raw = b""
    if request.method not in {"GET", "HEAD"}:
        cap = 32768 if public else 1048576 if path == "/api/payment/webhook" else 131072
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
    if public and session and (not owner and public_demo.needs_session(request.method, path)):
        try:
            public_demo.scope_request(request, path, session, raw)
        except ValueError:
            return denied(400, "Invalid demo profile or request.")
    if path != "/api/payment/webhook":
        expensive = (request.method == "POST" and "chat" in path) or "/agents/trigger" in path or "/runtime/retry" in path
        if public:
            key = str(session) if session else ip
            if (limited(("public-total",), 2400)
                or limited(("public-visitor", key, expensive), 8 if expensive else 180)
                or (expensive and limited(("public-expensive",), 60))
                or (path == "/api/admin/agents/trigger" and limited(("public-trigger",), 2))):
                return denied(429, "Demo request limit reached. Retry shortly.")
        elif limited((ip, request.state.user_id, expensive), 30 if expensive else 900):
            return denied(429, "Request limit reached. Retry shortly.")
    response = await call_next(request)
    response.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
                             "Cache-Control": "no-store", "X-Request-ID": uuid.uuid4().hex})
    return response
