"""The refund policy as one small pure function. Code, not a model, decides what is in policy."""
from __future__ import annotations

from datetime import date


def refund_problems(order: dict | None, amount: float, policy: dict, customer: str) -> list[str]:
    """Why this refund is NOT in policy. An empty list means it is in policy (a person must still approve it)."""
    if not order or "error" in order:
        return ["order not found"]
    if str(order.get("customer_email", "")).strip().lower() != customer:
        return ["order belongs to another customer"]
    problems = []
    if order.get("status") != "delivered":
        problems.append(f"order is not delivered (status: {order.get('status')})")
    else:
        problems += _window_problem(order, policy)
    if not amount > 0:
        problems.append("refund amount must be more than 0")
    if amount > float(order["amount_paid"]) + 1e-9:
        problems.append("amount is more than was paid")
    if amount > float(policy["manager_limit"]) + 1e-9:
        problems.append("amount is above the manager limit")
    return problems


def _window_problem(order: dict, policy: dict) -> list[str]:
    try:
        age = (date.fromisoformat(policy["today"]) - date.fromisoformat(order["delivered_date"])).days
    except (TypeError, ValueError, KeyError):
        return ["delivery date is missing"]
    if age < 0 or age > int(policy["refund_days"]):
        return [f"delivered {age} days ago; the window is {policy['refund_days']} days"]
    return []
