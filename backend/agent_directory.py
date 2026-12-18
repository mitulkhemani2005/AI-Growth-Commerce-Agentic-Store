"""Stable fleet identities shared by the store and Agent Office."""

AGENTS = {
    "dispatcher": ("Dispatcher Agent", "Dispatches confirmed orders and assigns tracking."),
    "inventory_manager": ("Inventory Manager", "Restocks each product based on demand and available stock."),
    "finance_manager": ("Finance Manager", "Handles refunds, reconciles payments, and monitors treasury."),
    "price_manager": ("Price Manager", "Adjusts each item's price using demand and stock while enforcing the cost floor."),
    "order_manager": ("Order Manager", "Manages the order lifecycle and flags fulfillment delays."),
    "review_manager": ("Review and Feedback", "Analyzes customer feedback and flags product quality issues."),
    "ceo": ("CEO", "Reviews specialist performance and coordinates corrective work."),
}

LEGACY_NAMES = {
    "Inventory Manager Agent": "Inventory Manager",
    "Finance Manager Agent": "Finance Manager",
    "Price Manager Agent": "Price Manager",
    "Order Management Agent": "Order Manager",
    "Order Manager Agent": "Order Manager",
    "Review and Feedback Manager": "Review and Feedback",
    "Review & Feedback Agent": "Review and Feedback",
    "Review Feedback Agent": "Review and Feedback",
    "Review Manager": "Review and Feedback",
    "CEO Agent": "CEO",
}

_NAMES = {key: name for key, (name, _) in AGENTS.items()}
_NAMES.update({name.casefold(): name for name in _NAMES.values()})
_NAMES.update({name.casefold(): label for name, label in LEGACY_NAMES.items()})
_DOCUMENTS = {
    "agent_logs", "agent_messages", "agent_tasks", "agent_conversations", "agent_salaries",
    "agent_memory", "agent_rl", "agent_alerts", "agents_office", "treasury", "orders",
}
_KEYED_BY_AGENT = {"agent_conversations", "agent_salaries", "agent_memory", "agent_rl"}


def agent_name(value):
    """Accept historical display names and stable slugs at service boundaries."""
    if not isinstance(value, str):
        return value
    return _NAMES.get(value.strip().casefold(), value)


def normalize_records(document, data):
    if document not in _DOCUMENTS:
        return data

    def visit(value, field=None):
        if isinstance(value, list):
            return [visit(item, field) for item in value]
        if isinstance(value, dict):
            return {key: visit(item, key) for key, item in value.items()}
        if field in {"agent", "agent_name", "from", "to", "assigned_to", "claimed_by", "created_by",
                     "actor", "read_by", "source_agent", "target_agent", "display_name", "speaker"}:
            return agent_name(value)
        return value

    if document in _KEYED_BY_AGENT and isinstance(data, dict):
        return {agent_name(key): visit(value) for key, value in data.items()}
    return visit(data)
