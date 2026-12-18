"""Verified provider callbacks are persisted before acknowledgement and replayed by the worker."""
import hashlib
import hmac
import json
import os
from fastapi import APIRouter, HTTPException, Request
from backend import database
from backend.config import PAYMENT_MODE, RAZORPAY_TEST, data_file
from backend.transactions import serialized
from backend.async_store import AsyncJSONStore
from backend.payment_manager import payment_manager
from backend.order_manager import order_manager
from backend.treasury_manager import treasury_manager
from backend.reservations import active, release

router = APIRouter()
refunds = AsyncJSONStore(data_file("refund_requests.json"), dict)
retired_test_payments = AsyncJSONStore(data_file("retired_test_payments.json"), dict)


@router.post("/api/payment/webhook")
async def webhook(request: Request):
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
    if not secret or PAYMENT_MODE != "razorpay" or not database.ENABLED:
        raise HTTPException(503, "Gateway notifications are disabled.")
    raw = await request.body()
    signature = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature.encode(), request.headers.get("x-razorpay-signature", "").encode()):
        raise HTTPException(401, "Invalid provider signature.")
    try:
        body = json.loads(raw)
        kind = body["event"]
        if kind not in {"payment.captured", "refund.processed", "refund.failed"}:
            return {"accepted": False}
        obj = body["payload"][kind.split(".")[0]]["entity"]
        event = {key: obj.get(key) for key in ("id", "order_id", "payment_id", "amount", "currency", "status")}
        if not event["id"] or not isinstance(event["amount"], int):
            raise ValueError()
        event["event"] = kind
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(400, "Malformed provider event.")
    import asyncio
    await asyncio.to_thread(database.enqueue, "provider", event, "provider-" + hashlib.sha256(raw).hexdigest())
    return {"accepted": True}


@serialized
def process_event(event):
    if RAZORPAY_TEST:
        retired = retired_test_payments.get()
        if event.get("order_id") in retired.get("orders", {}) or event.get("payment_id") in retired.get("refunds", {}):
            return
    if event["event"] == "payment.captured":
        from backend.main import settle, RazorpayVerifyPaymentRequest
        ref = event["order_id"]
        intent = payment_manager._intents.get().get(ref)
        if (not intent or intent.get("is_sandbox") or event["amount"] != intent["amount"]
                or event["currency"] != "INR" or event["status"] != "captured"):
            raise ValueError("Unmatched capture")
        settle(RazorpayVerifyPaymentRequest(user_id=intent["user_id"], razorpay_order_id=ref,
               razorpay_payment_id=event["id"], razorpay_signature="provider_event"), provider_event=True)
        return
    pending = refunds.get()
    entry = pending.get(event["payment_id"])
    if not entry or entry["amount"] != event["amount"] or event.get("currency") != "INR":
        raise ValueError("Unmatched refund")
    if entry["status"] == "review" and entry["id"] is None:
        entry["id"] = event["id"]
    if entry["id"] != event["id"] or event.get("status") != event["event"].split(".")[-1]:
        raise ValueError("Mismatched refund state")
    if entry["status"] == "processed":
        return
    if event["event"] == "refund.processed":
        result = order_manager.refund_order(entry["order_id"], {"refund_id": event["id"], "status": "processed",
                                                                 "amount": event["amount"] / 100})
        if not result["success"]:
            raise RuntimeError("Refund requires operator review.")
        treasury_manager.deduct_refund(event["amount"] / 100, entry["order_id"])
        entry["status"] = "processed"
    else:
        entry["status"] = "failed"
        orders = order_manager._read_orders()
        next(row for row in orders if row["order_id"] == entry["order_id"])["refund_status"] = "failed"
        order_manager._write_orders(orders)
    refunds.set(pending)


@router.get("/api/payment/pending")
def pending_checkout(request: Request, user_id: str):
    """Recover the original gateway quote when the browser no longer has its reference."""
    user = request.state.user_id or user_id
    if PAYMENT_MODE == "razorpay":
        intents = payment_manager._intents.get()
        for ref, hold in active().items():
            intent = intents.get(ref, {})
            if (hold["owner"] == user and intent.get("user_id") == user
                    and not intent.get("is_sandbox") and not intent.get("result")):
                return {"ref": ref, "amount": intent["amount"], "ap2": bool(intent.get("ap2")),
                        "address": intent["shipping_address"], "expires_at": intent["expires_at"],
                        "items": [{"name": p["PRODUCT_NAME"], "quantity": p["quantity"]}
                                  for p in intent["quote"]["items"]]}
    return {"ref": None}


@router.get("/api/payment/status/{ref}")
def status(ref: str, request: Request, user_id: str):
    user_id = request.state.user_id or user_id
    intent = payment_manager._intents.get().get(ref)
    if not intent or intent.get("user_id") != user_id:
        raise HTTPException(404, "Checkout unavailable.")
    if intent.get("result"):
        return {"state": "confirmed", "order_id": intent["result"]["order"]["order_id"]}
    return {"state": "pending" if ref in active() else "expired", "expires_at": intent.get("expires_at")}


@router.post("/api/payment/reconcile/{ref}")
def reconcile(ref: str, request: Request, user_id: str):
    """Recover a dismissed popup or lost callback using the provider's own payment list."""
    user = request.state.user_id or user_id
    summary = status(ref, request, user)
    if summary["state"] == "confirmed":
        return summary
    intent = payment_manager._intents.get()[ref]
    if PAYMENT_MODE != "razorpay" or intent.get("is_sandbox"):
        return summary
    try:
        payments = payment_manager.client.order.payments(ref)["items"]
    except Exception:
        raise HTTPException(502, "Could not check Razorpay. Retry before attempting another payment.")
    for payment in payments:
        if payment.get("status") == "captured":
            if summary["state"] == "expired":
                raise HTTPException(409, "Payment captured after the hold expired. Contact the store before paying again.")
            if (payment.get("order_id") != ref or payment.get("amount") != intent["amount"]
                    or payment.get("currency") != "INR" or not payment.get("id")):
                raise HTTPException(409, "Payment does not match the original order. Contact the store.")
            process_event({**payment, "event":"payment.captured"})
            return status(ref, request, user)
    if any(p.get("status") == "authorized" for p in payments):
        return {"state":"authorized"}
    if summary["state"] == "pending":
        summary["checkout"] = {k:intent.get(k) for k in ("razorpay_order_id","key_id","amount","currency","ap2")}
    return summary


@router.post("/api/payment/release/{ref}")
def cancel_hold(ref: str, request: Request, user_id: str):
    if PAYMENT_MODE != "demo":
        raise HTTPException(409, "Gateway checkouts expire automatically.")
    return {"released": release(ref, request.state.user_id or user_id)}
