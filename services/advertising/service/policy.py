"""Owner policy values for Advertising, read from the reviewed policy file only (settings.ADVERTISING_POLICY).

DR-AD-10 to DR-AD-15 (how many open advertisers per account, team size, invitation lifetime) are owner
decisions that are not yet recorded, and so are DR-AD-12 (verification evidence kinds, reason codes, policy
version, number of submissions) and DR-AD-14 (suspension reason codes). Nothing here supplies a default: an absent or malformed value refuses the
operation that needs it with 503 policy_unavailable, exactly as DOC-205 declares ("missing policy 503").

AD E3 adds the campaign and creative values, all undecided too: DR-AD-21 (campaign currencies and the minimum and
maximum budget), DR-AD-23 (schedule: lead time before the start, longest flight), DR-AD-30 (approved placements),
DR-AD-24 and DR-AD-25 (review reason codes, which carry the prohibited categories, and the review policy versions),
DR-AD-26 (text limits, which may only narrow the DOC-205 bounds, and the scripts creative text may use), DR-AD-62
(terms creative text may not spell, such as the "Sponsored" label) and DR-AD-27 (hosts an outward destination may
never use; read only while that flag is open).
"""
import re
from datetime import timedelta
from uuid import UUID

from django.conf import settings

from .errors import ApiError
from .validation import CODE

