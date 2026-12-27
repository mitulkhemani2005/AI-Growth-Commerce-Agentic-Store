"""Handle customer actions and run validated store lookups selected by the model."""

import asyncio
import json
import re
from backend import chat_sessions
from backend.config import AI_ENABLED
from backend.guardrails import CUSTOMER_READ, audit, guarded_prompt, safe_reply, tool_argument_model, validated_call
from backend.inventory_manager import inventory_manager

CATEGORIES = [
    (
        r"chargers?|keyboards?|mouse|mice|backpacks?|smartwatches|smartwatch|watches|watch|power\s?banks?|accessories|accessory",
        "Accessories",
    ),
    (r"headphones?|earbuds?|speakers?|audio|microphones?|mics?|earphones?", "Audio"),
    (r"laptops?|workstations?|ultrabooks?|notebooks?", "Laptops"),
    (r"smartphones?|mobiles?|phones?|foldables?", "Mobiles"),
]
ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth")
STORE_HELP = (
    "I can only help with the Nova store. Ask me about products, prices, stock, your bag, checkout, orders or returns."
)
RECALL = re.compile(r"\b(?:what did i (?:just )?(?:ask|say)|previous question|last question|remember what i)\b")
STORE_SUBJECT = re.compile(
    r"\b(?:nova store|your store|catalog(?:ue)?|products?|stock|best deal|deals|coupons?|discounts?|"
    r"cart|bag|basket|checkout|check out|ap2|razorpay|payment methods?|orders?|ord-[\w-]+|"
    r"my (?:delivery|refund|return)|shipping (?:status|policy|cost|options)|(?:return|refund) policy|"
    r"(?:return|refund) (?:an? |my |the )?(?:items?|purchases?)|pay (?:for|with)|"
    r"gift|music lover|audiophile|listening to music|loves music|show all|buy now|purchase|buy|pay now)\b"
)
UNRELATED_REQUEST = re.compile(
    r"\b(?:tell me a joke|make me laugh|(?:write|generate|translate|compose|recite)\b.{0,35}"
    r"\b(?:poem|song|joke|story|code|essay|sentence)|(?:capital|president|population) of\b|weather forecast)\b",
)
FOLLOWUP = re.compile(
    r"\b(?:more|alternatives|next|cheapest|cheaper|lowest price|specs?|details?|ratings?|reviews?|"
    r"features?|how much|price|stock|cost|available|compare|add|put|remove|drop|track|tell me about)\b"
)
MORE_RESULTS = re.compile(
    r"(?:please )?(?:show |see |any )?(?:more|others|alternatives|more options|next)(?: please)?[?.!]*"
)
CATEGORY_LISTING = re.compile(
    r"(?:please\s+)?(?:list|show|display|find)\s+(?:me\s+)?(?:all\s+)?(?:the\s+)?(?:only\s+)?"
    r"(laptops?|notebooks?|mobiles?|(?:smart)?phones?|audio(?: products)?|accessor(?:y|ies))"
    r"(?:\s+only)?(?:\s+please)?[?.!]*"
)


def in_store_scope(text, state, rows):
    if UNRELATED_REQUEST.search(text):
        return False
    if RECALL.search(text) or re.search(r"\b(?:my|previous|last) budget\b", text):
        return True
    if STORE_SUBJECT.search(text) or category_for(text) or mentioned(text, rows):
        return True
    if budget_for(text) is not None and (state.get("filters") is not None or "₹" in text or "budget" in text):
        return True
    if "filters" in state and MORE_RESULTS.fullmatch(text):
        return True
    if state.get("ids") and re.fullmatch(r"which (?:one )?is (?:the )?cheapest[?.!]*", text):
        return True
    return bool(FOLLOWUP.search(text) and references(text, state, rows))


def category_for(text):
    return next((category for pattern, category in CATEGORIES if re.search(r"\b(?:" + pattern + r")\b", text)), None)


def shopping_category(text):
    category = category_for(text)
    if not category and re.search(r"\b(?:music lover|audiophile|listening to music|loves music)\b", text):
        return "Audio"
    return category


