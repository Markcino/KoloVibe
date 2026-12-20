"""Events routes (and the shared endpoint for membership-scoped domain services): authenticate, gate and forward. All Events rules, validation and authorization live in the
Events service (one implementation); the Gateway adds nothing a second copy could drift from.

The Gateway validates the session with Identity (live, never cached), requires a verified email or an MFA session
where the operation says so, bounds the request, refuses path/body id collisions, binds the actor from the session
(never from the request), signs the call and returns a bounded JSON object. It reuses the Business forwarding
helpers rather than keeping a second copy.

Step-up (Decision G): for the operations in STEP_UP the Gateway consumes the person's X-Step-Up-Token at Identity
with the request's own access token, the DOC-205 operationId as the purpose, the path id as the resource and the
action digest of the exact command it forwards, and attests only what Identity verified. A proof for another
operation, object, command, session or person is refused before anything is forwarded. For every other operation a
client-sent X-Step-Up-Token is never trusted or forwarded. Every Events operation that requires a proof is in
STEP_UP (audit BE-01 and BE-05); without a proof the request is forwarded unattested and Events answers 403
step_up_required.
"""
import hashlib
import json
from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.cache import never_cache

from .accounts import _bearer, _client_origin, _invoke
from .admin_reads import principal
from .business import STEP_UP_HEADER, _data, _forward, _optional_session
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
    "ticket_staff_get": ("staff", True, ()),  # issue 320: the version a revocation names; fraud_review grant
    "ticket_revoke": ("staff", True, ()),  # issue 320: fraud_review grant, MFA and step-up, checked by Events
    "checkin_staff_assign": ("customer", False, ()),
    "checkin_staff_remove": ("customer", False, ("account_id",)),  # DELETE carries no body: the member is a query
    "checkin": ("customer", False, ()),
    "checkin_summary": ("customer", False, ()),
    # The caller's own active check-in assignments (a check-in-only member finds the events they scan).
    "checkin_assignment_list_mine": ("customer", False, ("cursor", "limit")),
    # Issue 319 (DEC-P2-27 O2): refund terms (organizer owner), buyer refunds and staff refund review.
    "event_refund_terms_set": ("customer", False, ()),
    "refund_request": ("customer", False, ()),
    "refund_get": ("customer", False, ()),
    "refund_review_queue": ("staff", True, ("cursor", "limit", "delivery")),  # delivery=failed: audit BE-06
    "refund_review_case": ("staff", True, ()),
    "refund_review_claim": ("staff", True, ()),
    "refund_review_decide": ("staff", True, ()),
    # Audit BE-20 / MB-07: the refund terms a buyer reads before and after buying.
    "event_refund_terms_get": ("customer", False, ()),
    # Audit BE-05 (issue 319 slice B): the buyer's ticket disputes and staff dispute review (dispute_review grant).
    "ticket_dispute_open": ("customer", False, ()),
    "ticket_dispute_list": ("customer", False, ("cursor", "limit")),
    "dispute_review_queue": ("staff", True, ("cursor", "limit", "assignment")),
    "dispute_review_case": ("staff", True, ()),
    "dispute_review_claim": ("staff", True, ()),
    "dispute_review_decide": ("staff", True, ()),
}
PRIVILEGED = ("administrator", "staff")

