"""Owner policy values for Events, read from the reviewed policy file only (settings.EVENTS_POLICY).

DR-EV-10 (who may register, how many open organizers), DR-EV-11 (verification evidence kinds, reason codes,
policy version, number of submissions), DR-EV-12 (team size, invitation lifetime), DR-EV-13 (restriction and
suspension reason codes), DR-EV-14 (publication review reason codes and policy version), DR-EV-15 (counties,
time zones, maximum event length, public categories, discovery window), DR-EV-20 (ticket currencies), DR-EV-23
(hold time and purchase limits), DR-EV-26 (organizer cancellation reason codes) are owner decisions that are not yet recorded. The check-in window around an
event (EV-R-072, DR-EV-45) and the ticket key lifecycle (DR-EV-44) were decided by DEC-P2-27 O3; their values still
come only from the policy file. The refund and dispute vocabularies and their policy version (DR-EV-25 to DR-EV-28)
were decided by DEC-P2-30 P4, and ticket revocation (staff with `fraud_review` only, never an organizer) by P5; their
values too come only from the policy file.
Nothing here supplies a default: an absent or malformed value refuses the operation that needs it with
503 policy_unavailable, exactly as DOC-205 declares ("missing policy 503").
"""
from datetime import timedelta

from django.conf import settings

from .errors import ApiError
from .validation import CODE

# name -> technical upper bound; each value must be a positive integer no larger than its bound.
BOUNDS = {
    "max_open_organizers_per_account": 100,
    "max_active_members_per_organizer": 1000,
    "max_pending_invitations_per_organizer": 1000,
    "invitation_ttl_hours": 24 * 30,
    "max_verification_submissions": 20,
    "max_event_length_hours": 24 * 31,
    "max_discovery_window_days": 366,
    "reservation_hold_minutes": 120,
    "max_tickets_per_order": 50,
    "max_tickets_per_account_per_event": 1000,
}
# name -> the largest number of codes a vocabulary may hold; each entry must be a DOC-205 reason-code string.
VOCABULARIES = {
    "verification_evidence_kinds": 50,
    "verification_reason_codes": 200,
    "enforcement_reason_codes": 200,
    "counties": 200,
    "event_review_reason_codes": 200,
    "event_cancellation_reason_codes": 200,
    "order_cancellation_reason_codes": 200,
    "refund_request_reason_codes": 200,
    "refund_review_outcome_codes": 200,
    "dispute_reason_codes": 200,
    "dispute_outcomes": 20,
}


def unavailable():
    return ApiError(503, "Events policy is not configured", "policy_unavailable")


def value(name):
    raw = settings.EVENTS_POLICY.get(name)
    if type(raw) is not int or not 1 <= raw <= BOUNDS[name]:
        raise unavailable()
    return raw


# name -> technical upper bound in minutes; 0 is a valid owner choice ("not before the start", "not after the end").
CHECKIN_WINDOW = {
    "checkin_opens_minutes_before_start": 24 * 60,
    "checkin_closes_minutes_after_end": 24 * 60,
}


def checkin_window():
    """(opens before start, closes after end) for online check-in (EV-R-072 "event window"; E6). No default."""
    bounds = []
    for name, bound in CHECKIN_WINDOW.items():
        raw = settings.EVENTS_POLICY.get(name)
        if type(raw) is not int or not 0 <= raw <= bound:
            raise unavailable()
        bounds.append(timedelta(minutes=raw))
    return tuple(bounds)


# DEC-P2-27 O3 (DR-EV-44): ticket HMAC keys rotate on a fixed period, and a retired key keeps verifying for a number
# of days after the end of the last event it signed. name -> (lowest, highest) technical bound in days; no default.
TICKET_KEY_LIFECYCLE = {
    "ticket_key_rotation_days": (1, 366),
    "ticket_retired_key_verifies_days_after_last_signed_event": (0, 90),
}


