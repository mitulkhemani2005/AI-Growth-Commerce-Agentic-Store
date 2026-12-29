from backend.transactions import serialized
from backend.database import paise
import asyncio
from backend.config import DATA_DIR, data_file
import os
import threading
from typing import List, Dict, Any, Optional
from backend.inventory_manager import inventory_manager
from backend.async_store import AsyncJSONStore

USERS_FILE = data_file("users.json")
_lock = threading.RLock()


class CartManager:
    def __init__(self, file_path: str = USERS_FILE):
        self.file_path = file_path
        self.store = AsyncJSONStore(file_path, default_factory=list)

    def _read_users(self) -> List[Dict[str, Any]]:
        return self.store.get()

    def _write_users(self, users: List[Dict[str, Any]]) -> None:
        self.store.set(users)

    async def _read_users_async(self) -> List[Dict[str, Any]]:
        return await asyncio.to_thread(self._read_users, )

    async def _write_users_async(self, users: List[Dict[str, Any]]) -> None:
        return await asyncio.to_thread(self._write_users, users=users)

    @serialized
    def apply_coupon(self, user_id, code):
        offers = {"GROWTH10": 10, "TECH15": 15, "VIP20": 20, "NOVA5": 5}
        if code not in offers:
            return {"success": False, "error": "Unknown coupon."}
        users = self._read_users()
        user = next((u for u in users if u["user_id"] == user_id), None)
        if user is None:
            from backend import access
            if access.public_mode():
                return {"success": False, "error": "Add a demo product before applying a coupon."}
            user = {"user_id": user_id, "cart": []}
            users.append(user)
        user.update(coupon=code, coupon_percent=offers[code])
        self._write_users(users)
        return {"success": True, "coupon": code, "discount_percentage": offers[code], "cart": self.get_cart(user_id)}

    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        users = self._read_users()
        for u in users:
            if u.get("user_id") == user_id:
                return u
        return None

    @serialized
    def ensure_demo_profile(self, user_id, name, address):
        users = self._read_users()
        if any(user["user_id"] == user_id for user in users):
            return True
        if len(users) >= 5000:
            return False
        users.append({"user_id": user_id, "name": name, "email": "", "shipping_address": address,
                      "auto_pay_enabled": False, "cart": []})
        self._write_users(users)
        return True

    async def get_user_async(self, user_id: str) -> Optional[Dict[str, Any]]:
        return await asyncio.to_thread(self.get_user, user_id=user_id)

    def get_cart(self, user_id: str) -> Dict[str, Any]:
        user = self.get_user(user_id)
        if not user:
            return {"user_id": user_id, "items": [], "item_count": 0, "subtotal": 0.0}

        cart_items = user.get("cart", [])
        enriched_items = []
        subtotal = 0
        total_items = 0

        products = {p["id"]: p for p in inventory_manager.get_all_products()}
        for item in cart_items:
            prod = products.get(item["id"])
            if prod:
                qty = item.get("quantity", 1)
                price = prod.get("PRICE", 0.0)
                discount = int(user.get("coupon_percent", 0))
                if discount:
                    price = max(prod.get("BASE_PRICE", 0), (paise(price) * (100 - discount) + 50) // 100 / 100)
                item_total = paise(price) * qty / 100
                subtotal += paise(price) * qty
                total_items += qty
                enriched_items.append({
                    "id": prod["id"],
                    "PRODUCT_NAME": prod["PRODUCT_NAME"],
                    "PRODUCT_TYPE": prod["PRODUCT_TYPE"],
                    "PRODUCT_SIZE": item.get("size", prod["PRODUCT_SIZE"]),
                    "PRICE": price,
                    "STOCK_REMAINING": prod["STOCK_REMAINING"],
                    "IMAGE": prod.get("IMAGE", ""),
                    "quantity": qty,
                    "item_total": item_total
                })

        return {
            "user_id": user_id,
            "customer_name": user.get("name", "Valued Customer"),
            "items": enriched_items,
            "item_count": total_items,
            "currency": "INR",
            "subtotal": subtotal / 100, "total_paise": subtotal, "coupon": user.get("coupon"),
            "estimated_tax": 0.0,
            "estimated_total": subtotal / 100
        }

    async def get_cart_async(self, user_id: str) -> Dict[str, Any]:
        return await asyncio.to_thread(self.get_cart, user_id=user_id)

    @serialized
    def add_to_cart(self, user_id: str, product_identifier: str, quantity: int = 1, size: Optional[str] = None) -> Dict[str, Any]:
        """
        Adds a product to the user's cart by product ID or product name matching.
        """
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            return {"success": False, "error": "Quantity must be a positive integer."}
        products = inventory_manager.get_all_products()
        target_prod = None
        ident_clean = product_identifier.lower().strip()

        for p in products:
            if p["id"].lower() == ident_clean:
                target_prod = p
                break
        
        if not target_prod:
            for p in products:
                if ident_clean in p["PRODUCT_NAME"].lower():
                    if size and size.lower().strip() in p["PRODUCT_SIZE"].lower():
                        target_prod = p
                        break
                    elif not target_prod:
                        target_prod = p

        if not target_prod:
            return {"success": False, "error": f"Product '{product_identifier}' not found in catalog."}

        stock = target_prod.get("STOCK_REMAINING", 0)
        if stock <= 0:
            return {
                "success": False,
                "error": f"'{target_prod['PRODUCT_NAME']}' is currently out of stock."
            }

        from backend import access, public_demo
        if access.public_mode():
            current = self.get_cart(user_id)
            existing = sum(item["quantity"] for item in current["items"] if item["id"] == target_prod["id"])
            if existing + quantity > 5 or current["item_count"] + quantity > 20:
                return {"success": False, "error": "Demo bags are limited to 5 per product and 20 items total."}
            profile = next((key for key in public_demo.PROFILES if user_id.endswith("_" + key)), None)
            if not profile or not self.ensure_demo_profile(user_id, public_demo.PROFILES[profile], public_demo.ADDRESS):
                return {"success": False, "error": "The demo profile is unavailable. Please try again after maintenance."}

        users = self._read_users()
        user_idx = None
        for i, u in enumerate(users):
            if u.get("user_id") == user_id:
                user_idx = i
                break

        if user_idx is None:
            new_user = {
                "user_id": user_id,
                "name": "Guest User",
                "email": "",
                "shipping_address": "",
                "auto_pay_enabled": False,
                "cart": []
            }
            users.append(new_user)
            user_idx = len(users) - 1

        cart = users[user_idx].setdefault("cart", [])
        existing_quantity = sum(it.get("quantity", 0) for it in cart if it["id"] == target_prod["id"])
        if existing_quantity + quantity > stock:
            return {"success": False, "error": f"Insufficient stock. Available: {stock}."}
        chosen_size = size or target_prod["PRODUCT_SIZE"]

        found_in_cart = False
        for item in cart:
            if item["id"] == target_prod["id"]:
                item["quantity"] = item.get("quantity", 0) + quantity
                found_in_cart = True
                break

        if not found_in_cart:
            cart.append({
                "id": target_prod["id"],
                "quantity": quantity,
                "size": chosen_size
            })

        self._write_users(users)
        updated_cart = self.get_cart(user_id)
        return {
            "success": True,
            "message": f"Added {quantity}x '{target_prod['PRODUCT_NAME']}' (Size: {chosen_size}) to your cart.",
            "product": target_prod,
            "cart": updated_cart
        }

    async def add_to_cart_async(self, user_id: str, product_identifier: str, quantity: int = 1, size: Optional[str] = None) -> Dict[str, Any]:
        return await asyncio.to_thread(self.add_to_cart, user_id=user_id, product_identifier=product_identifier, quantity=quantity, size=size)

    @serialized
    def remove_from_cart(self, user_id: str, product_identifier: str, quantity: Optional[int] = None) -> Dict[str, Any]:
        """
        Removes a product or decreases quantity in the user's cart.
        """
        if quantity is not None and (isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0):
            return {"success": False, "error": "Quantity must be a positive integer."}
        users = self._read_users()
        user_obj = None
        for u in users:
            if u.get("user_id") == user_id:
                user_obj = u
                break

        if not user_obj or not user_obj.get("cart"):
            return {"success": False, "error": "Your shopping cart is currently empty."}

        cart = user_obj["cart"]
        ident_clean = product_identifier.lower().strip()

        target_item_idx = None
        target_prod = None

        for idx, item in enumerate(cart):
            item_id = str(item.get("id", "")).lower().strip()
            if item_id == ident_clean:
                target_item_idx = idx
                target_prod = inventory_manager.get_product_by_id(item["id"]) or {
                    "id": item["id"],
                    "PRODUCT_NAME": item.get("name", item.get("id", "Item"))
                }
                break
            prod = inventory_manager.get_product_by_id(item["id"])
            if prod and (prod["id"].lower() == ident_clean or ident_clean in prod["PRODUCT_NAME"].lower()):
                target_item_idx = idx
                target_prod = prod
                break

        if target_item_idx is None:
            return {"success": False, "error": f"Item '{product_identifier}' was not found in your cart."}

        item = cart[target_item_idx]
        current_qty = item.get("quantity", 1)

        if quantity is None or quantity >= current_qty:
            cart.pop(target_item_idx)
            msg = f"Removed '{target_prod['PRODUCT_NAME']}' from your cart."
        else:
            item["quantity"] = current_qty - quantity
            msg = f"Reduced '{target_prod['PRODUCT_NAME']}' quantity by {quantity} (Remaining: {item['quantity']})."

        self._write_users(users)
        updated_cart = self.get_cart(user_id)
        return {
            "success": True,
            "message": msg,
            "cart": updated_cart
        }

    async def remove_from_cart_async(self, user_id: str, product_identifier: str, quantity: Optional[int] = None) -> Dict[str, Any]:
        return await asyncio.to_thread(self.remove_from_cart, user_id=user_id, product_identifier=product_identifier, quantity=quantity)

    @serialized
    def batch_add_to_cart(self, user_id: str, items: List[Dict[str, Any]]) -> Dict[str, Any]:
        added = []
        errors = []
        for item in items:
            ident = item.get("product_name_or_id") or item.get("id") or item.get("PRODUCT_NAME")
            qty = item.get("quantity", 1)
            size = item.get("size") or item.get("PRODUCT_SIZE")
            if ident:
                res = self.add_to_cart(user_id=user_id, product_identifier=str(ident), quantity=int(qty), size=size)
                if res.get("success"):
                    added.append(res.get("product", {}).get("PRODUCT_NAME", ident))
                else:
                    errors.append(res.get("error", "Unknown error"))

        return {
            "success": len(added) > 0,
            "added_count": len(added),
            "added_items": added,
            "errors": errors,
            "cart": self.get_cart(user_id)
        }

    add_item_by_name = add_to_cart
    remove_item_by_name = remove_from_cart

    @serialized
    def clear_cart(self, user_id: str) -> Dict[str, Any]:
        users = self._read_users()
        for u in users:
            if u.get("user_id") == user_id:
                u["cart"] = []
                u.pop("coupon", None)
                u.pop("coupon_percent", None)
                break
        self._write_users(users)
        return {"success": True, "message": "Cart cleared."}

    async def clear_cart_async(self, user_id: str) -> Dict[str, Any]:
        return await asyncio.to_thread(self.clear_cart, user_id=user_id)

    @serialized
    def save_customer_payment_details(self, user_id: str, payment_details: Dict[str, Any]) -> Dict[str, Any]:
        users = self._read_users()
        user_obj = None
        for u in users:
            if u.get("user_id") == user_id:
                user_obj = u
                break

        if not user_obj:
            user_obj = {
                "user_id": user_id,
                "name": payment_details.get("card_holder_name", "Valued Customer"),
                "email": f"{user_id}@growthcommerce.ai",
                "shipping_address": "742 Evergreen Terrace, San Francisco, CA 94107",
                "cart": []
            }
            users.append(user_obj)

        user_obj["payment_details"] = payment_details
        self._write_users(users)
        return {
            "success": True,
            "message": "Customer payment details updated successfully.",
            "payment_details": payment_details
        }

    async def save_customer_payment_details_async(self, user_id: str, payment_details: Dict[str, Any]) -> Dict[str, Any]:
        return await asyncio.to_thread(self.save_customer_payment_details, user_id=user_id, payment_details=payment_details)

    def get_customer_payment_details(self, user_id: str) -> Optional[Dict[str, Any]]:
        user = self.get_user(user_id)
        if user and "payment_details" in user and user["payment_details"]:
            return user["payment_details"]
        return None

    async def get_customer_payment_details_async(self, user_id: str) -> Optional[Dict[str, Any]]:
        return await asyncio.to_thread(self.get_customer_payment_details, user_id=user_id)

    @serialized
    def save_ap2_payment_token(self, user_id: str, token_data: Dict[str, Any]) -> Dict[str, Any]:
        users = self._read_users()
        user_obj = None
        for u in users:
            if u.get("user_id") == user_id:
                user_obj = u
                break
        if not user_obj:
            user_obj = {
                "user_id": user_id,
                "name": "Valued Customer",
                "email": f"{user_id}@growthcommerce.ai",
                "shipping_address": "742 Evergreen Terrace, San Francisco, CA 94107",
                "cart": []
            }
            users.append(user_obj)
        user_obj["ap2_payment_token"] = token_data
        self._write_users(users)
        return {"success": True, "message": "AP2 payment token saved. Agent can now auto-pay.", "token_data": token_data}

    async def save_ap2_payment_token_async(self, user_id: str, token_data: Dict[str, Any]) -> Dict[str, Any]:
        return await asyncio.to_thread(self.save_ap2_payment_token, user_id=user_id, token_data=token_data)

    def get_ap2_payment_token(self, user_id: str) -> Optional[Dict[str, Any]]:
        user = self.get_user(user_id)
        if user and user.get("ap2_payment_token"):
            return user["ap2_payment_token"]
        return None

    async def get_ap2_payment_token_async(self, user_id: str) -> Optional[Dict[str, Any]]:
        return await asyncio.to_thread(self.get_ap2_payment_token, user_id=user_id)


cart_manager = CartManager()
