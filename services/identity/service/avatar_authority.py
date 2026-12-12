"""D-10 profile photos: Identity's answer to Content for the `avatar_profile` image purpose (DEC-P2-27 O7).

Content never decides who may change a profile photo. Before it issues an avatar upload intent it asks this view
whether the actor may edit the subject now, and binds the image to the revision returned. Only Content may call it,
over the signed internal client; the actor id comes from Content's own live-session check, never from a client.

The rule is deliberately narrow: a person may change only their own photo, while their account is active, their email
is verified and no deletion is in progress. Anything else is a plain "not allowed", which Content turns into 404.
"""
import uuid

from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .account_standing import standing
from .accounts import _body, _error
from .models import Account


def decision(actor_id, subject_id):
    """(allowed, subject_revision) for this actor editing this subject's photo; the revision only when allowed."""
    if actor_id != subject_id:
        return False, None
    account = Account.objects.filter(pk=subject_id).only(
        "id", "is_active", "email_verified_at", "avatar_revision").first()
    if account is None or account.email_verified_at is None or standing(subject_id) != "active":
        return False, None
    return True, account.avatar_revision


@never_cache
@require_POST
def authority(request):
    if getattr(request, "service_caller", None) != "content":
        return _error("Forbidden", 403)
    try:
        data = _body(request, {"purpose", "actor_id", "subject_id"})
        if set(data) != {"purpose", "actor_id", "subject_id"} or data["purpose"] != "avatar_profile":
            raise ValueError("Invalid request")
        actor_id, subject_id = uuid.UUID(data["actor_id"]), uuid.UUID(data["subject_id"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return _error("Invalid request", 400)
    allowed, revision = decision(actor_id, subject_id)
    body = {"allowed": allowed}
    if allowed:
        body["subject_revision"] = revision
    return JsonResponse(body)