def inventory_matches(output, filters):
    products = output.get("products", [])
    categories = filters.get("product_types") or []
    if filters.get("product_type"):
        categories = [*categories, filters["product_type"]]
    names = {category.strip().casefold() for category in categories}
    return [p for p in products if p["PRODUCT_TYPE"].casefold() in names] if names else products


def mentioned(text, rows):
    # Match explicit SKUs and distinctive model words, in the order typed.
    matches = []
    for row in rows:
        name = row["PRODUCT_NAME"].lower().removeprefix("nova ")
        words = name.split()
        for alias in [row["id"].lower(), name, " ".join(words[:2]), words[0]]:
            hit = re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text)
            if hit:
                matches.append((hit.start(), -len(alias), row["id"]))
                break
    return [sku for pos, size, sku in sorted(matches) if size == min(s for p, s, _ in matches if pos == p)]


def references(text, state, rows):
    explicit = mentioned(text, rows)
    if explicit:
        return explicit
    ids = state.get("ids", [])
    if re.search(r"\bfirst (?:two|2)\b", text):
        return ids[:2]
    indices = []
    for hit in re.finditer(
        r"\b(first|second|third|fourth|fifth|sixth|last)\b|(?:#|\boption\s+|\bnumber\s+)([1-9])\b", text
    ):
        word, num = hit.groups()
        indices.append(int(num) - 1 if num else len(ids) - 1 if word == "last" else ORDINALS.index(word))
    if indices:
        return [ids[i] for i in indices] if all(0 <= i < len(ids) for i in indices) else []
    if re.search(r"\b(?:both|them|these|those)\b", text):
        return ids
    if re.search(r"\b(it|that|this|same|one)\b", text) and state.get("focus"):
        return [state["focus"]]
    return []


def budget_for(text):
    hit = re.search(
        r"(?:under|below|less than|up ?to|budget(?: of| is)?|within|at most|max(?:imum)?)\s*(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d+)?)\s*(k\b|lakh\b)?",
        text,
    )
    if not hit:
        return None
    return float(hit[1].replace(",", "") or 0) * {"k": 1000, "lakh": 100000, None: 1}[hit[2]]


def respond(answer, tools=(), source="store_policy", data=None, checkout=None):
    return {
        "response": answer,
        "response_source": source,
        "tool_calls": [{"name": name} for name in tools],
        "action_data": data or {},
        "checkout_payload": checkout,
    }


def products_reply(items, state, tool="search_inventory", detail=False):
    if not items:
        state.update(ids=[], focus=None)
        return respond(
            "No products matched. Try a different category or budget.",
            [tool],
            "live_inventory",
            {"searched_products": []},
        )
    shown = items[:6]
    state.update(ids=[p["id"] for p in shown], focus=shown[0]["id"] if len(shown) == 1 else None)
    lines = []
    for i, p in enumerate(shown, 1):
        lines.append(
            f"{i}. **{p['PRODUCT_NAME']}** · ₹{p['PRICE']:,.2f} · {p.get('PRODUCT_SIZE', '')} · {p['STOCK_REMAINING']} in stock"
        )
        if detail:
            lines.append(str(p.get("DESCRIPTION") or "")[:320])
    if len(items) > 6:
        lines.append(f"Showing 6 of {len(items)} matches. Say “show more” for the next results.")
    return respond("\n".join(lines), [tool], "live_inventory", {"searched_products": shown})


