"""Finance policy values, read from the reviewed policy file only (settings.FINANCE_POLICY).

DEC-P2-05 approves USD and LRD for the sandbox; the list and each minor-unit exponent still come from the file, so
the code holds no currency. A missing or malformed value refuses ledger set-up. DEC-P2-27 O11 approves the sandbox
creator-pool values (`creator_pool_rules`). Every financial parameter that is not approved (tax, FX, reserve, net
revenue, payout minimums for LRD) has no reader at all, so nothing can use it by accident.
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

    DEC-P2-30 P4 sets the list (buyer request codes, dispute codes and the cancellation code); a missing or malformed
    list refuses every refund request with 503 and nothing is written."""
    raw = settings.FINANCE_POLICY.get("refund_reason_codes")
    if (not isinstance(raw, list) or not 1 <= len(raw) <= 200 or len(set(raw)) != len(raw)
            or not all(isinstance(code, str) and REASON_CODE.fullmatch(code) for code in raw)):
        raise PolicyUnavailable("refund_reason_codes")
    return frozenset(raw)


# DEC-P2-27 O11 (sandbox values; production values need the independent accountant's review, EA-01). The engine
# implements exactly one basis, and the shareable classes can never include ticket face value (an organizer liability).
CREATOR_POOL_KEYS = {"decision_reference", "rounding_mode", "allocation_basis", "shareable_source_classes",
                     "allocation_hold_days", "statements"}
CREATOR_POOL_ROUNDING = ("half_up", "half_even", "down")
CREATOR_POOL_BASES = ("finalized_qualified_views_per_creator",)
CREATOR_POOL_CLASSES = ("network_advertising", "direct_advertising", "sponsorship", "ticket_platform_fee", "other")
STATEMENT_CHANNELS = ("in_app_only",)


def creator_pool_rules():
    """The owner-approved creator-pool values from the file's `creator_pool` object, or unavailable.

    `{decision_reference, rounding_mode, allocation_basis, shareable_source_classes, allocation_hold_days,
    statements}`. Every key is required and nothing is defaulted; an approved sharing-policy version must agree with
    these values, or the engine refuses it (service/sharing_policy.py)."""
    raw = settings.FINANCE_POLICY.get("creator_pool")
    classes = raw.get("shareable_source_classes") if isinstance(raw, dict) else None
    if (not isinstance(raw, dict) or set(raw) != CREATOR_POOL_KEYS
            or not isinstance(raw["decision_reference"], str) or not 1 <= len(raw["decision_reference"]) <= 80
            or raw["rounding_mode"] not in CREATOR_POOL_ROUNDING
            or raw["allocation_basis"] not in CREATOR_POOL_BASES
            or not isinstance(classes, list) or not 1 <= len(classes) == len(set(classes))
            or not all(item in CREATOR_POOL_CLASSES for item in classes)
            or type(raw["allocation_hold_days"]) is not int or not 1 <= raw["allocation_hold_days"] <= 366
            or raw["statements"] not in STATEMENT_CHANNELS):
        raise PolicyUnavailable("creator_pool")
    return {**raw, "shareable_source_classes": list(classes)}


# DEC-P2-30 P6 (DR-FIN-05, DR-FIN-06, DR-FIN-07, DR-FIN-41): the Finance control matrix as written. The code implements
# these exact grants, two administrators per grant change and separate sandbox and live books; a file that says
# anything else is refused, because changing the control model needs a reviewed decision and code, not a file edit.
AUTHORITY_KEYS = {"decision_reference", "grants", "holders", "grant_change_administrators", "book_guard"}
AUTHORITY_GRANTS = ("fin_preparer", "fin_approver", "fin_releaser", "fin_reconciler", "fin_policy_author",
                    "fin_policy_approver", "fin_auditor", "fin_fraud")
AUTHORITY_HOLDERS = ("named_administrators_with_mfa_and_step_up",)
AUTHORITY_BOOK_GUARDS = ("sandbox_and_live_books_separate",)


def _reference(raw):
    return isinstance(raw.get("decision_reference"), str) and 1 <= len(raw["decision_reference"]) <= 80


def authority_rules():
    """`finance_authority`: `{decision_reference, grants, holders, grant_change_administrators, book_guard}`."""
    raw = settings.FINANCE_POLICY.get("finance_authority")
    if (not isinstance(raw, dict) or set(raw) != AUTHORITY_KEYS or not _reference(raw)
            or not isinstance(raw["grants"], list) or sorted(raw["grants"]) != sorted(AUTHORITY_GRANTS)
            or raw["holders"] not in AUTHORITY_HOLDERS
            or type(raw["grant_change_administrators"]) is not int or raw["grant_change_administrators"] != 2
            or raw["book_guard"] not in AUTHORITY_BOOK_GUARDS):
        raise PolicyUnavailable("finance_authority")
    return {**raw, "grants": list(raw["grants"])}


# DEC-P2-30 P7 (DR-FIN-13): calendar-month periods in UTC, closed once, `close_lag_days` after month end, by a
# preparer and then a different approver. The lag is configurable; the period type and the two roles are what the
# code implements.
PERIOD_KEYS = {"decision_reference", "period", "close_lag_days", "close_by"}
PERIOD_TYPES = ("calendar_month_utc",)
PERIOD_CLOSE_BY = ["fin_preparer", "fin_approver"]


def period_rules():
    """`finance_periods`: `{decision_reference, period, close_lag_days, close_by}`."""
    raw = settings.FINANCE_POLICY.get("finance_periods")
    if (not isinstance(raw, dict) or set(raw) != PERIOD_KEYS or not _reference(raw)
            or raw["period"] not in PERIOD_TYPES
            or type(raw["close_lag_days"]) is not int or not 0 <= raw["close_lag_days"] <= 366
            or raw["close_by"] != PERIOD_CLOSE_BY):
        raise PolicyUnavailable("finance_periods")
    return dict(raw)


# DEC-P2-30 P7 (DR-FIN-10, DR-FIN-16): the eligible creator. Every condition is required: dropping one needs a reviewed
# decision and code. The jurisdictions and the minimum age are configurable. No currency conversion exists.
ELIGIBILITY_KEYS = {"decision_reference", "conditions", "minimum_age_years", "jurisdictions", "currency_conversion"}
ELIGIBILITY_CONDITIONS = ("active", "not_restricted_or_suspended", "age_18_or_over", "verified_email",
                          "creator_agreement_accepted")
COUNTRY = re.compile(r"[A-Z]{2}")


def eligibility_rules():
    """`payee_eligibility`: `{decision_reference, conditions, minimum_age_years, jurisdictions, currency_conversion}`."""
    raw = settings.FINANCE_POLICY.get("payee_eligibility")
    jurisdictions = raw.get("jurisdictions") if isinstance(raw, dict) else None
    if (not isinstance(raw, dict) or set(raw) != ELIGIBILITY_KEYS or not _reference(raw)
            or not isinstance(raw["conditions"], list) or sorted(raw["conditions"]) != sorted(ELIGIBILITY_CONDITIONS)
            or type(raw["minimum_age_years"]) is not int or raw["minimum_age_years"] < 18
            or not isinstance(jurisdictions, list) or not 1 <= len(jurisdictions) == len(set(jurisdictions)) <= 50
            or not all(isinstance(code, str) and COUNTRY.fullmatch(code) for code in jurisdictions)
            or raw["currency_conversion"] != "none"):
        raise PolicyUnavailable("payee_eligibility")
    return {**raw, "conditions": list(raw["conditions"]), "jurisdictions": list(jurisdictions)}
