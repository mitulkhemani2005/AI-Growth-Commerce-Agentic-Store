from backend.transactions import serialized
from backend.config import DATA_DIR, data_file
import os
import threading
from typing import List, Dict, Any, Optional

from backend.async_store import AsyncJSONStore
from backend.database import paise
from backend.policy_engine import MIN_TREASURY_RESERVE

INVENTORY_FILE = data_file("inventory.json")
_lock = threading.RLock()
restock_policy = AsyncJSONStore(data_file("restock_policy.json"), lambda: {"minimum": 2, "maximum": 10})


class InventoryManager:
    def __init__(self, file_path: str = INVENTORY_FILE):
        self.file_path = file_path
        self._store = AsyncJSONStore(self.file_path, default_factory=list)

    def _read_inventory(self) -> List[Dict[str, Any]]:
        return self._store.get()

    def _write_inventory(self, data: List[Dict[str, Any]]) -> None:
        self._store.set(data)

    async def _read_inventory_async(self) -> List[Dict[str, Any]]:
        return await self._store.get_async()

    async def _write_inventory_async(self, data: List[Dict[str, Any]]) -> None:
        await self._store.set_async(data)

    def get_all_products(self) -> List[Dict[str, Any]]:
        """Returns all products in inventory (served instantly from memory)."""
        return self._read_inventory()

    async def get_all_products_async(self) -> List[Dict[str, Any]]:
        """Non-blocking async retrieval of all products."""
        return await self._read_inventory_async()

    def get_product_by_id(self, product_id: str) -> Optional[Dict[str, Any]]:
        products = self._read_inventory()
        for p in products:
            if p.get("id") == product_id or p.get("PRODUCT_NAME", "").lower() == product_id.lower():
                return p
        return None

    async def get_product_by_id_async(self, product_id: str) -> Optional[Dict[str, Any]]:
        products = await self._read_inventory_async()
        for p in products:
            if p.get("id") == product_id or p.get("PRODUCT_NAME", "").lower() == product_id.lower():
                return p
        return None

    def search_products(
        self,
        query: Optional[str] = None,
        product_type: Optional[str] = None,
        product_types: Optional[List[str]] = None,
        size: Optional[str] = None,
        min_price: Optional[float] = None,
        max_price: Optional[float] = None,
        in_stock_only: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Search products with support for single and multiple product types, size, price, and keywords.
        """
        products = self._read_inventory()
        results = []

        query_terms = [t.lower().strip() for t in query.split()] if query else []
        target_types = []
        if product_type:
            target_types.append(product_type.lower().strip())
        if product_types:
            target_types.extend([t.lower().strip() for t in product_types if t])

        for p in products:
            p_name = p.get("PRODUCT_NAME", "").lower()
            p_desc = p.get("DESCRIPTION", "").lower()
            p_type = p.get("PRODUCT_TYPE", "").lower()
            p_tags = [t.lower() for t in p.get("TAGS", [])]
            p_price = p.get("PRICE", 0.0)
            p_stock = p.get("STOCK_REMAINING", 0)
            p_size = p.get("PRODUCT_SIZE", "")

            # Filter by multiple product types if specified
            if target_types:
                match_type = any(
                    tt in p_type or tt in p_tags or any(tt in name_word for name_word in p_name.split())
                    for tt in target_types
                )
                if not match_type:
                    continue

            # Filter by size
            if size and size.lower() != "all":
                if size.lower() not in p_size.lower():
                    continue

            # Filter by price range
            if min_price is not None and p_price < min_price:
                continue
            if max_price is not None and p_price > max_price:
                continue

            # Filter by in-stock
            if in_stock_only and p_stock <= 0:
                continue

            # Keyword query matching
            if query_terms:
                matched_all = True
                for term in query_terms:
                    term_match = (
                        term in p_name
                        or term in p_desc
                        or term in p_type
                        or any(term in tag for tag in p_tags)
                        or term == p.get("id", "").lower()
                    )
                    if not term_match:
                        matched_all = False
                        break
                if not matched_all:
                    continue

            results.append(p)

        return results

    def get_product_sizes(self, product_name: str) -> List[Dict[str, Any]]:
        """Finds all available variants/sizes for a given product base name."""
        products = self._read_inventory()
        base_name = product_name.lower().strip()
        variants = []
        for p in products:
            p_name = p.get("PRODUCT_NAME", "").lower()
            if base_name in p_name or p_name in base_name:
                variants.append({
                    "id": p.get("id"),
                    "name": p.get("PRODUCT_NAME"),
                    "size": p.get("PRODUCT_SIZE", "Standard"),
                    "stock": p.get("STOCK_REMAINING", 0),
                    "price": p.get("PRICE", 0.0),
                    "base_price": p.get("BASE_PRICE", p.get("PRICE", 0.0))
                })
        return variants

    @serialized
    def deduct_stock(self, items_or_id: Any, quantity: Optional[int] = None, reservation_id=None) -> Dict[str, Any]:
        """
        Atomically decrements STOCK_REMAINING for a list of items upon order placement.
        Accepts either list of items [{'id': ..., 'quantity': ...}] or (product_id, quantity).
        """
        if isinstance(items_or_id, str):
            items = [{"id": items_or_id, "quantity": quantity or 1}]
        elif isinstance(items_or_id, list):
            items = items_or_id
        elif isinstance(items_or_id, dict):
            items = [items_or_id]
        else:
            items = []

        aggregated = {}
        for item in items:
            qty = item.get("quantity", 1)
            if isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
                return {"success": False, "error": "Quantity must be a positive integer."}
            pid = item.get("id")
            aggregated[pid] = aggregated.get(pid, 0) + qty
        items = [{"id": pid, "quantity": qty} for pid, qty in aggregated.items()]
        with _lock:
            products = self._read_inventory()
            products_map = {p["id"]: p for p in products}

            # First validate all items have sufficient stock
            for item in items:
                p_id = item.get("id")
                qty = item.get("quantity", 1)
                if p_id not in products_map:
                    return {"success": False, "error": f"Product ID {p_id} not found."}
                from backend.reservations import committed
                current_stock = products_map[p_id].get("STOCK_REMAINING", 0) - committed(reservation_id)[p_id]
                if current_stock < qty:
                    p_name = products_map[p_id].get("PRODUCT_NAME", p_id)
                    return {
                        "success": False,
                        "error": f"Insufficient stock for '{p_name}'. Available: {current_stock}, Requested: {qty}"
                    }

            # If all valid, deduct stock
            updated_items = []
            for item in items:
                p_id = item.get("id")
                qty = item.get("quantity", 1)
                products_map[p_id]["STOCK_REMAINING"] -= qty
                updated_items.append({
                    "id": p_id,
                    "PRODUCT_NAME": products_map[p_id]["PRODUCT_NAME"],
                    "PRODUCT_SIZE": products_map[p_id]["PRODUCT_SIZE"],
                    "new_stock": products_map[p_id]["STOCK_REMAINING"]
                })

            # Save updated inventory atomically
            self._write_inventory(products)

            # Check for low stock items to emit event (Inventory Manager -> Price Manager)
            for u in updated_items:
                if u.get("new_stock", 0) <= 4:
                    try:
                        from backend.events import emit_store_event, EventType
                        emit_store_event(
                            event_type=EventType.PRODUCT_LOW_STOCK,
                            source_agent="Inventory Manager",
                            payload={
                                "product_id": u.get("id"),
                                "product_name": u.get("PRODUCT_NAME"),
                                "stock_remaining": u.get("new_stock")
                            },
                            priority="high"
                        )
                    except Exception as e:
                        print(f"[Low Stock Event Error]: {e}", flush=True)

            return {
                "success": True,
                "deducted_items": updated_items
            }

    @serialized
    def restore_stock(self, items_or_id: Any, quantity: Optional[int] = None) -> Dict[str, Any]:
        """
        Atomically increments STOCK_REMAINING when an order is refunded or cancelled.
        Accepts either list of items [{'id': ..., 'quantity': ...}] or (product_id, quantity).
        """
        if isinstance(items_or_id, str):
            items = [{"id": items_or_id, "quantity": quantity or 1}]
        elif isinstance(items_or_id, list):
            items = items_or_id
        elif isinstance(items_or_id, dict):
            items = [items_or_id]
        else:
            items = []

        with _lock:
            products = self._read_inventory()
            products_map = {p["id"]: p for p in products}
            restored_items = []
            for item in items:
                p_id = item.get("id")
                qty = item.get("quantity", 1)
                if p_id in products_map:
                    products_map[p_id]["STOCK_REMAINING"] = products_map[p_id].get("STOCK_REMAINING", 0) + qty
                    restored_items.append({
                        "id": p_id,
                        "PRODUCT_NAME": products_map[p_id]["PRODUCT_NAME"],
                        "new_stock": products_map[p_id]["STOCK_REMAINING"]
                    })

            self._write_inventory(products)

            return {
                "success": True,
                "restored_items": restored_items
            }

    def reconcile_stock(self, product_id: str, quantity: int) -> Dict[str, Any]:
        """Convenience method to increment stock for a single SKU."""
        return self.restore_stock(product_id, quantity)

    @serialized
    def update_stock(self, product_id: str, new_stock: int) -> Dict[str, Any]:
        """Directly sets STOCK_REMAINING for a product."""
        with _lock:
            products = self._read_inventory()
            found = False
            target = None
            for p in products:
                if p.get("id") == product_id or p.get("PRODUCT_NAME", "").lower() == product_id.lower():
                    from backend.reservations import committed
                    if new_stock < committed()[p["id"]]:
                        return {"success": False, "error": "Stock is reserved for checkout."}
                    p["STOCK_REMAINING"] = max(0, int(new_stock))
                    found = True
                    target = p
                    break
            if not found:
                return {"success": False, "error": f"Product '{product_id}' not found."}

            self._write_inventory(products)

            return {
                "success": True,
                "message": f"Updated stock for '{target['PRODUCT_NAME']}' to {target['STOCK_REMAINING']} units.",
                "product": target
            }

    def update_product_price(self, product_id: str, new_price: float) -> Dict[str, Any]:
        """Convenience alias for update_price."""
        return self.update_price(product_id, new_price)

    @serialized
    def update_price(self, product_id: str, new_price: float, base_price: Optional[float] = None, enforce_base_price: bool = True) -> Dict[str, Any]:
        """Directly sets PRICE for a product, ensuring it meets or exceeds BASE_PRICE floor if enforced."""
        with _lock:
            products = self._read_inventory()
            found = False
            target = None
            old_price = 0.0
            for p in products:
                if p.get("id") == product_id or p.get("PRODUCT_NAME", "").lower() == product_id.lower():
                    if base_price is not None:
                        p["BASE_PRICE"] = round(float(base_price), 2)
                    
                    old_price = float(p.get("PRICE", 0.0))
                    floor = p.get("BASE_PRICE", 0.0) if enforce_base_price else 0.0
                    p["PRICE"] = round(max(floor, float(new_price)), 2)
                    found = True
                    target = p
                    break
            if not found:
                return {"success": False, "error": f"Product '{product_id}' not found."}

            self._write_inventory(products)

            # Emit price changed event (Price Manager -> Inventory Manager)
            if target["PRICE"] != old_price:
                try:
                    from backend.events import emit_store_event, EventType
                    emit_store_event(
                        event_type=EventType.PRICE_CHANGED,
                        source_agent="Price Manager",
                        payload={
                            "product_id": target["id"],
                            "product_name": target["PRODUCT_NAME"],
                            "old_price": old_price,
                            "new_price": target["PRICE"],
                            "reason": "Dynamic price recalibration"
                        }
                    )
                except Exception as e:
                    print(f"[Price Event Error]: {e}", flush=True)

            return {
                "success": True,
                "message": f"Updated price for '{target['PRODUCT_NAME']}' to ₹{target['PRICE']:,.2f} (Base: ₹{target.get('BASE_PRICE', target['PRICE']):,.2f}).",
                "product": target
            }

    @serialized
    def update_base_price(self, product_id: str, new_base_price: float) -> Dict[str, Any]:
        """Sets the BASE_PRICE threshold for a product and adjusts current PRICE if below base."""
        with _lock:
            products = self._read_inventory()
            found = False
            target = None
            for p in products:
                if p.get("id") == product_id or p.get("PRODUCT_NAME", "").lower() == product_id.lower():
                    p["BASE_PRICE"] = round(float(new_base_price), 2)
                    if p.get("PRICE", 0.0) < p["BASE_PRICE"]:
                        p["PRICE"] = p["BASE_PRICE"]
                    found = True
                    target = p
                    break
            if not found:
                return {"success": False, "error": f"Product '{product_id}' not found."}

            self._write_inventory(products)

            return {
                "success": True,
                "message": f"Updated BASE_PRICE for '{target['PRODUCT_NAME']}' to ₹{target['BASE_PRICE']:,.2f}.",
                "product": target
            }

    @serialized
    def replenish_minimum(self, product_id: str, actor: str) -> Dict[str, Any]:
        from backend.reservations import committed

        product = self.get_product_by_id(product_id)
        if not product:
            return {"success": False, "error": f"Product '{product_id}' not found."}
        available = int(product["STOCK_REMAINING"]) - committed().get(product_id, 0)
        quantity = restock_policy.get()["minimum"] - available
        if quantity <= 0:
            return {"success": True, "quantity_acquired": 0}
        return self.acquire_wholesale_stock(product_id, quantity, actor, affordable=True)

    @serialized
    def acquire_wholesale_stock(
        self, product_identifier: str, quantity: int, actor: str = "CEO", *, affordable: bool = False,
    ) -> Dict[str, Any]:
        """
        Acquires inventory stock at wholesale BASE_PRICE using the store Treasury Bank Balance.
        Deducts cost from CEO bank balance and increments stock units upon successful treasury transaction.
        """
        from backend.treasury_manager import treasury_manager
        with _lock:
            products = self._read_inventory()
            found = False
            target = None
            ident_clean = product_identifier.lower().strip()
            for p in products:
                if ident_clean and (p.get("id", "").lower() == ident_clean or ident_clean in p.get("PRODUCT_NAME", "").lower()):
                    target = p
                    found = True
                    break
            if not found:
                return {"success": False, "error": f"Product '{product_identifier}' not found in catalog."}

            maximum = restock_policy.get()["maximum"]
            room = maximum - int(target.get("STOCK_REMAINING", 0))
            qty = min(int(quantity), room)
            if qty <= 0:
                return {"success": False, "error": f"No stock can be added within the configured maximum of {maximum} units."}
            base_price = float(target.get("BASE_PRICE", target.get("PRICE", 1.0)))
            if affordable and paise(base_price) > 0:
                balance = paise(treasury_manager.get_summary()["bank_balance"] - MIN_TREASURY_RESERVE)
                qty = min(qty, balance // paise(base_price))
                if qty <= 0:
                    return {"success": False, "error": "The treasury cannot afford one unit while preserving its reserve."}

            # Deduct funds from Treasury Bank Balance at Base Wholesale Price
            spend_res = treasury_manager.spend_for_stock(
                product_id=target["id"],
                product_name=target["PRODUCT_NAME"],
                quantity=qty,
                base_price=base_price,
                actor=actor
            )
            if not spend_res.get("success"):
                return spend_res

            # Increment stock in inventory
            target["STOCK_REMAINING"] = target.get("STOCK_REMAINING", 0) + qty
            self._write_inventory(products)

            # Emit restock event to notify Price Manager and Finance Manager
            try:
                from backend.events import emit_store_event, EventType
                emit_store_event(
                    event_type=EventType.INVENTORY_RESTOCKED,
                    source_agent="Inventory Manager",
                    payload={
                        "product_id": target["id"],
                        "product_name": target["PRODUCT_NAME"],
                        "quantity": qty,
                        "total_cost": spend_res["total_cost"]
                    }
                )
            except Exception as e:
                print(f"[Restock Event Error]: {e}", flush=True)

            return {
                "success": True,
                "message": f"Successfully acquired {qty} units of '{target['PRODUCT_NAME']}' at wholesale Base Price ₹{base_price:,.2f}/unit (Total: ₹{spend_res['total_cost']:,.2f}). Remaining bank balance: ₹{spend_res['new_balance']:,.2f}.",
                "product": target,
                "quantity_acquired": qty,
                "base_price": base_price,
                "total_cost": spend_res["total_cost"],
                "new_bank_balance": spend_res["new_balance"]
            }

    @serialized
    def restock_product(self, product_identifier: str, quantity: int) -> Dict[str, Any]:
        """Increments stock for a product by a specified quantity."""
        with _lock:
            products = self._read_inventory()
            found = False
            target = None
            ident_clean = product_identifier.lower().strip()
            for p in products:
                if p.get("id", "").lower() == ident_clean or ident_clean in p.get("PRODUCT_NAME", "").lower():
                    p["STOCK_REMAINING"] = p.get("STOCK_REMAINING", 0) + max(1, int(quantity))
                    target = p
                    found = True
                    break
            if not found:
                return {"success": False, "error": f"Product '{product_identifier}' not found."}

            self._write_inventory(products)

            return {
                "success": True,
                "message": f"Restocked {quantity} units for '{target['PRODUCT_NAME']}'. New stock: {target['STOCK_REMAINING']}.",
                "product": target
            }


    @serialized
    def add_product(self, product_data: Dict[str, Any]) -> Dict[str, Any]:
        """Adds a brand new product to the catalog with BASE_PRICE."""
        with _lock:
            products = self._read_inventory()
            import uuid
            new_id = product_data.get("id") or f"prod_{uuid.uuid4().hex[:6]}"
            base_p = float(product_data.get("BASE_PRICE") if product_data.get("BASE_PRICE") is not None else product_data.get("PRICE", 49.99))
            price_p = max(base_p, float(product_data.get("PRICE", base_p)))
            new_prod = {
                "id": new_id,
                "PRODUCT_NAME": product_data.get("PRODUCT_NAME", "New Product"),
                "PRODUCT_TYPE": product_data.get("PRODUCT_TYPE", "Accessories"),
                "PRODUCT_SIZE": product_data.get("PRODUCT_SIZE", "One Size"),
                "STOCK_REMAINING": max(0, int(product_data.get("STOCK_REMAINING", 10))),
                "BASE_PRICE": round(base_p, 2),
                "PRICE": round(price_p, 2),
                "RATING": float(product_data.get("RATING", 5.0)),
                "DESCRIPTION": product_data.get("DESCRIPTION", "Premium product in the autonomous catalog."),
                "IMAGE": product_data.get("IMAGE", "/static/images/cyberflex_runner.svg"),
                "TAGS": product_data.get("TAGS", ["new", "store"])
            }
            products.append(new_prod)
            self._write_inventory(products)

            return {
                "success": True,
                "message": f"Added product '{new_prod['PRODUCT_NAME']}' (ID: {new_prod['id']}, Base: ₹{new_prod['BASE_PRICE']:,.2f}, Price: ₹{new_prod['PRICE']:,.2f}).",
                "product": new_prod
            }

    @serialized
    def bulk_price_adjustment(self, category: Optional[str] = None, percentage: float = 0.0) -> Dict[str, Any]:
        """
        Adjusts prices by percentage (+10 for +10%, -5 for -5% discount).
        Respects BASE_PRICE as the absolute minimum threshold.
        """
        with _lock:
            products = self._read_inventory()
            multiplier = 1.0 + (float(percentage) / 100.0)
            updated_count = 0
            cat_clean = category.lower().strip() if category and category.lower() != "all" else None

            for p in products:
                if not cat_clean or cat_clean in p.get("PRODUCT_TYPE", "").lower():
                    current_price = p.get("PRICE", 10.0)
                    base_price = p.get("BASE_PRICE", 1.0)
                    new_price = max(base_price, round(current_price * multiplier, 2))
                    p["PRICE"] = new_price
                    updated_count += 1

            self._write_inventory(products)

            action = "increased" if percentage >= 0 else "discounted"
            return {
                "success": True,
                "message": f"Successfully {action} prices by {abs(percentage)}% across {updated_count} products (BASE_PRICE floor respected).",
                "updated_count": updated_count,
                "percentage": percentage
            }

    def update_product_ai_summary(self, product_id: str, ai_summary: str, rating: Optional[float] = None) -> Dict[str, Any]:
        """Updates product with AI-generated review summary and optional recalculated rating."""
        with _lock:
            products = self._read_inventory()
            target = None
            for p in products:
                if p.get("id") == product_id:
                    p["AI_REVIEW_SUMMARY"] = ai_summary
                    if rating is not None:
                        p["RATING"] = round(float(rating), 1)
                    target = p
                    break
            if not target:
                return {"success": False, "error": f"Product '{product_id}' not found."}

            self._write_inventory(products)

            return {
                "success": True,
                "message": f"AI review summary updated for '{target['PRODUCT_NAME']}'.",
                "product": target
            }

    def get_low_stock_products(self, threshold: int = 5) -> List[Dict[str, Any]]:
        """Returns all products with stock at or below the threshold."""
        products = self._read_inventory()
        return [p for p in products if p.get("STOCK_REMAINING", 0) <= threshold]

    @serialized
    def reset_to_zero_stock(self) -> Dict[str, Any]:
        """Sets all product inventory stock to 0."""
        with _lock:
            products = self._read_inventory()
            for p in products:
                p["STOCK_REMAINING"] = 0
            self._write_inventory(products)
            return {"success": True, "count": len(products), "message": "All products reset to 0 stock."}

# Global singleton
inventory_manager = InventoryManager()