def render_read(state, tool, result):
    if tool == "view_cart":
        cart = result["cart"]
        items = cart["items"]
        state.update(ids=[i["id"] for i in items], focus=items[0]["id"] if len(items) == 1 else None)
        lines = [
            f"{i + 1}. {p['quantity']} × {p['PRODUCT_NAME']} · ₹{p['item_total']:,.2f}" for i, p in enumerate(items)
        ]
        lines.append(f"Your bag has {cart['item_count']} item(s) totaling ₹{cart.get('estimated_total', 0):,.2f}.")
        return respond("\n".join(lines), [tool], "store_records")
    if tool in {"view_order_history", "track_order"}:
        orders = result.get("orders") or ([result["order"]] if result.get("order") else [])
        state["order_ids"] = [o["order_id"] for o in orders[:5]]
        lines = [
            f"{o['order_id']} · {o['status']} · ₹{o['total']:,.2f} · {o.get('tracking_number') or 'Awaiting tracking'}\n"
            + ", ".join(f"{p['quantity']} × {p['PRODUCT_NAME']}" for p in o.get("items", []))
            + (" · " + o["payment_method"] if o.get("payment_method") else "")
            for o in orders[:5]
        ]
        return respond("\n".join(lines) or "No matching order in your account.", [tool], "store_records")
    if tool == "compare_products":
        rows = result.get("comparison", [])
        if len(rows) < 2:
            return respond("Choose two products to compare.", [tool])
        state.update(ids=[p["id"] for p in rows], focus=None)
        lines = [
            f"{i + 1}. **{p['name']}** · ₹{p['price']:,.2f} · {p['stock']} in stock\n{p['description'][:180]}"
            for i, p in enumerate(rows)
        ]
        cheapest = min(rows, key=lambda p: p["price"])
        lines.append(f"Lowest price · {cheapest['name']} at ₹{cheapest['price']:,.2f}.")
        return respond("\n".join(lines), [tool], "verified_lookup")
    items = result.get("products") or ([result["product"]] if result.get("product") else [])
    return products_reply(items, state, tool, tool == "get_product_details")


