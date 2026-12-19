"""Advertiser account, administration and ad-delivery routes, each behind its own capability flag (closed by default)."""
from django.urls import path

from ..capabilities import enabled

CAMPAIGN = "advertisers/<uuid:advertiser_id>/campaigns/<uuid:campaign_id>"
CREATIVE = CAMPAIGN + "/creatives/<uuid:creative_id>"


def patterns():
    routes = []
    if not (enabled("advertiser_accounts") or enabled("advertising_admin") or enabled("ad_delivery")):
        return routes
    from ..advertising import advertising_endpoint

    def route(url, **operations):
        return path("api/v1/" + url, advertising_endpoint, {"operations": operations})

    if enabled("advertiser_accounts"):
        routes += [
            route("advertisers", POST="advertiser_register"),
            route("advertisers/mine", GET="advertiser_list_mine"),
            route("advertisers/invitations/redeem", POST="invitation_redeem"),
            route("advertisers/<uuid:advertiser_id>", GET="advertiser_get", PATCH="advertiser_update"),
            route("advertisers/<uuid:advertiser_id>/members", GET="member_list"),
            route("advertisers/<uuid:advertiser_id>/invitations", POST="invitation_create"),
            route("advertisers/<uuid:advertiser_id>/invitations/<uuid:invitation_id>", DELETE="invitation_revoke"),
            route("advertisers/<uuid:advertiser_id>/members/<uuid:member_id>", PATCH="member_update",
                  DELETE="member_remove"),
            route("advertisers/<uuid:advertiser_id>/close", POST="advertiser_close"),
            route("advertisers/<uuid:advertiser_id>/verification", GET="verification_get",
                  POST="verification_submit"),
            route("advertisers/<uuid:advertiser_id>/verification/respond", POST="verification_respond"),
            route("advertisers/<uuid:advertiser_id>/campaigns", GET="campaign_list", POST="campaign_create"),
            route(CAMPAIGN, GET="campaign_get", PATCH="campaign_update"),
            route(CAMPAIGN + "/submit", POST="campaign_submit"),
            route(CAMPAIGN + "/cancel", POST="campaign_cancel"),
            route(CAMPAIGN + "/creatives", POST="creative_create"),
            route(CREATIVE, GET="creative_get"),
            route(CREATIVE + "/versions", GET="creative_version_list", POST="creative_version_create"),
            route(CREATIVE + "/versions/<uuid:version_id>/submit", POST="creative_version_submit"),
            # Audit BE-03: the owner's budget change (sandbox limit; a raise needs step-up) and creative appeal.
            route(CAMPAIGN + "/budget", POST="campaign_budget_change"),
            route(CREATIVE + "/versions/<uuid:version_id>/appeal", POST="creative_appeal"),
        ]
    if enabled("ad_delivery"):
        routes += [route("ad-placements/<uuid:placement_id>/decision", POST="ad_decision"),
                   route("ad-decisions/<uuid:decision_id>/impression", POST="ad_impression"),
                   route("ad-decisions/<uuid:decision_id>/click", POST="ad_click")]
    if enabled("advertising_admin"):
        routes += [route("admin/ad-grants", GET="grant_list", POST="grant_create"),
                   route("admin/ad-grants/<uuid:grant_id>", DELETE="grant_revoke"),
                   route("admin/advertisers/verification", GET="review_queue"),
                   route("admin/advertisers/verification/<uuid:case_id>", GET="review_case"),
                   route("admin/advertisers/verification/<uuid:case_id>/claim", POST="review_claim"),
                   route("admin/advertisers/verification/<uuid:case_id>/decision", POST="review_decide"),
                   route("admin/advertisers/<uuid:advertiser_id>/suspend", POST="advertiser_suspend"),
                   route("admin/advertisers/<uuid:advertiser_id>/restore", POST="advertiser_restore"),
                   route("admin/campaigns/review", GET="campaign_review_queue"),
                   route("admin/campaigns/review/<uuid:campaign_id>", GET="campaign_review_case"),
                   route("admin/campaigns/review/<uuid:campaign_id>/claim", POST="campaign_review_claim"),
                   route("admin/campaigns/review/<uuid:campaign_id>/decision", POST="campaign_review_decide"),
                   route("admin/creatives/review", GET="creative_review_queue"),
                   route("admin/creatives/review/<uuid:version_id>", GET="creative_review_case"),
                   route("admin/creatives/review/<uuid:version_id>/claim", POST="creative_review_claim"),
                   route("admin/creatives/review/<uuid:version_id>/decision", POST="creative_review_decide"),
                   # Audit BE-03: campaign enforcement, the sandbox rate and the appeal decision.
                   route("admin/campaigns/<uuid:campaign_id>/suspend", POST="campaign_suspend"),
                   route("admin/campaigns/<uuid:campaign_id>/restore", POST="campaign_restore"),
                   route("admin/campaigns/<uuid:campaign_id>/rate", POST="campaign_rate_set"),
                   route("admin/creatives/appeals/<uuid:version_id>/decision", POST="creative_appeal_decide"),
                   # Audit BE-26: the read-only invalid-traffic signal queue and case (ad_fraud grant, checked by
                   # Advertising). Claim and decision are not built, so nothing here changes a signal.
                   route("admin/ad-fraud", GET="fraud_signal_queue"),
                   route("admin/ad-fraud/<uuid:signal_id>", GET="fraud_signal_case")]
    return routes
