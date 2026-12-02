"""Owner policy values for Advertising, read from the reviewed policy file only (settings.ADVERTISING_POLICY).

DR-AD-10 to DR-AD-15 (how many open advertisers per account, team size, invitation lifetime) are owner
decisions that are not yet recorded. Nothing here supplies a default: an absent or malformed value refuses the
operation that needs it with 503 policy_unavailable, exactly as DOC-205 declares ("missing policy 503").
"""
from datetime import timedelta

from django.conf import settings

from .errors import ApiError

# name -> technical upper bound; each value must be a positive integer no larger than its bound.
BOUNDS = {
    "max_open_advertisers_per_account": 100,
    "max_active_members_per_advertiser": 1000,
    "max_pending_invitations_per_advertiser": 1000,
    "invitation_ttl_hours": 24 * 30,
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

