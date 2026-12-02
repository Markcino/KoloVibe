"""Events organizer and administration routes, each behind its own capability flag (closed by default)."""
from django.urls import path

from ..capabilities import enabled


def patterns():
    routes = []
    if not (enabled("event_organizer") or enabled("event_admin")):
        return routes
    from ..events import events_endpoint

    def route(url, **operations):
        return path("api/v1/" + url, events_endpoint, {"operations": operations})

    if enabled("event_organizer"):
        routes += [
            route("organizers", POST="organizer_register"),
            route("organizers/mine", GET="organizer_list_mine"),
            route("organizers/invitations/redeem", POST="invitation_redeem"),
            route("organizers/<uuid:organizer_id>", GET="organizer_get", PATCH="organizer_update"),
            route("organizers/<uuid:organizer_id>/dashboard", GET="organizer_dashboard"),
            route("organizers/<uuid:organizer_id>/members", GET="member_list"),
            route("organizers/<uuid:organizer_id>/invitations", POST="invitation_create"),
            route("organizers/<uuid:organizer_id>/invitations/<uuid:invitation_id>", DELETE="invitation_revoke"),
            route("organizers/<uuid:organizer_id>/members/<uuid:member_id>", PATCH="member_update",
                  DELETE="member_remove"),
            route("organizers/<uuid:organizer_id>/close", POST="organizer_close"),
        ]
    if enabled("event_admin"):
        routes += [
            route("admin/event-grants", GET="grant_list", POST="grant_create"),
            route("admin/event-grants/<uuid:grant_id>", DELETE="grant_revoke"),
        ]
    return routes
