"""Advertising routes: authenticate, gate and forward through the shared domain endpoint (service/events.py).

All Advertising rules, validation and authorization live in the Advertising service. Step-up attestations are not
yet issued by Identity, so none is forwarded and the service refuses step-up operations (fail closed). Live
advertising, purchase channels and billing are not part of this surface.
"""
from .events import domain_endpoint

# operation -> (who, verified_email, allowed query parameters)
OPERATIONS = {
    "advertiser_register": ("customer", True, ()),
    "advertiser_list_mine": ("customer", False, ("cursor", "limit")),
    "advertiser_get": ("customer", False, ()),
    "advertiser_update": ("customer", False, ()),
    "member_list": ("customer", False, ("cursor", "limit")),
    "invitation_create": ("customer", False, ()),
    "invitation_revoke": ("customer", False, ()),
    "invitation_redeem": ("customer", True, ()),
    "member_update": ("customer", False, ()),
    "member_remove": ("customer", False, ()),
    "advertiser_close": ("customer", False, ()),
    "grant_list": ("administrator", False, ("cursor", "limit")),
    "grant_create": ("administrator", False, ()),
    "grant_revoke": ("administrator", False, ()),
    "verification_get": ("customer", False, ()),
    "verification_submit": ("customer", False, ()),
    "verification_respond": ("customer", False, ()),
    "review_queue": ("staff", True, ("cursor", "limit", "assignment")),
    "review_case": ("staff", True, ("assignment",)),
    "review_claim": ("staff", True, ()),
    "review_decide": ("staff", True, ()),
    "advertiser_suspend": ("staff", True, ()),
    "advertiser_restore": ("staff", True, ()),
    # AD E3: campaign drafts and text creatives (team side), and their staff review. The service decides the
    # membership role (owner, manager, analyst) and the `ad_review` grant.
    "campaign_list": ("customer", False, ("cursor", "limit")),
    "campaign_get": ("customer", False, ()),
    "campaign_create": ("customer", False, ()),
    "campaign_update": ("customer", False, ()),
    "campaign_submit": ("customer", False, ()),
    "campaign_cancel": ("customer", False, ()),
    "creative_create": ("customer", False, ()),
    "creative_get": ("customer", False, ()),
    "creative_version_list": ("customer", False, ("cursor", "limit")),
    "creative_version_create": ("customer", False, ()),
    "creative_version_submit": ("customer", False, ()),
    "campaign_review_queue": ("staff", True, ("cursor", "limit", "assignment")),
    "campaign_review_case": ("staff", True, ("assignment",)),
    "campaign_review_claim": ("staff", True, ()),
    "campaign_review_decide": ("staff", True, ()),
    "creative_review_queue": ("staff", True, ("cursor", "limit", "assignment")),
    "creative_review_case": ("staff", True, ("assignment",)),
    "creative_review_claim": ("staff", True, ()),
    "creative_review_decide": ("staff", True, ()),
    # #322 A4 (DEC-P2-27 O4/O5): zero or one sponsored item for a feed or Explore slot. Advertising checks the
    # ads_delivery consent with Identity on every request and answers 204 (slot collapses) for every reason.
    "ad_decision": ("customer", True, ()),
    # #322 A5 (DEC-P2-27 O4, DEC-P2-30 P1 and P2): impression and click reports against a server-issued decision.
    # The decision id is the path; Advertising checks the account, the MAC, consent, expiry and invalid traffic, and
    # rate-limits each account (budget ad_signal). An impression always answers 204 with no body.
    "ad_impression": ("customer", True, ()),
    "ad_click": ("customer", True, ()),
}

advertising_endpoint = domain_endpoint("advertising", OPERATIONS)
