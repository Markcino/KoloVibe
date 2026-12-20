"""Route capability gates.

Local development uses explicit local flags. Staging and the reviewed production
profile open a capability only when the approved capability configuration lists it;
every capability is closed by default, and production never opens a money or
advertising route (B-1: no live payments, ad charging or payouts).
"""
from django.conf import settings

CAPABILITIES = frozenset({
    "audit_read",
    "creator_onboarding",
    "media",
    "analytics",
    "moderation",
    "engagement",
    "comments",
    "points",
    "watch",
    "business_owner",
    "business_discovery",
    "business_inquiries",
    "business_reviews",
    "business_review_admin",
    "event_organizer",
    "event_admin",
    "event_discovery",
    "event_checkout",
    "advertiser_accounts",
    "advertising_admin",
    "ad_delivery",
    "notifications",
    "event_replay",
    "profile_photos",
    "images",
    "finance",
})
# Capabilities no staging configuration can open, even by naming them (issues 314 and 317: Finance staff routes stay
# local-only until a reviewed staging capability exists for them).
LOCAL_ONLY = frozenset({"finance"})
# Money and advertising routes production never opens, whatever the configuration names.
PRODUCTION_CLOSED = frozenset({"finance", "event_checkout", "advertiser_accounts", "advertising_admin", "ad_delivery"})
BUSINESS_STAGING_CAPABILITY = "business"
BUSINESS_ROUTE_CAPABILITIES = frozenset({
    "business_owner",
    "business_discovery",
    "business_inquiries",
    "business_reviews",
    "business_review_admin",
})


def _local(name):
    media = getattr(settings, "LOCAL_MEDIA_ENABLED", False)
    points = getattr(settings, "LOCAL_POINTS_ENABLED", False)
    return {
        "audit_read": True,
        "creator_onboarding": True,
        "media": media,
        "analytics": media,
        "moderation": getattr(settings, "LOCAL_MODERATION_ENABLED", False),
        "engagement": True,
        "comments": True,
        "points": points,
        "watch": points and media,
        "business_owner": getattr(settings, "LOCAL_BUSINESS_ENABLED", False),
        "business_discovery": getattr(settings, "LOCAL_BUSINESS_ENABLED", False),
        "business_inquiries": getattr(settings, "LOCAL_BUSINESS_ENABLED", False),
        "business_reviews": getattr(settings, "LOCAL_BUSINESS_ENABLED", False),
        "business_review_admin": getattr(settings, "LOCAL_BUSINESS_ENABLED", False),
        "event_organizer": getattr(settings, "LOCAL_EVENTS_ENABLED", False),
        "event_admin": getattr(settings, "LOCAL_EVENTS_ENABLED", False),
        "event_discovery": getattr(settings, "LOCAL_EVENTS_ENABLED", False),
        "event_checkout": getattr(settings, "LOCAL_EVENTS_ENABLED", False),
        "advertiser_accounts": getattr(settings, "LOCAL_ADVERTISING_ENABLED", False),
        "advertising_admin": getattr(settings, "LOCAL_ADVERTISING_ENABLED", False),
        # #322 A4: the sponsored-item decision. Advertising still collapses every slot while its reviewed
        # LIVE_DELIVERY constant is closed; staging has no capability that can open this route.
        "ad_delivery": getattr(settings, "LOCAL_ADVERTISING_ENABLED", False),
        "notifications": True,
        "event_replay": getattr(settings, "LOCAL_EVENT_REPLAY_ENABLED", False),
        # D-10: profile photo routes; staging opens them only through a reviewed capability.
        "profile_photos": True,
        # P2-E17: the person's own image uploads; Content keeps every purpose closed by its own flag.
        "images": True,
        # Issues 314 and 317: Finance staff grant and period-close routes. Staging has no capability that opens them.
        "finance": getattr(settings, "LOCAL_FINANCE_ENABLED", False),
    }[name]


def enabled(name):
    if name not in CAPABILITIES:
        raise ValueError("Unknown capability")
    environment = getattr(settings, "ENVIRONMENT", None)
    if environment == "local":
        return _local(name)
    if environment not in ("staging", "production") or name in LOCAL_ONLY:
        return False
    if environment == "production" and name in PRODUCTION_CLOSED:
        return False
    if name == "creator_onboarding" and getattr(settings, "STAGING_CREATOR_ONBOARDING", False):
        return True
    capabilities = getattr(settings, "STAGING_CAPABILITIES", frozenset())
    if name in BUSINESS_ROUTE_CAPABILITIES:
        return BUSINESS_STAGING_CAPABILITY in capabilities
    return name in capabilities
