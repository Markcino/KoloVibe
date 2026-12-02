"""Owner policy values for Events, read from the reviewed policy file only (settings.EVENTS_POLICY).

DR-EV-10 (who may register, how many open organizers) and DR-EV-12 (team size, invitation lifetime) are owner
decisions that are not yet recorded. Nothing here supplies a default: an absent or malformed value refuses the
operation that needs it with 503 policy_unavailable, exactly as DOC-205 declares ("missing policy 503").
"""
from datetime import timedelta

from django.conf import settings

from .errors import ApiError

# name -> technical upper bound; each value must be a positive integer no larger than its bound.
BOUNDS = {
    "max_open_organizers_per_account": 100,
    "max_active_members_per_organizer": 1000,
    "max_pending_invitations_per_organizer": 1000,
    "invitation_ttl_hours": 24 * 30,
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

