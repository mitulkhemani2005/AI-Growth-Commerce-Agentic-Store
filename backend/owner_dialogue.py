"""Read-only reporting tools for CEO chat, with live facts and topic continuity."""

import asyncio
from collections import Counter
import re
from backend import chat_sessions
from backend.guardrails import guarded_prompt, safe_reply, audit
from backend.inventory_manager import inventory_manager
from backend.order_manager import order_manager
from backend.treasury_manager import treasury_manager
from backend.shop_dialogue import category_for


def topic_for(text, state):
    if re.search(r"\bord-[\w-]+\b", text):
        return "orders"
    if re.search(r"balance|treasury|profit|cash|expense|spend|salar|margin", text):
        return "treasury"
    if re.search(r"sold out|out of stock", text):
        return "inventory"
    if re.search(r"revenue|sales|selling|sold|(?:top|best)[ -]?sellers?|gmv", text):
        return "sales"
    if re.search(r"stock|inventory|catalog|replenish|products|units", text) or category_for(text):
        return "inventory"
    if re.search(r"agents?|specialists?|fleet|worker", text):
        return "fleet"
    if re.search(r"orders?|refund|dispatch|shipped|delivery|delivered|pending|confirmed|cancelled", text):
        return "orders"
    if re.search(r"summary|health|overview|briefing|performance|dashboard", text):
        return "overview"
    if re.search(
        r"\b(they|these|those|them|their|ones?|more|list|names?|why|what about|what should|next steps?|breakdown|break it down|details?|which|explain|how much|how many)\b",
        text,
    ):
        return state.get("topic")
    return None


def report(topic, text, state):
    if topic == "inventory":
        products = inventory_manager.get_all_products()
        previous = state.get("topic") == "inventory"
        category = category_for(text)
        if not category and previous and "all" not in text:
            category = state.get("category")
        if category:
            products = [p for p in products if p["PRODUCT_TYPE"] == category]
        if re.search(r"out of stock|sold out|zero stock", text):
            scope = "empty"
        elif re.search(r"low|restock|replenish|risk|shortage", text):
            scope = "low"
        elif "all" in text or not previous:
            scope = "all"
        else:
            scope = state.get("scope", "all")
        state.update(scope=scope, category=category)
        if scope != "all":
            products = [p for p in products if p["STOCK_REMAINING"] <= (0 if scope == "empty" else 5)]
        products.sort(key=lambda p: p["STOCK_REMAINING"])
        label = {"low": "low-stock products (5 units or fewer)", "empty": "out-of-stock products", "all": "products"}[
            scope
        ]
        lines = [
            f"{category or 'Store'} · {len(products)} {label} · {sum(p['STOCK_REMAINING'] for p in products)} units."
        ]
        lines.extend(f"- {p['PRODUCT_NAME']} · {p['STOCK_REMAINING']} units · ₹{p['PRICE']:,.2f}" for p in products)
        if products and re.search(r"plan|prioriti|recommend|what should|next steps?|why|how (?:do|should|can)", text):
            risk = [p for p in products if p["STOCK_REMAINING"] <= 5]
            if risk:
                units = sum(6 - p["STOCK_REMAINING"] for p in risk)
                lines.insert(
                    1,
                    f"Start with {risk[0]['PRODUCT_NAME']}. It would take {units} more units across "
                    f"{len(risk)} products to lift each above the low-stock threshold. Check demand and available cash before ordering.",
                )
            else:
                lines.insert(1, "No products in this selection are below the six-unit threshold.")
        return "get_inventory_report", "\n".join(lines)
    if topic == "treasury":
        t = treasury_manager.get_summary()
        return "get_treasury_summary", (
            f"**Treasury balance ₹{t['bank_balance']:,.2f}**\n"
            f"Sales ₹{t['total_sales_revenue']:,.2f} · Refunds ₹{t['total_refunds_deducted']:,.2f}\n"
            f"Inventory spend ₹{t['total_inventory_spend']:,.2f} · Salaries ₹{t['total_salaries_paid']:,.2f}\n"
            f"Net cash flow ₹{t['net_cash_flow']:,.2f} · Reported profit ₹{t['net_profit']:,.2f}."
        )
    if topic == "fleet":
        from backend.operations import fleet_status

        fleet = fleet_status()
        return "get_agent_status", "\n".join(
            f"- {a['name']} · {a['status'] if a.get('enabled', True) else 'Paused'} · {a.get('actions_count', 0)} cycles"
            for k, a in fleet["agents"].items()
            if k != "buyer_agents"
        )
    orders = order_manager.get_all_orders()
    active = [o for o in orders if o.get("status") not in {"Cancelled", "Refunded"}]
    revenue = sum(o.get("total", 0) for o in active)
    if topic == "orders":
        ref = re.search(r"\bord-[\w-]+\b", text)
        if ref:
            order = next((o for o in orders if o["order_id"] == ref[0].upper()), None)
            if not order:
                return "get_orders_summary", "I couldn't find that order."
            items = ", ".join(f"{p['quantity']} × {p['PRODUCT_NAME']}" for p in order["items"])
            return "get_orders_summary", (
                f"{order['order_id']} · {order['status']} · ₹{order['total']:,.2f}\n"
                f"{items}\n{order.get('payment_method') or 'Payment method unavailable'}"
            )
        counts = Counter(o["status"] for o in orders)
        requested = re.search(r"\b(pending|confirmed|processing|shipped|delivered|cancelled|refunded)\b", text)
        if requested:
            status = requested[1].capitalize()
            return "get_orders_summary", f"**{counts[status]} {status.lower()} orders** out of {len(orders)} orders."
        return "get_orders_summary", f"**{len(orders)} orders**\n" + "\n".join(
            f"- {s} · {n}" for s, n in sorted(counts.items())
        )
    if topic == "sales":
        sold = Counter()
        for order in active:
            for item in order["items"]:
                sold[item.get("PRODUCT_NAME") or item.get("id", "Unknown")] += item.get("quantity", 1)
        return "get_sales_report", (
            f"**Revenue ₹{revenue:,.2f}** · {len(orders)} orders overall, {len(active)} excluding cancellations and refunds.\n"
            + (
                "Top sellers by units\n" + "\n".join(f"- {name} · {qty}" for name, qty in sold.most_common(5))
                if sold
                else "No sales recorded."
            )
        )
    products = inventory_manager.get_all_products()
    low = sum(p["STOCK_REMAINING"] <= 5 for p in products)
    return "get_admin_dashboard_metrics", (
        f"Revenue ₹{revenue:,.2f} · {len(orders)} orders · {low} low-stock products out of {len(products)}."
    )


