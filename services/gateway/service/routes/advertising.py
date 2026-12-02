"""Advertiser account and administration routes, each behind its own capability flag (closed by default)."""
from django.urls import path

from ..capabilities import enabled


def patterns():
    routes = []
    if not (enabled("advertiser_accounts") or enabled("advertising_admin")):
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
        ]
    if enabled("advertising_admin"):
        routes += [route("admin/ad-grants", GET="grant_list", POST="grant_create"),
                   route("admin/ad-grants/<uuid:grant_id>", DELETE="grant_revoke")]
    return routes
