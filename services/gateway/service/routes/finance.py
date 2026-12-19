"""Finance staff routes (issues 314 and 317), behind the `finance` capability (closed by default; no staging capability)."""
from django.urls import path

from ..capabilities import enabled


def patterns():
    if not enabled("finance"):
        return []
    from ..finance import finance_endpoint

    def route(url, **operations):
        return path("api/v1/" + url, finance_endpoint, {"operations": operations})

    return [
        route("admin/finance/grants", GET="staff_grant_list", POST="staff_grant_change_request"),
        route("admin/finance/grant-changes", GET="staff_grant_change_list"),
        route("admin/finance/grant-changes/<uuid:change_id>/decision", POST="staff_grant_change_decide"),
        route("admin/finance/periods", GET="staff_period_list"),
        route("admin/finance/periods/<uuid:period_id>/close-request", POST="staff_period_close_request"),
        route("admin/finance/periods/<uuid:period_id>/close-approval", POST="staff_period_close_approve"),
    ]
