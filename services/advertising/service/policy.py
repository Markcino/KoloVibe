"""Owner policy values for Advertising, read from the reviewed policy file only (settings.ADVERTISING_POLICY).

DR-AD-10 to DR-AD-15 (how many open advertisers per account, team size, invitation lifetime) are owner
decisions that are not yet recorded, and so are DR-AD-12 (verification evidence kinds, reason codes, policy
version, number of submissions) and DR-AD-14 (suspension reason codes). Nothing here supplies a default: an absent or malformed value refuses the
operation that needs it with 503 policy_unavailable, exactly as DOC-205 declares ("missing policy 503").
"""
from datetime import timedelta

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
}
# name -> the largest number of codes a vocabulary may hold; each entry must be a DOC-205 reason-code string.
VOCABULARIES = {
    "verification_evidence_kinds": 50,
    "verification_reason_codes": 200,
    "enforcement_reason_codes": 200,
}


def unavailable():
    return ApiError(503, "Advertising policy is not configured", "policy_unavailable")


def value(name):
    raw = settings.ADVERTISING_POLICY.get(name)
    if type(raw) is not int or not 1 <= raw <= BOUNDS[name]:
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


def verification_policy_version():
    """The version label of the verification policy a reviewer must cite when deciding."""
    raw = settings.ADVERTISING_POLICY.get("verification_policy_version")
    if not _is_code(raw):
        raise unavailable()
    return raw