# Decision G: Events operations whose step-up proof the Gateway attests -> (DOC-205 operationId, which is the Identity
# purpose, and the path id that is the proof's resource). Whether a proof is required stays the Events rule.
# A resource of None means the purpose names no object (Identity EVENTS_PURPOSES False): the grant list and create.
# Member changes are bound to the organizer, as Events requires (services/events/service/organizers.py).
STEP_UP = {
    "member_update": ("p2_patch_organizers_id_members_member", "organizer_id"),
    "member_remove": ("p2_delete_organizers_id_members_member", "organizer_id"),
    "organizer_close": ("p2_post_organizers_id_close", "organizer_id"),
    "event_cancel": ("p2_post_organizers_id_events_event_cancel", "event_id"),
    "organizer_restrict": ("p2_post_admin_organizers_id_restrict", "organizer_id"),
    "organizer_suspend": ("p2_post_admin_organizers_id_suspend", "organizer_id"),
    "organizer_restore": ("p2_post_admin_organizers_id_restore", "organizer_id"),
    "event_suspend": ("p2_post_admin_events_id_suspend", "event_id"),
    "event_restore": ("p2_post_admin_events_id_restore", "event_id"),
    "event_staff_cancel": ("p2_post_admin_events_id_cancel", "event_id"),
    "grant_list": ("p2_get_admin_event_grants", None),
    "grant_create": ("p2_post_admin_event_grants", None),
    "grant_revoke": ("p2_delete_admin_event_grants_id", "grant_id"),
    "ticket_revoke": ("p2_post_admin_tickets_id_revoke", "ticket_id"),
    "refund_review_claim": ("p2_post_admin_refunds_id_claim", "refund_id"),
    "refund_review_decide": ("p2_post_admin_refunds_id_decision", "refund_id"),
    "dispute_review_decide": ("p2_post_admin_disputes_id_decision", "dispute_id"),
}


def action_digest(operation_id, command):
    """The Events action digest (services/events/service/step_up.py; Identity step_up.ACTION_BOUND): the SHA-256 of
    the canonical JSON of {"operation": <operationId>, "command": <the forwarded data, path ids included>}."""
    canonical = json.dumps({"operation": operation_id, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _step_up(request, service, table, operation, ids, data, actor_id):
    """None when the operation attests nothing or no proof was sent; the attestation; or a JsonResponse refusal.

    The proof is consumed at Identity for this session, purpose, resource and exact command. Identity's answer must
    name exactly those and the person making this request, or nothing is forwarded."""
    if operation not in table:
        return None  # a client-sent token for any other operation is never trusted or forwarded
    raw = request.headers.get(STEP_UP_HEADER)
    if raw is None:
        return None
    if not 32 <= len(raw) <= 128:
        return _error("Invalid request", 400)
    purpose, resource_field = table[operation]
    token = _bearer(request)
    if token is None:
        return _error("Unauthorized", 401)
    resource = None if resource_field is None else str(UUID(str(ids[resource_field])))
    digest = action_digest(purpose, data)
    result = _invoke("/internal/auth/step-up/consume", {
        "access_token": token, "step_up_token": raw, "purpose": purpose, "audience": service,
        "resource_id": resource, "action_digest": digest}, {200})
    if result.status_code != 200:
        if result.status_code in (401, 403):
            return _error("Step-up required", 403) if result.status_code == 403 else result
        return _error("Identity unavailable", 503)
    try:
        payload = json.loads(result.content)
        if payload != {"account_id": payload.get("account_id"), "purpose": purpose, "resource_id": resource,
                       "action_digest": digest}:
            raise ValueError
        account = str(UUID(payload["account_id"]))
    except (ValueError, TypeError, AttributeError):
        return _error("Identity unavailable", 503)
    if account != actor_id:  # the proof must belong to the person making this request
        return _error("Step-up required", 403)
    return {"purpose": purpose, "resource_id": resource, "action_digest": digest}


def domain_endpoint(service, operations_table, step_up_table=None):
    """Build the one Gateway view for a membership-scoped domain service (Events, Advertising).

    `operations_table` maps operation -> (who, verified_email, allowed query parameters); `step_up_table` maps the
    operations whose Identity step-up proof the Gateway attests -> (purpose, resource path id, or None when the
    purpose names no resource).
    """
    step_up_table = step_up_table or {}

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
        proof = _step_up(request, service, step_up_table, operation, ids, data, actor[0])
        if isinstance(proof, JsonResponse):
            return proof
        return _forward(operation, actor[0], actor[1], mfa=who in PRIVILEGED, verified=verified, key=key,
                        data=data, origin=_client_origin(request), step_up=proof, service=service)
    return endpoint


events_endpoint = domain_endpoint("events", OPERATIONS, STEP_UP)
