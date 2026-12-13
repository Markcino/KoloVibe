"""Events routes (and the shared endpoint for membership-scoped domain services): authenticate, gate and forward. All Events rules, validation and authorization live in the
Events service (one implementation); the Gateway adds nothing a second copy could drift from.

The Gateway validates the session with Identity (live, never cached), requires a verified email or an MFA session
where the operation says so, bounds the request, refuses path/body id collisions, binds the actor from the session
(never from the request), signs the call and returns a bounded JSON object. It reuses the Business forwarding
helpers rather than keeping a second copy.

Step-up (Decision G): Identity does not yet issue Events proofs bound to an action digest, so the Gateway attests
none and the Events service refuses every step-up operation with 403 step_up_required. A client-sent
X-Step-Up-Token is never trusted or forwarded here.
"""
from django.http import JsonResponse
from django.views.decorators.cache import never_cache

from .accounts import _client_origin
from .admin_reads import principal
from .business import _data, _forward, _optional_session
from .creator_onboarding import authenticated_actor
from .responses import error_response as _error

# operation -> (who, verified_email, allowed query parameters). "public": anyone, signed in or not (the Business
# public-route rule: no credential is anonymous, a credential that is sent must be valid); "customer": a signed-in
# non-privileged account; "administrator": an MFA administrator session; "staff": an MFA moderator or administrator session (the service
# re-checks the role, MFA, verified email and any grant).
OPERATIONS = {
    "organizer_register": ("customer", True, ()),
    "organizer_list_mine": ("customer", False, ("cursor", "limit")),
    "organizer_get": ("customer", False, ()),
    "organizer_update": ("customer", False, ()),
    "organizer_dashboard": ("customer", False, ()),
    "member_list": ("customer", False, ("cursor", "limit")),
    "invitation_create": ("customer", False, ()),
    "invitation_revoke": ("customer", False, ()),
    "invitation_redeem": ("customer", True, ()),
    "member_update": ("customer", False, ()),
    "member_remove": ("customer", False, ()),
    "organizer_close": ("customer", False, ()),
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
    "organizer_restrict": ("staff", True, ()),
    "organizer_suspend": ("staff", True, ()),
    "organizer_restore": ("staff", True, ()),
    "venue_list": ("customer", False, ("cursor", "limit")),
    "venue_create": ("customer", False, ()),
    "venue_update": ("customer", False, ()),
    "event_list": ("customer", False, ("cursor", "limit")),
    "event_create": ("customer", False, ()),
    "event_get": ("customer", False, ()),
    "event_update": ("customer", False, ()),
    "revision_list": ("customer", False, ("cursor", "limit")),
    "revision_get": ("customer", False, ()),
    "event_submit": ("customer", False, ()),
    "event_withdraw": ("customer", False, ()),
    "event_publish": ("customer", False, ()),
    "event_unpublish": ("customer", False, ()),
    "event_review_queue": ("staff", True, ("cursor", "limit", "assignment")),
    "event_review_case": ("staff", True, ()),
    "event_review_claim": ("staff", True, ()),
    "event_review_decide": ("staff", True, ()),
    "event_cancel": ("customer", False, ()),
    "event_suspend": ("staff", True, ()),
    "event_restore": ("staff", True, ()),
    "event_staff_cancel": ("staff", True, ()),
    "public_event_list": ("public", False, ("q", "category", "county", "from", "to", "cursor", "limit")),
    "public_event_get": ("public", False, ()),
    "event_category_list": ("public", False, ("cursor", "limit")),
    "ticket_type_list": ("customer", False, ("cursor", "limit")),
    "ticket_type_create": ("customer", False, ()),
    "ticket_type_update": ("customer", False, ()),
    "ticket_type_pause": ("customer", False, ()),
    "public_ticket_type_list": ("public", False, ("cursor", "limit")),
    "reservation_create": ("customer", True, ()),
    "reservation_get": ("customer", False, ()),
    "reservation_release": ("customer", False, ()),
    "order_create": ("customer", True, ()),
    "order_list": ("customer", False, ("cursor", "limit")),
    "order_get": ("customer", False, ()),
    "order_cancel": ("customer", False, ()),
    "organizer_order_list": ("customer", False, ("cursor", "limit")),
    # E6: a buyer's own tickets; the organizer team's check-in staff; online scans by the team or assigned staff.
    "ticket_list": ("customer", False, ("cursor", "limit")),
    "ticket_get": ("customer", False, ()),
    "ticket_credential": ("customer", False, ()),
    "ticket_credential_reissue": ("customer", False, ()),
    "ticket_revoke": ("staff", True, ()),  # issue 320: fraud_review grant, MFA and step-up, checked by Events
    "checkin_staff_assign": ("customer", False, ()),
    "checkin_staff_remove": ("customer", False, ("account_id",)),  # DELETE carries no body: the member is a query
    "checkin": ("customer", False, ()),
    "checkin_summary": ("customer", False, ()),
}
PRIVILEGED = ("administrator", "staff")


def domain_endpoint(service, operations_table):
    """Build the one Gateway view for a membership-scoped domain service (Events, Advertising).

    `operations_table` maps operation -> (who, verified_email, allowed query parameters).
    """
    @never_cache
    def endpoint(request, operations, **ids):
        """`operations` maps an HTTP method to the service operation name for this route."""
        operation = operations.get(request.method)
        if operation is None:
            response = _error("Method not allowed", 405)
            response["Allow"] = ", ".join(sorted(operations))
            return response
        who, verified, query = operations_table[operation]
        key = request.headers.get("Idempotency-Key")
        if key is not None and not 16 <= len(key) <= 128:
            return _error("Invalid request", 400)
        if who in PRIVILEGED:
            actor = principal(request, require_verified_email=verified)
            if who == "administrator" and not isinstance(actor, JsonResponse) and actor[1] != "administrator":
                return _error("Forbidden", 403)
        elif who == "public":  # no credential is anonymous; a credential that is sent must be valid
            actor = _optional_session(request)
            if not isinstance(actor, JsonResponse):
                actor = actor[:2]
        else:
            actor = authenticated_actor(request, require_verified_email=verified)
        if isinstance(actor, JsonResponse):
            return actor
        try:
            data = _data(request, query, {name: str(value) for name, value in ids.items()})
        except (ValueError, TypeError, UnicodeError):
            return _error("Invalid request", 400)
        return _forward(operation, actor[0], actor[1], mfa=who in PRIVILEGED, verified=verified, key=key,
                        data=data, origin=_client_origin(request), step_up=None, service=service)
    return endpoint


events_endpoint = domain_endpoint("events", OPERATIONS)
