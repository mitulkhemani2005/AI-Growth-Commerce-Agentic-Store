"""Execute signed synthetic buyer checkouts against Razorpay's hosted test bank."""

import asyncio
import json
import random
import shutil

from fastapi import HTTPException

from backend.access import buyer_mode
from backend.ap2_checkout import test_buyer_proof
from backend.cart_manager import cart_manager
from backend.config import BASE_DIR
from backend.database import paise
from backend.inventory_manager import inventory_manager
from backend.payment_manager import payment_manager
from backend.reservations import active, committed
from backend.transactions import serialized

RUNNER = BASE_DIR / "frontend" / "scripts" / "razorpay-test-buyer.mjs"
ADDRESS = "Nova Test Lab, Bengaluru 560001, India"
LIMIT = 2500000


def require_test_gateway():
    if buyer_mode() != "razorpay_test" or payment_manager.mode != "razorpay":
        raise HTTPException(403, "AI buyer checkout requires the local Razorpay test profile.")
    if not payment_manager.key_id.startswith("rzp_test_") or payment_manager.client is None:
        raise HTTPException(503, "Configure a Razorpay test key and restart the API.")


def checkout_records(user):
    rows = payment_manager._intents.get()
    return sorted(
        ((ref, row) for ref, row in rows.items() if row.get("user_id") == user and row.get("buyer_test")),
        key=lambda entry: entry[1]["created_at"],
        reverse=True,
    )


def bind_run(ref, run_id):
    """Remember which queued run resumed this order so a retried job cannot buy again."""
    rows = payment_manager._intents.mutate(
        lambda intents: {
            **intents,
            ref: {**intents[ref], "buyer_runs": list(dict.fromkeys([*intents[ref].get("buyer_runs", []), run_id]))},
        }
    )
    return rows[ref]


