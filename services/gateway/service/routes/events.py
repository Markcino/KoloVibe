"""Events organizer and administration routes, each behind its own capability flag (closed by default)."""
from django.urls import path

from ..capabilities import enabled


def patterns():
    routes = []
    if not (enabled("event_organizer") or enabled("event_admin") or enabled("event_discovery")
            or enabled("event_checkout")):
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
            route("organizers/<uuid:organizer_id>/verification", GET="verification_get", POST="verification_submit"),
            route("organizers/<uuid:organizer_id>/verification/respond", POST="verification_respond"),
            route("organizers/<uuid:organizer_id>/venues", GET="venue_list", POST="venue_create"),
            route("organizers/<uuid:organizer_id>/venues/<uuid:venue_id>", PATCH="venue_update"),
            route("organizers/<uuid:organizer_id>/events", GET="event_list", POST="event_create"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>", GET="event_get", PATCH="event_update"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/revisions", GET="revision_list"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/revisions/<uuid:revision_id>",
                  GET="revision_get"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/submit", POST="event_submit"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/withdraw", POST="event_withdraw"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/publish", POST="event_publish"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/unpublish", POST="event_unpublish"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/cancel", POST="event_cancel"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/ticket-types", GET="ticket_type_list",
                  POST="ticket_type_create"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/ticket-types/<uuid:ticket_type_id>",
                  PATCH="ticket_type_update"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/ticket-types/<uuid:ticket_type_id>/pause",
                  POST="ticket_type_pause"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/checkin-staff", POST="checkin_staff_assign",
                  DELETE="checkin_staff_remove"),
            route("events/<uuid:event_id>/checkin", POST="checkin"),
            route("events/<uuid:event_id>/checkin/summary", GET="checkin_summary"),
            route("checkin/assignments", GET="checkin_assignment_list_mine"),
        ]
    if enabled("event_discovery"):
        routes += [
            route("events", GET="public_event_list"),
            route("events/<uuid:event_id>", GET="public_event_get"),
            route("event-categories", GET="event_category_list"),
            route("events/<uuid:event_id>/ticket-types", GET="public_ticket_type_list"),
        ]
    if enabled("event_checkout"):
        routes += [
            route("events/<uuid:event_id>/reservations", POST="reservation_create"),
            route("reservations/<uuid:reservation_id>", GET="reservation_get", DELETE="reservation_release"),
            route("events/<uuid:event_id>/orders", POST="order_create"),
            route("orders", GET="order_list"),
            route("orders/<uuid:order_id>", GET="order_get"),
            route("orders/<uuid:order_id>/cancel", POST="order_cancel"),
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/orders", GET="organizer_order_list"),
            route("tickets", GET="ticket_list"),
            route("tickets/<uuid:ticket_id>", GET="ticket_get"),
            route("tickets/<uuid:ticket_id>/credential", GET="ticket_credential"),
            route("tickets/<uuid:ticket_id>/credential/reissue", POST="ticket_credential_reissue"),
            # Issue 319: the owner's refund terms for an event, and the buyer's refund requests.
            route("organizers/<uuid:organizer_id>/events/<uuid:event_id>/refund-terms", PUT="event_refund_terms_set"),
            route("orders/<uuid:order_id>/refund-request", POST="refund_request"),
            route("refunds/<uuid:refund_id>", GET="refund_get"),
            # Audit BE-20 / MB-07: the event's refund terms for a buyer. Audit BE-05: the buyer's ticket disputes.
            route("events/<uuid:event_id>/refund-terms", GET="event_refund_terms_get"),
            route("tickets/<uuid:ticket_id>/disputes", POST="ticket_dispute_open"),
            route("ticket-disputes", GET="ticket_dispute_list"),
        ]
    if enabled("event_admin"):
        routes += [
            route("admin/event-grants", GET="grant_list", POST="grant_create"),
            route("admin/event-grants/<uuid:grant_id>", DELETE="grant_revoke"),
            route("admin/organizers/verification", GET="review_queue"),
            route("admin/organizers/verification/<uuid:case_id>", GET="review_case"),
            route("admin/organizers/verification/<uuid:case_id>/claim", POST="review_claim"),
            route("admin/organizers/verification/<uuid:case_id>/decision", POST="review_decide"),
            route("admin/organizers/<uuid:organizer_id>/restrict", POST="organizer_restrict"),
            route("admin/organizers/<uuid:organizer_id>/suspend", POST="organizer_suspend"),
            route("admin/organizers/<uuid:organizer_id>/restore", POST="organizer_restore"),
            route("admin/events/review", GET="event_review_queue"),
            route("admin/events/review/<uuid:revision_id>", GET="event_review_case"),
            route("admin/events/review/<uuid:revision_id>/claim", POST="event_review_claim"),
            route("admin/events/review/<uuid:revision_id>/decision", POST="event_review_decide"),
            route("admin/events/<uuid:event_id>/suspend", POST="event_suspend"),
            route("admin/events/<uuid:event_id>/restore", POST="event_restore"),
            route("admin/events/<uuid:event_id>/cancel", POST="event_staff_cancel"),
            route("admin/tickets/<uuid:ticket_id>", GET="ticket_staff_get"),
            route("admin/tickets/<uuid:ticket_id>/revoke", POST="ticket_revoke"),
            route("admin/refunds", GET="refund_review_queue"),
            route("admin/refunds/<uuid:refund_id>", GET="refund_review_case"),
            route("admin/refunds/<uuid:refund_id>/claim", POST="refund_review_claim"),
            route("admin/refunds/<uuid:refund_id>/decision", POST="refund_review_decide"),
            route("admin/disputes", GET="dispute_review_queue"),
            route("admin/disputes/<uuid:dispute_id>", GET="dispute_review_case"),
            route("admin/disputes/<uuid:dispute_id>/claim", POST="dispute_review_claim"),
            route("admin/disputes/<uuid:dispute_id>/decision", POST="dispute_review_decide"),
        ]
    return routes