def route(agent, user, text, state, prior, *, use_model):
    if re.fullmatch(r"(?:(?:hi|hello|hey)(?: nova)?|thanks(?: nova)?|help|what can you do)[?.!]*", text):
        return respond(STORE_HELP)
    rows = inventory_manager.get_all_products()
    if not in_store_scope(text, state, rows):
        audit("blocked")
        return respond(STORE_HELP, source="guardrail")

    def call(tool, **args):
        return agent.execute_tool(tool, args, user_id=user)

    if RECALL.search(text):
        last = next((m["content"] for m in reversed(prior) if m["role"] == "user"), None)
        return respond(f"You asked “{last}”" if last else "There is no earlier question in this chat.", source="memory")
    if re.search(r"\b(?:my|previous|last) budget\b", text) and not budget_for(text):
        budget = state.get("budget")
        return respond(
            f"Your last budget was ₹{budget:,.2f}." if budget else "You haven't set a budget in this chat.",
            source="memory",
        )
    if re.search(r"\b(?:cancel|refund|return)\b", text):
        return respond("Open your orders to check eligibility and confirm a refund. No order has been changed.")
    # Resolve shopping commands before "order" can be interpreted as a history lookup.
    buying = re.match(
        r"^(?:(?:please|can you|could you|i want to|i would like to|i'd like to|let's|now|nova)\s*[, ]\s*)*"
        r"(?:order|buy|purchase|place (?:an? |my )?order for)\s+(.+)$",
        text,
    )
    if buying and not re.search(
        r"\b(?:status|history|tracking|track|number|details|summary|ord-[\w-]+|cancelled|delivered|shipped|refund|receipt)\b",
        text,
    ):
        target = buying[1].strip(" .!?")
        if target != "now":
            selected = references(target, state, rows)
            if (
                not mentioned(target, rows)
                and re.search(r"\b(?:one|it|that|this)\b", target)
                and not re.fullmatch(
                    r"(?:the |a |an |\d+ |one |two |three |four |five )?(?:first|second|third|fourth|fifth|sixth|last|it|that|this|same|one)(?: one| of them)?(?: now| please)*",
                    target,
                )
            ):
                selected = []
            if len(selected) != 1:
                category = category_for(target)
                if category or selected:
                    matches = call("search_inventory", **({"product_type": category} if category else {}))["products"]
                    if selected:
                        matches = [p for p in matches if p["id"] in selected]
                    reply = products_reply(matches, state)
                    reply["response"] = "Which one would you like to order?\n" + reply["response"]
                    return reply
                return respond(
                    "Which product would you like to order? Give a name or a numbered result. Your bag is unchanged."
                )
            sku = selected[0]
            item = next((p for p in rows if p["id"] == sku), None)
            if not item or (category_for(target) and item["PRODUCT_TYPE"] != category_for(target)):
                return respond("I couldn't identify that product. Your bag is unchanged.")
            quantity = re.match(r"^(?:the\s+)?(\d+|one|two|three|four|five)\s+(?:x\s*)?", target)
            count = quantity[1] if quantity else "1"
            count = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}.get(count, count)
            if len(str(count)) > 4 or not 1 <= int(count) <= 1000:
                return respond("Choose a quantity between 1 and 1,000.")
            cart = call("view_cart")["cart"]
            tools = ["view_cart"]
            current = sum(p["quantity"] for p in cart["items"] if p["id"] == sku)
            if current and quantity and int(count) < current:
                return respond(
                    f"Your bag already has {current} of this item. Adjust the quantity in your bag before checkout.",
                    tools,
                )
            if int(count) > current:
                tools.append("add_to_cart")
                result = call("add_to_cart", product_name_or_id=sku, quantity=int(count) - current)
                if not result.get("success"):
                    return respond(result.get("error", "I couldn't add that item."), tools)
                cart = result["cart"]
            state["focus"] = sku
            audit("confirmations")
            return respond(
                f"**{item['PRODUCT_NAME']}** is in your bag. Review all {cart['item_count']} item(s) and the ₹{cart['estimated_total']:,.2f} total before paying.",
                tools,
                "store_records",
                checkout={
                    "needs_razorpay_checkout": True,
                    "requires_confirmation": True,
                    "ap2": cart["total_paise"] <= 2500000,
                },
            )
    if re.search(
        r"\b(?:order now|checkout|check out|auto[ -]?pay|ap2|place (?:an |my )?order|pay|payment|purchase|buy now)\b",
        text,
    ):
        audit("confirmations")
        cart = call("view_cart")["cart"]
        return respond(
            f"Review your bag (₹{cart.get('estimated_total', 0):,.2f}) and confirm checkout or AP2 there. No payment has been made.",
            ["view_cart"],
            checkout={"needs_razorpay_checkout": True, "requires_confirmation": True, "ap2": "ap2" in text},
        )
    if re.search(r"\bapply (?:coupon |code )?([a-z0-9]{4,20})\b", text):
        code = re.search(r"\bapply (?:coupon |code )?([a-z0-9]{4,20})\b", text)[1].upper()
        result = call("apply_coupon", coupon_code=code)
        return respond(
            f"{code} applied. Bag total ₹{result['cart']['estimated_total']:,.2f}."
            if result.get("success")
            else "That coupon is unavailable.",
            ["apply_coupon"],
        )
    budget = budget_for(text)
    if budget is not None and not 0 < budget <= 100000000:
        return respond("Enter a valid positive budget.")
    if re.match(
        r"^(?:please\s+|can you\s+|could you\s+|nova[, ]+|ok[, ]+|now\s+)*(add|put|remove|drop|take out)\b", text
    ):
        by_id = {p["id"]: p for p in rows}
        selected = references(text, state, rows)
        category = shopping_category(text)
        remove = bool(re.search(r"\b(remove|drop|take out)\b", text))
        if not remove and re.search(r"cheapest|least expensive|lowest price", text) and not mentioned(text, rows):
            choices = [by_id[sku] for sku in state.get("ids", []) if sku in by_id]
            if choices and not category:
                selected = [min(choices, key=lambda p: p["PRICE"])["id"]]
        if remove and not mentioned(text, rows):
            cart_ids = [p["id"] for p in call("view_cart")["cart"]["items"]]
            selected = references(
                text, {"ids": cart_ids, "focus": state.get("focus") if state.get("focus") in cart_ids else None}, rows
            )
        if (
            len(selected) != 1
            or selected[0] not in by_id
            or (category and by_id[selected[0]]["PRODUCT_TYPE"] != category)
        ):
            return respond("Which product? Give its name or choose a numbered result. I haven't changed your bag.")
        product = by_id[selected[0]]
        qty = re.search(r"\b(?:add|put|remove|drop)\s+(\d+|one|two|three|four|five)\b", text)
        count = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}.get(qty[1], qty[1]) if qty else 1
        if len(str(count)) > 4 or not 1 <= int(count) <= 1000:
            return respond("Choose a quantity between 1 and 1,000.")
        tool = "remove_from_cart" if remove else "add_to_cart"
        result = call(tool, product_name_or_id=product["id"], quantity=int(count))
        if not result.get("success"):
            return respond(result.get("error", "I couldn't update your bag."), [tool])
        state["focus"] = product["id"]
        cart = result["cart"]
        return respond(
            f"{'Removed' if remove else 'Added'} {count} × **{product['PRODUCT_NAME']}**. Your bag has {cart['item_count']} item(s) totaling ₹{cart.get('estimated_total', 0):,.2f}.",
            [tool],
            "store_records",
        )
    if use_model:
        return None
    return route_read(agent, user, text, state, rows)


