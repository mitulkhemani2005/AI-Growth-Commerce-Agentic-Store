"""Exclusive, expiring stock holds shared by all checkout paths."""
import time
from collections import Counter
from backend.async_store import AsyncJSONStore
from backend.config import data_file
from backend.transactions import serialized

holds = AsyncJSONStore(data_file("reservations.json"), dict)


def active():
    now = time.time()
    return {k: v for k, v in holds.get().items() if v["expires_at"] > now}


def committed(exclude=None):
    units = Counter()
    for ref, hold in active().items():
        if ref != exclude:
            units.update(hold["units"])
    return units


@serialized
def reserve(ref, user, cart):
    from backend.inventory_manager import inventory_manager
    live = active()
    units = Counter()
    for item in cart["items"]:
        units[item["id"]] += item["quantity"]
    if not units:
        return {"success": False, "error": "Bag is empty."}
    others = Counter()
    for hold in live.values():
        if hold["owner"] != user:
            others.update(hold["units"])
    stock = {p["id"]: p["STOCK_REMAINING"] for p in inventory_manager.get_all_products()}
    if any(n <= 0 or n + others[sku] > stock.get(sku, 0) for sku, n in units.items()):
        return {"success": False, "error": "Insufficient available stock. Refresh the bag."}
    live = {k: v for k, v in live.items() if v["owner"] != user}
    live[ref] = {"owner": user, "expires_at": time.time() + 900, "units": dict(units)}
    holds.set(live)
    return {"success": True, "reservation_id": ref, "expires_at": live[ref]["expires_at"]}


@serialized
def release(ref, owner):
    live = active()
    if live.get(ref, {}).get("owner") == owner:
        live.pop(ref)
        holds.set(live)
        return True
    return False
