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