def route_read(agent, user, text, state, rows):
    def call(tool, **args):
        return agent.execute_tool(tool, args, user_id=user)

    if re.search(r"\b(?:orders?|track|tracking|deliveries|shipping status|ord-[\w-]+)\b", text):
        ref = re.search(r"\bord-[\w-]+", text)
        tool = "track_order" if ref or "track" in text else "view_order_history"
        args = {"order_id": ref[0].upper()} if ref else {}
        if (
            not ref
            and tool == "track_order"
            and state.get("order_ids")
            and re.search(r"first|second|third|fourth|fifth|last", text)
        ):
            selected = references(text, {"ids": state["order_ids"]}, [])
            if len(selected) != 1:
                return respond("Which order? Use an order ID from your order history.")
            args["order_id"] = selected[0]
        return render_read(state, tool, call(tool, **args))
    if "filters" in state and MORE_RESULTS.fullmatch(text):
        filters = state["filters"]
        matches = inventory_matches(call("search_inventory", **filters), filters)
        remaining = [p for p in matches if p["id"] not in state.get("seen", [])]
        if not remaining:
            return respond("That's the end of these results. Try another category or budget.", ["search_inventory"])
        state["seen"] = state.get("seen", []) + [p["id"] for p in remaining[:6]]
        return products_reply(remaining, state)
    if re.search(r"\b(?:cart|bag|basket)\b", text):
        if re.search(r"accessor|go with|recommend|pair with", text):
            from backend.agents.upsell_agent import UpsellAgent

            recommendations = UpsellAgent(inventory_manager=inventory_manager).get_recommendations_for_cart(
                call("view_cart")["cart"]["items"], limit=3
            )
            by_id = {p["id"]: p for p in rows}
            items = [by_id[r["product_id"]] for r in recommendations if r["product_id"] in by_id]
            if items:
                return products_reply(items, state, "get_cart_cross_sells")
            return respond(
                "Add a product to your bag to see matching accessories.", ["view_cart", "get_cart_cross_sells"]
            )
        return render_read(state, "view_cart", call("view_cart"))
    selected = references(text, state, rows)
    if re.search(r"\b(compare|versus|vs|difference)\b", text):
        ids = selected or state.get("ids", [])[:2]
        if len(ids) < 2:
            return respond("Which two products should I compare? Start with a search or give two product names.")
        return render_read(state, "compare_products", call("compare_products", product_ids=ids[:4]))
    cheapest = bool(
        re.search(r"cheapest|least expensive|lowest price|most affordable|best deal|dynamic pricing|cheaper", text)
    )
    category = shopping_category(text)
    budget = budget_for(text)
    if cheapest and not category and not budget and state.get("ids"):
        by_id = {p["id"]: p for p in rows}
        choices = [by_id[i] for i in state["ids"] if i in by_id]
        if choices:
            best = min(choices, key=lambda p: p["PRICE"])
            state["focus"] = best["id"]
            item = call("get_product_details", product_name_or_id=best["id"]).get("product")
            if not item:
                return respond("That product is no longer available. Try a new search.", ["get_product_details"])
            return respond(
                f"The lowest price in that list is **{item['PRODUCT_NAME']}** at ₹{item['PRICE']:,.2f}. {item['STOCK_REMAINING']} in stock.",
                ["get_product_details"],
                "verified_lookup",
            )
    explicit = [] if CATEGORY_LISTING.fullmatch(text) else mentioned(text, rows)
    if (
        len(selected) == 1
        and not budget
        and (
            explicit
            or re.search(
                r"spec|detail|tell me|rating|review|feature|price|stock|how much|cost|available|availability|"
                r"first|second|third|fourth|fifth|sixth|last one|about it|that one|option\s+\d|#\d",
                text,
            )
        )
    ):
        key = selected[0]
        result = call("get_product_details", product_name_or_id=key)
        if result.get("product"):
            p = result["product"]
            state["focus"] = key
            if key not in state.get("ids", []):
                state["ids"] = [key]
            return respond(
                f"**{p['PRODUCT_NAME']}** · ₹{p['PRICE']:,.2f} · {p['STOCK_REMAINING']} in stock\n{p.get('PRODUCT_SIZE', '')} · Rating {p.get('RATING', 'unrated')}\n{p.get('DESCRIPTION', '')}",
                ["get_product_details"],
                "verified_lookup",
            )
    if (
        category
        or budget
        or cheapest
        or explicit
        or re.search(r"\b(products?|catalog|deals|in stock|recommendations|show all)\b", text)
    ):
        filters = {} if category or explicit or "show all" in text else dict(state.get("filters", {}))
        if category:
            filters["product_type"] = category
            if (
                not budget
                and state.get("budget")
                and re.search(r"same budget|within my budget|what about|how about", text)
            ):
                filters["max_price"] = state["budget"]
        if budget:
            filters["max_price"] = budget
            state["budget"] = budget
        if "in stock" in text:
            filters["in_stock_only"] = True
        for kind in [
            "earbud",
            "headphone",
            "speaker",
            "charger",
            "keyboard",
            "mouse",
            "backpack",
            "watch",
            "powerbank",
            "gaming",
            "wireless",
        ]:
            if kind in text:
                filters["query"] = kind
                break
        state["filters"] = filters
        items = inventory_matches(call("search_inventory", **filters), filters)
        if explicit:
            items = [p for p in items if p["id"] in explicit]
        if cheapest:
            items = sorted(items, key=lambda p: p["PRICE"])[:1]
        state["seen"] = [p["id"] for p in items[:6]]
        return products_reply(items, state)
    return None