def ticket_key_lifecycle():
    """(rotation period, how long after its last signed event ends a retired key still verifies). No default."""
    bounds = []
    for name, (lowest, highest) in TICKET_KEY_LIFECYCLE.items():
        raw = settings.EVENTS_POLICY.get(name)
        if type(raw) is not int or not lowest <= raw <= highest:
            raise unavailable()
        bounds.append(timedelta(days=raw))
    return tuple(bounds)


def invitation_ttl():
    return timedelta(hours=value("invitation_ttl_hours"))


def _is_code(raw):
    return isinstance(raw, str) and CODE.fullmatch(raw) is not None


def vocabulary(name):
    """A reviewed, non-empty list of reason-code strings; anything else is policy_unavailable."""
    raw = settings.EVENTS_POLICY.get(name)
    if (not isinstance(raw, list) or not 1 <= len(raw) <= VOCABULARIES[name] or len(set(raw)) != len(raw)
            or not all(_is_code(item) for item in raw)):
        raise unavailable()
    return frozenset(raw)


def policy_version(name):
    """The version label of a reviewed policy that a reviewer must cite when deciding."""
    raw = settings.EVENTS_POLICY.get(name)
    if not _is_code(raw):
        raise unavailable()
    return raw


def verification_policy_version():
    return policy_version("verification_policy_version")


