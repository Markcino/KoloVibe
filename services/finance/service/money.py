"""Exact money representation (FIN accounting design section 2; INV-05).

Amounts travel as decimal strings and are stored as integer minor units. There is no rounding here: the rounding
mode is an unapproved policy parameter, so an amount with more fractional digits than its currency allows is
refused rather than rounded. Floats, ints posing as amounts, exponents and signs are refused.
"""
import re
from decimal import Context, Decimal, InvalidOperation

MAX_MINOR = 2**63 - 1
AMOUNT = re.compile(r"(0|[1-9][0-9]{0,17})(\.([0-9]{1,4}))?")
CONTEXT = Context(prec=38, traps=[InvalidOperation])  # every other trap stays on by default as well


class MoneyError(ValueError):
    pass


def to_minor(text, exponent):
    """'12.34' with exponent 2 -> 1234. Strictly positive; at most `exponent` fractional digits."""
    if not isinstance(text, str) or not AMOUNT.fullmatch(text):
        raise MoneyError("amount must be a plain positive decimal string")
    fraction = AMOUNT.fullmatch(text).group(3) or ""
    if len(fraction) > exponent:
        raise MoneyError("amount has more fractional digits than the currency allows")
    value = CONTEXT.multiply(Decimal(text), Decimal(10) ** exponent)
    minor = int(value)
    if minor != value or not 0 < minor <= MAX_MINOR:
        raise MoneyError("amount out of range")
    return minor


def from_minor(minor, exponent):
    """1234 with exponent 2 -> '12.34'. The inverse of to_minor for positive amounts."""
    if type(minor) is not int or not 0 < minor <= MAX_MINOR:
        raise MoneyError("minor amount out of range")
    if exponent == 0:
        return str(minor)
    whole, fraction = divmod(minor, 10**exponent)
    return f"{whole}.{fraction:0{exponent}d}"