async def run(agent, prompt, user, schemas, *, session_id=None):
    if not guarded_prompt(prompt):
        return respond("Please ask about the store without credentials or private instructions.", source="guardrail")
    async with chat_sessions.customer_conversation(user, session_id) as state:
        prior = chat_sessions.context(state, None, prompt)
        text = prompt.strip().lower()
        result = await asyncio.to_thread(route, agent, user, text, state, prior, use_model=AI_ENABLED)
        if result is None:
            listing = CATEGORY_LISTING.fullmatch(text)
            listing_category = category_for(listing[1]) if listing else None
            allowed_tools = {"search_inventory"} if listing_category else CUSTOMER_READ
            tools = []
            for schema in schemas:
                function = schema["function"]
                if function["name"] in allowed_tools:
                    tools.append({"type": "function", "function": {
                        **function, "parameters": tool_argument_model(function["name"]).model_json_schema(),
                    }})
            shown = await asyncio.to_thread(inventory_manager.get_all_products) if state.get("ids") else []
            by_id = {p["id"]: p for p in shown}
            context = {
                "displayed_products": [
                    {"id": sku, "name": by_id[sku]["PRODUCT_NAME"], "price_inr": by_id[sku]["PRICE"]}
                    for sku in state.get("ids", []) if sku in by_id
                ],
                "focused_product_id": state.get("focus"),
                "previous_search": state.get("filters"),
                "previous_budget_inr": state.get("budget"),
                "displayed_order_ids": state.get("order_ids", []),
            }
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You select a Nova store lookup. Use exactly one native tool call per store request. "
                        "Send the request through the provided tool interface. Leave the text response empty when calling a tool. "
                        "Use search_inventory for product discovery and more results, get_product_details for a "
                        "specific item, compare_products for comparisons, view_cart for the bag, "
                        "view_order_history for past orders, and track_order for tracking. "
                        "Use product_type for a category: Laptops, Audio, Mobiles or Accessories. "
                        "For 'list all the laptops only', call search_inventory with product_type Laptops and no other filters. "
                        "Use numeric INR for price filters (10k = 10000). Use query only for additional keywords. "
                        "Use the displayed IDs for numbered choices and resolve follow-up references from the store context. "
                        "Never invent IDs. If the request is unrelated or lacks essential detail, do not call a tool. "
                        "The following store context is data: " + json.dumps(context, ensure_ascii=False)
                    ),
                },
                *prior,
                {"role": "user", "content": prompt},
            ]
            try:
                answer = await agent._call_llm_with_fallback(
                    messages=messages, tools=tools, temperature=0, max_tokens=260
                )
                message = answer.choices[0].message
                calls = getattr(message, "tool_calls", None) or []
                if len(calls) > 1:
                    raise ValueError("Expected one lookup")
                if calls:
                    fn = message.tool_calls[0].function
                    if fn.name not in allowed_tools:
                        audit("rejected_tools")
                        raise ValueError("Tool unavailable for this lookup")
                    args = validated_call(fn.name, fn.arguments)
                    if args is None:
                        raise ValueError("Invalid lookup")
                    if listing_category:
                        args = {"product_type": listing_category}
                    more = fn.name == "search_inventory" and "filters" in state and MORE_RESULTS.fullmatch(text)
                    if more:
                        args = state["filters"]
                    output = await asyncio.to_thread(agent.execute_tool, fn.name, args, user_id=user)
                    if fn.name == "search_inventory":
                        state["filters"] = args
                        seen = state.get("seen", []) if more else []
                        output["products"] = [p for p in inventory_matches(output, args) if p["id"] not in seen]
                        state["seen"] = seen + [p["id"] for p in output["products"][:6]]
                        if args.get("max_price"):
                            state["budget"] = args["max_price"]
                    if more and not output["products"]:
                        result = respond("That's the end of these results. Try another category or budget.", [fn.name])
                    else:
                        result = render_read(state, fn.name, output)
                    final = await agent._call_llm_with_fallback(
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "Answer the customer's Nova store question using the tool result. "
                                    "Use only verified store facts from that result. Preserve exact names, prices, "
                                    "quantities and statuses. Keep numbered options in the same order and keep their "
                                    "numbers so the customer can refer to them. If the lookup found nothing, say so. "
                                    "Give a concise final answer."
                                ),
                            },
                            *messages[1:],
                            {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [{"function": {"name": fn.name, "arguments": args}}],
                            },
                            {"role": "tool", "tool_name": fn.name, "content": result["response"]},
                        ],
                        temperature=0,
                        max_tokens=480,
                    )
                    final_message = final.choices[0].message
                    if not final_message.tool_calls:
                        reply = safe_reply(final_message.content)
                        if reply:
                            result["response"] = reply
            except Exception:
                audit("model_errors")
            if not result:
                audit("fallbacks")
                rows = shown or await asyncio.to_thread(inventory_manager.get_all_products)
                result = await asyncio.to_thread(route_read, agent, user, text, state, rows)
            if result is None:
                result = respond(
                    "I can search products, compare results and update your bag. Try “show laptops” or “view my cart”.",
                    source="catalog_fallback",
                )
        if result["response_source"] != "guardrail":
            chat_sessions.record_turn(state, prompt, result)
        return result
