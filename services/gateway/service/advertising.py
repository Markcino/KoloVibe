"""Advertising routes: authenticate, gate and forward through the shared domain endpoint (service/events.py).

All Advertising rules, validation and authorization live in the Advertising service. Step-up (Decision G; audit
BE-04): for the operations in STEP_UP the Gateway consumes the person's X-Step-Up-Token at Identity for the DOC-205
operationId, the resource the Advertising service binds and the action digest of the exact command it forwards, and
attests only what Identity verified (the shared domain endpoint). For every other operation a client-sent token is
never trusted or forwarded. Whether a proof is required stays the Advertising rule, so an operation still fails
closed with 403 step_up_required when no proof is attested. Live advertising, purchase channels and charging are not
part of this surface: the budget change and the rate are sandbox commands that charge, reserve and publish nothing.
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
    # Audit BE-03: built Advertising operations now routed (closed flags). The budget change is the owner's change of
    # the configured limit (a raise needs step-up); the rate is a sandbox CPM rate (ad_billing grant). Neither charges.
    "campaign_budget_change": ("customer", False, ()),
    "campaign_rate_set": ("staff", True, ()),
    "campaign_suspend": ("staff", True, ()),
    "campaign_restore": ("staff", True, ()),
    "creative_appeal": ("customer", False, ()),
    "creative_appeal_decide": ("administrator", True, ()),
    # Audit BE-26: invalid-traffic signals for staff review, reads only (DOC-205 p2_get_admin_ad_fraud and _id). The
    # service checks MFA, the verified email and an `ad_fraud` grant covering the campaign's advertiser.
    "fraud_signal_queue": ("staff", True, ("cursor", "limit")),
    "fraud_signal_case": ("staff", True, ()),
}

# Decision G: operation -> (DOC-205 operationId, which is the Identity purpose, and the path id that is the proof's
# resource, or None). The resource is the one services/advertising/service passes to step_up.require.
STEP_UP = {
    "member_update": ("p2_patch_advertisers_id_members_member", "advertiser_id"),
    "member_remove": ("p2_delete_advertisers_id_members_member", "advertiser_id"),
    "advertiser_close": ("p2_post_advertisers_id_close", "advertiser_id"),
    "advertiser_suspend": ("p2_post_admin_advertisers_id_suspend", "advertiser_id"),
    "advertiser_restore": ("p2_post_admin_advertisers_id_restore", "advertiser_id"),
    "campaign_suspend": ("p2_post_admin_campaigns_id_suspend", "campaign_id"),
    "campaign_restore": ("p2_post_admin_campaigns_id_restore", "campaign_id"),
    "campaign_budget_change": ("p2_post_advertisers_id_campaigns_campaign_budget", "campaign_id"),
    "campaign_rate_set": ("p2_post_admin_campaigns_id_rate", "campaign_id"),
    "grant_list": ("p2_get_admin_ad_grants", None),
    "grant_create": ("p2_post_admin_ad_grants", None),
    "grant_revoke": ("p2_delete_admin_ad_grants_id", "grant_id"),
}

advertising_endpoint = domain_endpoint("advertising", OPERATIONS, STEP_UP)
