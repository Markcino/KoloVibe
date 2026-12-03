"""Ticket fee arithmetic (DR-EV-21) for Finance, the monetary authority (DEC-P2-24).

Events prices the order for the buyer; Finance recomputes the split from the cited reviewed fee policy and refuses a
payment whose total does not match. The formula shape (a percentage per line rounded in the policy's mode, plus a fixed
part once per order) mirrors services/events/service/orders.py and awaits DR-EV-21 confirmation.
"""
from . import policy


def _round(numerator, denominator, mode):
    whole, rest = divmod(numerator, denominator)
    if mode == "down" or rest == 0:
        return whole
    if 2 * rest > denominator or (2 * rest == denominator and (mode == "half_up" or whole % 2)):
        return whole + 1
    return whole


def split(lines, currency, policy_id):
    """{gross, organizer_payable, platform_fee} in minor units for [(unit price, quantity)], or None if the fee
    would exceed the price. Raises PolicyUnavailable when the cited policy or its currency is not configured."""
    entry = policy.ticket_fee_policy(policy_id)
    if currency not in entry["fixed_minor"]:
        raise policy.PolicyUnavailable("ticket_fee_policies")
    subtotal = sum(unit * quantity for unit, quantity in lines)
    fee = sum(_round(unit * quantity * entry["percent_bps"], 10000, entry["rounding"]) for unit, quantity in lines)
    fee += entry["fixed_minor"][currency]
    if entry["bearer"] == "buyer":
        return {"gross": subtotal + fee, "organizer_payable": subtotal, "platform_fee": fee}
    if fee > subtotal:
        return None
    return {"gross": subtotal, "organizer_payable": subtotal - fee, "platform_fee": fee}
