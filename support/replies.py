"""Everything the customer reads. Replies are written from our own templates and from tool data about the
customer's OWN order only: never from order notes, and never from another customer's order."""
from __future__ import annotations


def money(amount: float) -> str:
    return f"₹{amount:,.2f}".replace(".00", "")


def handed_off(ticket: str | None, why_for_customer: str) -> str:
    ref = f" (ticket {ticket})" if ticket else ""
    return (f"{why_for_customer} I've passed this to a member of our team{ref}, and a person will follow up with "
            f"you. Thank you for your patience.")


def tracking(info: dict) -> str:
    status = str(info["status"]).replace("_", " ")
    parts = [f"Order {info['order_id']} is {status}."]
    if info.get("courier"):
        parts.append(f"Courier: {info['courier']}.")
    if info.get("delivered_date"):
        parts.append(f"It was delivered on {info['delivered_date']}.")
    elif info.get("eta"):
        parts.append(f"Expected delivery: {info['eta']}.")
    last = (info.get("tracking") or [None])[-1]
    if last:
        parts.append(f"Latest update: {last['event']} ({last['date']}).")
    return " ".join(parts)


def refund_done(order_id: str, amount: float, refund_id: str) -> str:
    return (f"Your refund of {money(amount)} for order {order_id} has been approved by our team and processed "
            f"(reference {refund_id}).")


def refund_declined(order_id: str, amount: float) -> str:
    return (f"I'm sorry: our team reviewed the {money(amount)} refund for order {order_id} and did not approve it, "
            f"so no money has been refunded.")
