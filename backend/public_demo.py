"""The small, anonymous API surface exposed by the public portfolio demo."""

import hashlib
import json
import re
from urllib.parse import parse_qsl, urlencode
from uuid import UUID
from datetime import datetime
from backend.agent_directory import AGENTS

PROFILES = {"user_alex": "Alex Rivera", "user_sarah": "Sarah Chen"}
ADDRESS = "Demo delivery address"
CUSTOMER_GET = (
    r"/api/(?:user|cart|cart/cross-sells|orders|orders/[^/]+|chat/history|payment/ap2-status|payment/pending|payment/status/[^/]+)"
)
CUSTOMER_POST = (
    r"/api/(?:cart/add|cart/remove|cart/clear|checkout|chat|payment/create-order|payment/verify|"
    r"payment/release/[^/]+|orders/[^/]+/refund)"
)
BODY_USER = {"/api/cart/add", "/api/cart/remove", "/api/checkout", "/api/chat",
             "/api/payment/create-order", "/api/payment/verify"}
PUBLIC_GET = {
    "/api/live", "/api/ready", "/api/health", "/api/inventory", "/api/payment/config",
    "/api/system/overview", "/api/campaigns/active", "/api/agent-catalog",
    "/api/admin/overview", "/api/admin/runtime", "/api/admin/inventory",
    "/api/admin/orders", "/api/admin/agent-logs", "/api/admin/chat/history",
}


def allowed(method, path):
    if method in {"GET", "HEAD"}:
        return path in PUBLIC_GET or bool(re.fullmatch(r"/api/inventory/[^/]+", path)) or bool(re.fullmatch(CUSTOMER_GET, path))
    if method == "POST":
        return bool(re.fullmatch(CUSTOMER_POST, path)) or path in {"/api/admin/chat", "/api/admin/agents/trigger"}
    return method == "DELETE" and path in {"/api/chat/history", "/api/admin/chat/history"}


def visitor_id(request):
    try:
        value = UUID(request.headers.get("X-Nova-Demo-Session", ""))
        if value.version != 4:
            return None
        return value
    except (ValueError, AttributeError):
        return None


def customer_id(session, profile):
    digest = hashlib.sha256(session.bytes).hexdigest()
    return f"demo_{digest}_{profile}"


def needs_session(method, path):
    return (bool(re.fullmatch(CUSTOMER_GET, path)) or bool(re.fullmatch(CUSTOMER_POST, path))
            or path in {"/api/admin/orders", "/api/admin/chat", "/api/admin/chat/history",
                        "/api/admin/agents/trigger"})


def scope_request(request, path, session, raw):
    """Translate public profile IDs into unguessable, session-scoped store IDs."""
    pairs = parse_qsl(request.scope["query_string"].decode(), keep_blank_values=True)
    query_users = [value for key, value in pairs if key == "user_id"]
    try:
        body = json.loads(raw) if path in BODY_USER else None
        if body is not None and not isinstance(body, dict):
            raise ValueError()
        profiles = query_users + ([body["user_id"]] if body is not None and "user_id" in body else [])
        profile = profiles[0] if profiles else "user_alex"
        if profile not in PROFILES or any(value != profile for value in profiles):
            raise ValueError()
    except (ValueError, TypeError, UnicodeError):
        raise ValueError("Invalid demo profile.") from None
    identity = customer_id(session, profile)
    request.state.user_id = identity
    request.state.demo_profile = profile
    if query_users or re.fullmatch(CUSTOMER_GET, path) or path == "/api/cart/clear" or path.startswith(("/api/orders/", "/api/payment/")):
        pairs = [(key, value) for key, value in pairs if key != "user_id"] + [("user_id", identity)]
        request.scope["query_string"] = urlencode(pairs).encode()
    if body is not None:
        body["user_id"] = identity
        if path in {"/api/checkout", "/api/payment/create-order"}:
            body["shipping_address"] = ADDRESS
        if path == "/api/checkout":
            body["payment_method"] = "Demo checkout"
        request._body = json.dumps(body).encode()
    return identity


def fleet_view(fleet):
    """Only expose known specialist metadata and numeric runtime state."""
    agents = {}
    for key, (name, description) in AGENTS.items():
        state = fleet.get("agents", {}).get(key, {})
        status = state.get("status")
        row = {"name": name, "description": description, "enabled": bool(state.get("enabled", True)),
               "status": status if status in {"RUNNING 24/7", "EXECUTING", "ERROR", "PAUSED", "MANUAL"} else "MANUAL"}
        for field in ("actions_count", "interval_seconds", "next_due_in_seconds"):
            if isinstance(state.get(field), (int, float)):
                row[field] = state[field]
        try:
            row["last_run"] = datetime.fromisoformat(state["last_run"]).isoformat()
        except (KeyError, TypeError, ValueError):
            pass
        agents[key] = row
    return {"is_running_24_7": bool(fleet.get("is_running_24_7")), "agents": agents}


def log_view(logs):
    names = {name for name, _ in AGENTS.values()}
    result = []
    for log in logs:
        if log.get("agent_name") not in names:
            continue
        try:
            timestamp = datetime.fromisoformat(log["timestamp"]).isoformat()
        except (KeyError, TypeError, ValueError):
            continue
        action = log.get("action")
        result.append({"id": f"activity-{len(result)}-{timestamp}", "agent_name": log["agent_name"],
                       "timestamp": timestamp, "action": action if action in {"Cycle started", "Cycle completed", "Cycle failed"}
                       else "Agent activity", "details": "Specialist activity recorded."})
    return result
