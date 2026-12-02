"""Events routes: authenticate, gate and forward. All Events rules, validation and authorization live in the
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
from .business import _data, _forward
from .creator_onboarding import authenticated_actor
from .responses import error_response as _error

# operation -> (who, verified_email, allowed query parameters). "customer": a signed-in non-privileged account;
# "administrator": an MFA administrator session (the service re-checks the role and MFA).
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
}


@never_cache
def events_endpoint(request, operations, **ids):
    """`operations` maps an HTTP method to an Events operation name for this route."""
    operation = operations.get(request.method)
    if operation is None:
        response = _error("Method not allowed", 405)
        response["Allow"] = ", ".join(sorted(operations))
        return response
    who, verified, query = OPERATIONS[operation]
    key = request.headers.get("Idempotency-Key")
    if key is not None and not 16 <= len(key) <= 128:
        return _error("Invalid request", 400)
    if who == "administrator":
        actor = principal(request)
        if not isinstance(actor, JsonResponse) and actor[1] != "administrator":
            return _error("Forbidden", 403)
    else:
        actor = authenticated_actor(request, require_verified_email=verified)
    if isinstance(actor, JsonResponse):
        return actor
    try:
        data = _data(request, query, {name: str(value) for name, value in ids.items()})
    except (ValueError, TypeError, UnicodeError):
        return _error("Invalid request", 400)
    return _forward(operation, actor[0], actor[1], mfa=who == "administrator", verified=verified, key=key, data=data,
                    origin=_client_origin(request), step_up=None, service="events")