def timezones():
    """The reviewed list of IANA time zones an event may use (DR-EV-15 recommends Africa/Monrovia only)."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    raw = settings.EVENTS_POLICY.get("event_timezones")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20 or len(set(raw)) != len(raw):
        raise unavailable()
    for name in raw:
        if not isinstance(name, str) or not 1 <= len(name) <= 64:
            raise unavailable()
        try:
            ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            raise unavailable() from None
    return frozenset(raw)


def categories():
    """The reviewed public event categories (DR-EV-15): an ordered list of {key, label}, keys unique."""
    raw = settings.EVENTS_POLICY.get("event_categories")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 200:
        raise unavailable()
    for item in raw:
        if (not isinstance(item, dict) or set(item) != {"key", "label"} or not _is_code(item["key"])
                or not isinstance(item["label"], str) or not 1 <= len(item["label"]) <= 120):
            raise unavailable()
    if len({item["key"] for item in raw}) != len(raw):
        raise unavailable()
    return [{"key": item["key"], "label": item["label"]} for item in raw]


def ticket_currencies():
    """The reviewed ticket currencies (DR-EV-20) as {ISO code: minor-unit exponent}; no conversion between them."""
    raw = settings.EVENTS_POLICY.get("ticket_currencies")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20:
        raise unavailable()
    currencies = {}
    for item in raw:
        if (not isinstance(item, dict) or set(item) != {"code", "exponent"} or not isinstance(item["code"], str)
                or len(item["code"]) != 3 or not item["code"].isascii() or not item["code"].isupper()
                or not item["code"].isalpha() or type(item["exponent"]) is not int
                or not 0 <= item["exponent"] <= 4 or item["code"] in currencies):
            raise unavailable()
        currencies[item["code"]] = item["exponent"]
    return currencies


FEE_BEARERS = ("buyer", "organizer")
FEE_ROUNDING = ("half_up", "half_even", "down")
MAX_FIXED_FEE_MINOR = 10 ** 9  # engineering bound on a stored amount, not a fee policy


def _policy_id(raw):
    from uuid import UUID
    try:
        return str(UUID(raw)) == raw
    except (ValueError, TypeError, AttributeError):
        return False


def ticket_fee_policy():
    """The reviewed ticket fee policy (DR-EV-21), applied server-side and frozen into each order's snapshot.

    `{"id": uuid, "percent_bps": 0..10000, "fixed_minor": {currency: minor units}, "bearer": "buyer"|"organizer",
    "rounding": "half_up"|"half_even"|"down"}`. The percentage applies to each line and is rounded per line in the
    named mode; the fixed part applies once per order in the order's currency. No value is supplied here: until the
    file has one, no order can be created. Tax is not modelled at all (DR-EV-21 needs legal input).
    """
    raw = settings.EVENTS_POLICY.get("ticket_fee_policy")
    if (not isinstance(raw, dict) or set(raw) != {"id", "percent_bps", "fixed_minor", "bearer", "rounding"}
            or not _policy_id(raw["id"]) or type(raw["percent_bps"]) is not int or not 0 <= raw["percent_bps"] <= 10000
            or raw["bearer"] not in FEE_BEARERS or raw["rounding"] not in FEE_ROUNDING
            or not isinstance(raw["fixed_minor"], dict) or len(raw["fixed_minor"]) > 20):
        raise unavailable()
    for code, amount in raw["fixed_minor"].items():
        if not isinstance(code, str) or len(code) != 3 or type(amount) is not int or not 0 <= amount <= MAX_FIXED_FEE_MINOR:
            raise unavailable()
    return dict(raw)


def ticket_refund_policy_id():
    """The id of the reviewed buyer refund policy (DR-EV-25) that each order cites; the rules themselves are E6."""
    raw = settings.EVENTS_POLICY.get("ticket_refund_policy_id")
    if not _policy_id(raw):
        raise unavailable()
    return raw


# ---- refunds (DEC-P2-27 O2; DR-EV-25 to DR-EV-27) --------------------------------------------------------------------
def refund_until_minimum():
    """How long before the start a `refund_until` deadline must fall at the latest (O2: at least 24 hours)."""
    raw = settings.EVENTS_POLICY.get("refund_until_minimum_hours_before_start")
    if type(raw) is not int or not 0 <= raw <= 24 * 30:
        raise unavailable()
    return timedelta(hours=raw)


def refund_second_approver_above(currency):
    """The amount in minor units above which a reviewed refund needs a second approver (O2: USD 100 / LRD 20,000,
    starting values). A currency the policy does not name has no threshold, so nothing in it can be approved."""
    raw = settings.EVENTS_POLICY.get("refund_second_approver_above_minor")
    if not isinstance(raw, dict) or not 1 <= len(raw) <= 20:
        raise unavailable()
    amount = raw.get(currency)
    if type(amount) is not int or not 0 <= amount <= MAX_FIXED_FEE_MINOR:
        raise unavailable()
    return amount


def events_refunds_policy_version():
    """The refund and dispute policy version a reviewer cites when deciding (DEC-P2-30 P4: events_refunds_2026_12)."""
    return policy_version("events_refunds_policy_version")


# ---- disputes (DEC-P2-27 O2, DR-EV-28; DEC-P2-30 P4) -----------------------------------------------------------------
# The outcomes this service knows how to carry out. The policy may name fewer (an owner can close one), never more:
# an outcome without code behind it would be accepted and then do nothing, so the whole vocabulary fails closed.
DISPUTE_OUTCOMES = ("dismiss", "refund", "reinstate")


def dispute_outcomes():
    outcomes = vocabulary("dispute_outcomes")
    if not outcomes <= set(DISPUTE_OUTCOMES):
        raise unavailable()
    return outcomes


def dispute_target():
    """How long a dispute may wait for a decision before it is overdue (O2: a 14-day target). A target, not a cutoff:
    an overdue dispute is still decided, and it is shown first in the queue."""
    raw = settings.EVENTS_POLICY.get("dispute_target_days")
    if type(raw) is not int or not 1 <= raw <= 366:
        raise unavailable()
    return timedelta(days=raw)


# ---- ticket revocation (DEC-P2-30 P5) ---------------------------------------------------------------------------------
# The only configuration this service implements: organizers never revoke a single ticket, and staff revoke only
# under a `fraud_review` grant. Anything else in the policy file is a decision the code does not carry out, so it fails
# closed instead of being half-applied.
TICKET_REVOCATION = {"organizer_single_ticket_revocation": False, "ticket_revocation_staff_grant": "fraud_review"}


def ticket_revocation_grant():
    """The staff grant that may revoke a ticket. Organizer revocation does not exist; a policy that asks for it, or
    for any other grant, refuses every revocation with 503 until the code and a decision change together."""
    for name, expected in TICKET_REVOCATION.items():
        raw = settings.EVENTS_POLICY.get(name)
        if type(raw) is not type(expected) or raw != expected:
            raise unavailable()
    return TICKET_REVOCATION["ticket_revocation_staff_grant"]