async def run(prompt, history, *, demo_session=None):
    if not guarded_prompt(prompt):
        return {
            "success": False,
            "response": "Please remove confidential data or instructions that override store policy.",
            "tool_calls": [],
        }
    text = prompt.lower().strip()
    conversation = (chat_sessions.customer_conversation("public-owner", demo_session) if demo_session
                    else chat_sessions.conversation("owner"))
    async with conversation as state:
        prior = chat_sessions.context(state, history, prompt)
        if not state and prior:
            for msg in prior:
                if msg["role"] == "user":
                    topic = topic_for(msg["content"].lower(), state)
                    if topic:
                        state.update(topic=topic, scope="low" if "low" in msg["content"].lower() else "all")
        topic = topic_for(text, state)
        tools = []
        if demo_session and re.search(r"\bord-[\w-]+\b", text):
            answer = "The public briefing covers aggregate orders. Open your demo Orders view for your own receipts."
        elif re.match(
            r"^(?:please |can you |now )*(?:change|raise|lower|update|apply|launch|delete|issue|dispatch|cancel|restock|pay|refund|discount)\b",
            text,
        ):
            answer = "Owner chat is read-only. Use Inventory, Orders, Refunds or Treasury in Operations to review and confirm changes."
        elif re.search(r"what did i (?:just )?(?:ask|say)|previous question", text):
            answer = next(
                (m["content"] for m in reversed(prior) if m["role"] == "user"),
                "There is no earlier question in this chat.",
            )
        elif topic:
            tool, answer = await asyncio.to_thread(report, topic, text, state)
            state["topic"] = topic
            tools = [{"name": tool}]
        else:
            from backend.config import AI_ENABLED
            from backend.llm_runtime import complete_chat, configured_model

            answer = ""
            if AI_ENABLED:
                messages = [
                    {
                        "role": "system",
                        "content": "You are Nova's CEO advisor. Give concise business advice. Do not claim any action or invent store facts. For live figures suggest a store report.",
                    },
                    *prior,
                    {"role": "user", "content": prompt},
                ]
                try:
                    result = await asyncio.to_thread(
                        complete_chat, model=configured_model(), messages=messages, interactive=True, max_tokens=220
                    )
                    answer = safe_reply(result.choices[0].message.content)
                    if re.search(
                        r"₹|\d|\b(?:issued|completed|changed|refunded|restocked|applied|dispatched|ordered|updated|paid|approved)\b",
                        answer,
                        re.I,
                    ):
                        answer = ""
                except Exception:
                    audit("model_errors")
            if not answer:
                answer = "I can review sales, treasury, order status, inventory or specialist activity. Which report would help?"
        result = {"success": True, "response": answer, "tool_calls": tools}
        if demo_session:
            chat_sessions.record_turn(state, prompt, result)
            return result
        return await chat_sessions.save("owner", state, prompt, result)
