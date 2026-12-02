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
