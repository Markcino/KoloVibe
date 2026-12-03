"""Owner policy values for Events, read from the reviewed policy file only (settings.EVENTS_POLICY).

DR-EV-10 (who may register, how many open organizers), DR-EV-11 (verification evidence kinds, reason codes,
policy version, number of submissions), DR-EV-12 (team size, invitation lifetime), DR-EV-13 (restriction and
suspension reason codes), DR-EV-14 (publication review reason codes and policy version), DR-EV-15 (counties,
time zones, maximum event length, public categories, discovery window), DR-EV-20 (ticket currencies), DR-EV-23
(hold time and purchase limits) and DR-EV-26 (organizer cancellation reason codes) are owner decisions that are not
yet recorded.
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
}


def unavailable():
    return ApiError(503, "Events policy is not configured", "policy_unavailable")


def value(name):
    raw = settings.EVENTS_POLICY.get(name)
    if type(raw) is not int or not 1 <= raw <= BOUNDS[name]:
        raise unavailable()
    return raw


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
