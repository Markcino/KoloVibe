"""Finance policy values, read from the reviewed policy file only (settings.FINANCE_POLICY).

DEC-P2-05 approves USD and LRD for the sandbox; the list and each minor-unit exponent still come from the file, so
the code holds no currency. A missing or malformed value refuses ledger set-up. Every financial parameter that is not
approved (rounding, tax, FX, reserve) has no reader at all, so nothing can use it by accident.
"""
import re

from django.conf import settings

CODE = re.compile(r"[A-Z]{3}")


class PolicyUnavailable(RuntimeError):
    pass


def currencies():
    """{code: minor_exponent} from the policy file's `currencies` object."""
    raw = settings.FINANCE_POLICY.get("currencies")
    if not isinstance(raw, dict) or not 1 <= len(raw) <= 20:
        raise PolicyUnavailable("currencies")
    for code, exponent in raw.items():
        if not CODE.fullmatch(code) or type(exponent) is not int or not 0 <= exponent <= 4:
            raise PolicyUnavailable("currencies")
    return dict(raw)


SIDES = ("debit", "credit")


def template(name):
    """The reviewed posting template for one business event (`business_event_templates[name]`), or unavailable.

    A template names the sandbox book, the journal kind and template label, and its lines: each line names an
    account code, a side and which of the event's amounts it posts. The chart and the mapping are accounting
    decisions (DR-FIN-04, DR-FIN-11, DR-FIN-12): nothing here supplies one.
    """
    raw = settings.FINANCE_POLICY.get("business_event_templates")
    if not isinstance(raw, dict) or name not in raw:
        raise PolicyUnavailable("business_event_templates")
    entry = raw[name]
    if (not isinstance(entry, dict) or set(entry) != {"book", "kind", "template", "lines"}
            or not all(isinstance(entry[k], str) and 1 <= len(entry[k]) <= limit
                       for k, limit in (("book", 80), ("kind", 40), ("template", 40)))
            or not isinstance(entry["lines"], list) or not 2 <= len(entry["lines"]) <= 20):
        raise PolicyUnavailable("business_event_templates")
    for line in entry["lines"]:
        if (not isinstance(line, dict) or set(line) != {"account", "side", "amount"}
                or not isinstance(line["account"], str) or not 1 <= len(line["account"]) <= 16
                or line["side"] not in SIDES or not isinstance(line["amount"], str)):
            raise PolicyUnavailable("business_event_templates")
    return entry


FEE_BEARERS = ("buyer", "organizer")
FEE_ROUNDING = ("half_up", "half_even", "down")


def ticket_fee_policy(policy_id):
    """The reviewed ticket fee policy an order cites (DR-EV-21), by id, from `ticket_fee_policies`.

    Finance resolves the fee itself (DEC-P2-24: Finance is the monetary authority) from the same reviewed policy the
    order was priced under: `{percent_bps, fixed_minor: {currency: minor}, bearer, rounding}`. Nothing is defaulted.
    """
    raw = settings.FINANCE_POLICY.get("ticket_fee_policies")
    if not isinstance(raw, dict) or not isinstance(policy_id, str) or policy_id not in raw:
        raise PolicyUnavailable("ticket_fee_policies")
    entry = raw[policy_id]
    if (not isinstance(entry, dict) or set(entry) != {"percent_bps", "fixed_minor", "bearer", "rounding"}
            or type(entry["percent_bps"]) is not int or not 0 <= entry["percent_bps"] <= 10000
            or entry["bearer"] not in FEE_BEARERS or entry["rounding"] not in FEE_ROUNDING
            or not isinstance(entry["fixed_minor"], dict) or len(entry["fixed_minor"]) > 20
            or not all(isinstance(code, str) and CODE.fullmatch(code) and type(amount) is int and 0 <= amount <= 10 ** 9
                       for code, amount in entry["fixed_minor"].items())):
        raise PolicyUnavailable("ticket_fee_policies")
    return dict(entry)


REASON_CODE = re.compile(r"[a-z][a-z0-9_]{0,79}")


def refund_reason_codes():
    """The refund reason codes Finance accepts from Events (`refund_reason_codes`), or unavailable.

    The owner's vocabulary is pending (owner decision P4, issue 319): until the policy file
    lists it, every refund request is refused with 503 and nothing is written."""
    raw = settings.FINANCE_POLICY.get("refund_reason_codes")
    if (not isinstance(raw, list) or not 1 <= len(raw) <= 200 or len(set(raw)) != len(raw)
            or not all(isinstance(code, str) and REASON_CODE.fullmatch(code) for code in raw)):
        raise PolicyUnavailable("refund_reason_codes")
    return frozenset(raw)