def choose_basket(products, reserved, preferred, *, rng=random):
    """Sample distinct available SKUs, weighting each persona's preferred categories."""
    pool = []
    for product in products:
        price = paise(product["PRICE"])
        available = product["STOCK_REMAINING"] - reserved.get(product["id"], 0)
        if available > 0 and 0 < price <= LIMIT:
            pool.append((product, price, available))
    target = rng.randint(1, min(4, len(pool))) if pool else 0
    basket, remaining = [], LIMIT
    while pool and len(basket) < target:
        slots = target - len(basket)
        affordable = [row for row in pool if row[1] <= remaining]
        if not affordable:
            break
        floor_prices = sorted(row[1] for row in affordable)
        candidates = []
        for row in affordable:
            others = floor_prices.copy()
            others.remove(row[1])
            reserve = sum(others[:slots - 1])
            if len(others) >= slots - 1 and row[1] <= remaining - reserve:
                candidates.append((row, reserve))
        if not candidates:
            target -= 1
            continue
        chosen, reserve = rng.choices(
            candidates, weights=[3 if row[0]["PRODUCT_TYPE"] in preferred else 1 for row, _ in candidates]
        )[0]
        product, price, available = chosen
        quantity = rng.randint(1, min(5, available, (remaining - reserve) // price))
        basket.append((product["id"], quantity))
        remaining -= price * quantity
        pool.remove(chosen)
    return basket if LIMIT - remaining >= 100 else []


@serialized
def prepare(buyer, run_id):
    from backend.main import RazorpayCreateOrderRequest, create_order_from_review

    require_test_gateway()
    user = buyer["id"]
    records = checkout_records(user)
    for ref, row in records:
        if row["buyer_test"] == run_id or run_id in row.get("buyer_runs", []):
            return ref, row
    for ref, row in records:
        if not row.get("result") and ref in active():
            return ref, bind_run(ref, run_id)
        if not row.get("result") and not row.get("buyer_expired_unpaid"):
            raise HTTPException(409, "Check the previous test payment before placing a new order.")

    basket = choose_basket(inventory_manager.get_all_products(), committed(), buyer.get("preferred_categories", []))
    if not basket:
        raise HTTPException(409, "No available basket fits the Razorpay test checkout limits.")
    cart_manager.clear_cart(user)
    for sku, quantity in basket:
        result = cart_manager.add_to_cart(user, sku, quantity)
        if not result.get("success"):
            raise HTTPException(409, result.get("error", "Unable to prepare buyer cart."))
    cart = result["cart"]
    approval = test_buyer_proof(payment_manager.key_secret, user, cart, ADDRESS)
    order = create_order_from_review(
        RazorpayCreateOrderRequest(
            user_id=user,
            shipping_address=ADDRESS,
            ap2=True,
            reviewed_total_paise=cart["total_paise"],
            reviewed_items=[
                {"id": p["id"], "quantity": p["quantity"], "unit_paise": paise(p["PRICE"])} for p in cart["items"]
            ],
            mandates=approval,
        )
    )
    ref = order["razorpay_order_id"]
    intents = payment_manager._intents.mutate(lambda rows: {**rows, ref: {**rows[ref], "buyer_test": run_id}})
    return ref, intents[ref]


def reconcile(ref):
    """Recover a captured test expense after a lost callback or worker restart."""
    from backend.settlement import process_event

    require_test_gateway()
    current = payment_manager._intents.get()[ref]
    if current.get("result"):
        return current["result"]["order"]
    rows = payment_manager.client.order.payments(ref)["items"]
    for payment in rows:
        if payment["status"] == "captured":
            if ref not in active():
                raise HTTPException(409, "Captured test payment needs review because the inventory hold expired.")
            process_event({**payment, "event": "payment.captured"})
            return payment_manager._intents.get()[ref]["result"]["order"]
    if any(p["status"] == "authorized" for p in rows):
        raise HTTPException(409, "Razorpay authorized the payment. Waiting for capture.")
    if ref not in active():
        payment_manager._intents.mutate(
            lambda intents: {**intents, ref: {**intents[ref], "buyer_expired_unpaid": True}}
        )
    return None


async def hosted_test_checkout(ref, intent, frontend_url):
    from backend.background_workers import background_worker

    require_test_gateway()
    if background_worker.resetting:
        raise HTTPException(409, "Checkout stopped for store reset.")
    node = shutil.which("node")
    if not node:
        raise HTTPException(503, "Install Node.js and the Playwright Chromium browser for Razorpay test checkout.")
    data = {"order": ref, "amount": intent["amount"], "key": payment_manager.key_id, "base": frontend_url}
    proc = await asyncio.create_subprocess_exec(
        node,
        str(RUNNER),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=str(BASE_DIR),
    )
    checkout = asyncio.create_task(proc.communicate(json.dumps(data).encode()))
    reset = asyncio.create_task(background_worker.reset_requested.wait())
    try:
        done, _ = await asyncio.wait({checkout, reset}, timeout=80, return_when=asyncio.FIRST_COMPLETED)
        if reset in done:
            raise HTTPException(409, "Checkout stopped for store reset.")
        if checkout not in done:
            raise TimeoutError("Razorpay checkout timed out.")
        stdout, stderr = checkout.result()
    finally:
        reset.cancel()
        if proc.returncode is None:
            proc.kill()
        await asyncio.gather(checkout, reset, return_exceptions=True)
    if proc.returncode:
        reason = stderr.decode(errors="replace").strip().splitlines()
        raise HTTPException(502, reason[-1][:220] if reason else "Hosted Razorpay test checkout did not complete.")
    return json.loads(stdout)


async def run(buyer, run_id, frontend_url):
    from backend.main import RazorpayVerifyPaymentRequest, settle
    from backend.background_workers import background_worker

    require_test_gateway()
    if background_worker.resetting:
        raise HTTPException(409, "Checkout stopped for store reset.")
    records = await asyncio.to_thread(checkout_records, buyer["id"])
    for _, old in records:
        if old.get("result") and (old["buyer_test"] == run_id or run_id in old.get("buyer_runs", [])):
            return old["result"]["order"]
    for old_ref, old in records:
        if old.get("result") or old.get("buyer_expired_unpaid"):
            continue
        recovered = await asyncio.to_thread(reconcile, old_ref)
        if recovered:
            await asyncio.to_thread(bind_run, old_ref, run_id)
            return recovered
        break
    ref, intent = await asyncio.to_thread(prepare, buyer, run_id)
    if intent.get("result"):
        return intent["result"]["order"]
    if ref not in active():
        raise HTTPException(409, "The test checkout expired. Start a new buyer cycle.")
    try:
        response = await hosted_test_checkout(ref, intent, frontend_url)
    except (HTTPException, asyncio.TimeoutError):
        if background_worker.resetting:
            raise
        order = await asyncio.to_thread(reconcile, ref)
        if order:
            return order
        raise
    if response.get("razorpay_order_id") != ref:
        raise HTTPException(409, "Razorpay returned a different order.")
    req = RazorpayVerifyPaymentRequest(user_id=buyer["id"], **response)
    # Some test-bank callbacks arrive just before Razorpay marks the payment captured.
    for attempt in range(5):
        if background_worker.resetting:
            raise HTTPException(409, "Checkout stopped for store reset.")
        try:
            result = await asyncio.to_thread(settle, req)
            return result["order"]
        except HTTPException as exc:
            if attempt == 4 or exc.detail != "Payment has not been captured for this order amount.":
                raise
            await asyncio.sleep(2)
