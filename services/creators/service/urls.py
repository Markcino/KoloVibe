from django.conf import settings
from django.urls import path
from django.http import JsonResponse
from .health import liveness
from .profiles import internal_profile, internal_search, own_profile
from .onboarding import eligibility, onboarding, ownership, standing
from .restrictions import FIELDS as OPERATIONS, restrictions

urlpatterns = [
    path("health/live", liveness, name="liveness"),
    path("internal/probe", lambda request: JsonResponse({"status":"ok"}), name="internal-probe"),
    path("internal/creators/search", internal_search, name="internal-search"),
    path("internal/creators/profile", internal_profile, name="internal-profile"),
    path("internal/creators/me", own_profile, name="internal-own-profile"),
]

if settings.ENVIRONMENT == "local" or "media" in getattr(settings, "STAGING_CAPABILITIES", frozenset()):
    # Decision F: enforcement reads and the creator's own measures travel with the media journey. Each operation is
    # an exact literal, so the staging policy can keep the administrator ones behind the privileged switch.
    urlpatterns += [path(f"internal/creators/restrictions/{operation}", restrictions, {"operation": operation},
                         name=f"internal-restrictions-{operation}") for operation in sorted(OPERATIONS)]

_CAPABILITIES = getattr(settings, "STAGING_CAPABILITIES", frozenset())
if settings.ENVIRONMENT != "local" and "comments" in _CAPABILITIES and "media" not in _CAPABILITIES:
    # D-07: a comment author's standing for an assigned reviewer, the one restriction read comments need.
    urlpatterns.append(path("internal/creators/restrictions/standing", restrictions, {"operation": "standing"},
                            name="internal-restrictions-standing"))

if settings.ENVIRONMENT == "local" or getattr(settings, "STAGING_CREATOR_ONBOARDING", False):
    urlpatterns.append(path("internal/creators/onboarding/<slug:operation>", onboarding, name="internal-onboarding"))
else:
    if "media" in _CAPABILITIES:
        # Approved `media` capability: only the exact eligibility and ownership operations, each fixed by its route
        # (never taken from the URL), so no other onboarding operation is reachable without the onboarding flag.
        urlpatterns.append(path("internal/creators/onboarding/eligibility", eligibility, name="internal-eligibility"))
        urlpatterns.append(path("internal/creators/onboarding/ownership", ownership, name="internal-ownership"))
        urlpatterns.append(path("internal/creators/onboarding/review_policy",
                                lambda request: onboarding(request, "review_policy")))
    if "comments" in _CAPABILITIES:
        # D-07: every comment by a viewer or creator reads the author's own creator standing (pinned operation).
        urlpatterns.append(path("internal/creators/onboarding/standing", standing, name="internal-standing"))

# FP-NT: a creator's account for the notification-context reads of Engagement and Content (capability `notifications`).
if settings.ENVIRONMENT == "local" or "notifications" in getattr(settings, "STAGING_CAPABILITIES", frozenset()):
    from .notification_recipient import notification_recipient

    urlpatterns.append(path("internal/creators/notification-recipient", notification_recipient,
                            name="internal-notification-recipient"))