# name -> technical upper bound; each value must be a positive integer no larger than its bound.
BOUNDS = {
    "max_open_advertisers_per_account": 100,
    "max_active_members_per_advertiser": 1000,
    "max_pending_invitations_per_advertiser": 1000,
    "invitation_ttl_hours": 24 * 30,
    "max_verification_submissions": 20,
    "campaign_max_flight_days": 366,
    "creative_headline_max_length": 120,  # DOC-205 P2Creative.headline maxLength
    "creative_body_max_length": 500,  # DOC-205 P2Creative.body maxLength
}
# name -> technical upper bound for values where zero is a meaningful owner answer.
COUNTS = {
    "campaign_min_start_lead_hours": 24 * 90,
}
# name -> the largest number of codes a vocabulary may hold; each entry must be a DOC-205 reason-code string.
VOCABULARIES = {
    "verification_evidence_kinds": 50,
    "verification_reason_codes": 200,
    "enforcement_reason_codes": 200,
    "campaign_review_reason_codes": 200,
    "creative_review_reason_codes": 200,
    "creative_reserved_terms": 200,
    "creative_text_scripts": 50,
}
MAX_BUDGET_MINOR = 10 ** 15  # engineering bound on a stored amount, not a budget policy
HOST = re.compile(r"(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def unavailable():
    return ApiError(503, "Advertising policy is not configured", "policy_unavailable")


def value(name):
    raw = settings.ADVERTISING_POLICY.get(name)
    if type(raw) is not int or not 1 <= raw <= BOUNDS[name]:
        raise unavailable()
    return raw


def count(name):
    raw = settings.ADVERTISING_POLICY.get(name)
    if type(raw) is not int or not 0 <= raw <= COUNTS[name]:
        raise unavailable()
    return raw


def invitation_ttl():
    return timedelta(hours=value("invitation_ttl_hours"))


def _is_code(raw):
    return isinstance(raw, str) and CODE.fullmatch(raw) is not None


def vocabulary(name):
    """A reviewed, non-empty list of reason-code strings; anything else is policy_unavailable."""
    raw = settings.ADVERTISING_POLICY.get(name)
    if (not isinstance(raw, list) or not 1 <= len(raw) <= VOCABULARIES[name] or len(set(raw)) != len(raw)
            or not all(_is_code(item) for item in raw)):
        raise unavailable()
    return frozenset(raw)


def policy_version(name):
    """The version label of a reviewed policy that a reviewer must cite when deciding."""
    raw = settings.ADVERTISING_POLICY.get(name)
    if not _is_code(raw):
        raise unavailable()
    return raw


def verification_policy_version():
    """The version label of the verification policy a reviewer must cite when deciding."""
    return policy_version("verification_policy_version")


def campaign_currencies():
    """DR-AD-21 as {ISO code: (minor-unit exponent, minimum total budget, maximum total budget)} in minor units."""
    raw = settings.ADVERTISING_POLICY.get("campaign_currencies")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 20:
        raise unavailable()
    currencies = {}
    for item in raw:
        if (not isinstance(item, dict) or set(item) != {"code", "exponent", "min_total_minor", "max_total_minor"}
                or not isinstance(item["code"], str) or not re.fullmatch(r"[A-Z]{3}", item["code"])
                or type(item["exponent"]) is not int or not 0 <= item["exponent"] <= 4
                or type(item["min_total_minor"]) is not int or type(item["max_total_minor"]) is not int
                or not 1 <= item["min_total_minor"] <= item["max_total_minor"] <= MAX_BUDGET_MINOR
                or item["code"] in currencies):
            raise unavailable()
        currencies[item["code"]] = (item["exponent"], item["min_total_minor"], item["max_total_minor"])
    return currencies


def approved_placements():
    """DR-AD-30: the placement ids a campaign may name, as canonical UUID strings."""
    raw = settings.ADVERTISING_POLICY.get("approved_placement_ids")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 100 or len(set(raw)) != len(raw):
        raise unavailable()
    for item in raw:
        try:
            if not isinstance(item, str) or str(UUID(item)) != item:
                raise unavailable()
        except ValueError:
            raise unavailable() from None
    return frozenset(raw)


def blocked_destination_hosts():
    """DR-AD-27: hosts (shorteners, redirectors) an outward destination may never use, nor any subdomain of them."""
    raw = settings.ADVERTISING_POLICY.get("destination_blocked_hosts")
    if (not isinstance(raw, list) or not 1 <= len(raw) <= 1000 or len(set(raw)) != len(raw)
            or not all(isinstance(item, str) and HOST.fullmatch(item) for item in raw)):
        raise unavailable()
    return frozenset(raw)


# ---- Delivery (A4, A5): DEC-P2-27 O4 (DR-AD-30 to DR-AD-35) --------------------------------------------------------
# The placements O4 approves: native cards in the video feed and on Explore, nothing else (DR-AD-30).
DELIVERY_PLACEMENT_KEYS = ("feed_native", "explore_native")
# name -> (lowest, highest) technical bounds of one delivery value; the value itself comes from the policy file.
DELIVERY_BOUNDS = {
    "first_ad_after_organic_items": (1, 100),
    "max_one_ad_per_items": (2, 100),
    "per_campaign_per_account_daily_cap": (1, 1000),
    "per_campaign_per_account_weekly_cap": (1, 10000),
    "impression_visible_percent": (1, 100),
    "impression_visible_ms": (1, 60_000),
    "click_min_dwell_ms": (0, 60_000),
    "billable_hold_hours": (1, 24 * 90),
    # DEC-P2-30 P1: how long a server-issued decision may be reported against (300 seconds, AD-Policies 3.1). A missing
    # or null value still answers 503 policy_unavailable rather than guess.
    "decision_ttl_seconds": (1, 3600),
}
DELIVERY_FIXED = {"targeting": "contextual_only", "advertising_id": False, "automatic_account_penalty": False,
                  "unavailable_slot": "collapse", "consent": "opt_in_per_purpose_no_ads_without_consent"}
DELIVERY_KEYS = frozenset(DELIVERY_BOUNDS) | frozenset(DELIVERY_FIXED) | {"placements"}


def delivery():
    """The delivery block of the reviewed policy file, validated whole: any missing, extra or out-of-bound value, or a
    fixed O4 answer stated differently, is policy_unavailable. `placements` maps each O4 placement key to the
    placement id (a deployment value) that must also be in `approved_placement_ids`."""
    raw = settings.ADVERTISING_POLICY.get("delivery")
    if not isinstance(raw, dict) or set(raw) != DELIVERY_KEYS:
        raise unavailable()
    for name, (low, high) in DELIVERY_BOUNDS.items():
        if type(raw[name]) is not int or not low <= raw[name] <= high:
            raise unavailable()
    if any(raw[name] != expected or type(raw[name]) is not type(expected)
           for name, expected in DELIVERY_FIXED.items()):
        raise unavailable()
    if raw["per_campaign_per_account_daily_cap"] > raw["per_campaign_per_account_weekly_cap"]:
        raise unavailable()
    placements = raw["placements"]
    if not isinstance(placements, dict) or not placements or not set(placements) <= set(DELIVERY_PLACEMENT_KEYS):
        raise unavailable()
    approved = approved_placements()
    if len(set(placements.values())) != len(placements) or not set(placements.values()) <= approved:
        raise unavailable()
    return {**{name: raw[name] for name in DELIVERY_BOUNDS}, "placements": dict(placements)}


# ---- Invalid traffic (A5): DR-AD-34, DEC-P2-30 P2 -------------------------------------------------------------------
# More than 30 impressions or 5 clicks per account per hour are `invalid` and raise an alert (FraudSignal for staff
# review), never an automatic account penalty. The numbers are read from the policy file only; while the block is
# absent or malformed, every otherwise valid event is `held` for review (never billable), not guessed.
INVALID_TRAFFIC_BOUNDS = {"max_impressions_per_account_hour": (1, 10_000), "max_clicks_per_account_hour": (1, 10_000)}
INVALID_TRAFFIC_FIXED = {"automatic_account_penalty": False}


def invalid_traffic():
    """The DR-AD-34 rate thresholds, or None when the owner values are not configured (the caller holds the event)."""
    raw = settings.ADVERTISING_POLICY.get("invalid_traffic")
    if not isinstance(raw, dict) or set(raw) != set(INVALID_TRAFFIC_BOUNDS) | set(INVALID_TRAFFIC_FIXED):
        return None
    for name, (low, high) in INVALID_TRAFFIC_BOUNDS.items():
        if type(raw[name]) is not int or not low <= raw[name] <= high:
            return None
    if any(raw[name] is not expected for name, expected in INVALID_TRAFFIC_FIXED.items()):
        return None
    return {name: raw[name] for name in INVALID_TRAFFIC_BOUNDS}


# ---- Pricing (A7, sandbox): DEC-P2-30 P3 -----------------------------------------------------------------------------
# CPM on valid impressions; staff set the rate per campaign as integer micro-minor units per impression; an invoice
# line's amount is rounded half-up to minor units once. Every answer is fixed by the decision, so the block must state
# exactly these values: anything else (or `sandbox_only` false) is policy_unavailable and no line is computed.
PRICING_FIXED = {"basis": "cpm_valid_impressions", "rate_set_by": "staff_per_campaign",
                 "unit": "micro_minor_per_impression", "rounding": "half_up_once_per_invoice_line",
                 "sandbox_only": True}


def pricing():
    raw = settings.ADVERTISING_POLICY.get("pricing")
    if (not isinstance(raw, dict) or set(raw) != set(PRICING_FIXED)
            or any(raw[name] != expected or type(raw[name]) is not type(expected)
                   for name, expected in PRICING_FIXED.items())):
        raise unavailable()
    return dict(raw)
