"""FP-NT: the account that owns a creator profile, for the services whose notification-context reads must resolve a
creator to its account (owner decision of 2 December 2026: owners ask Creators).

Engagement and Content alone may call it, signed. The answer holds two ids and nothing else; a profile erased under
DEC-P2-12 that is kept only for its enforcement measures answers 404, so an erased person is never a recipient.
"""
import json
import uuid

from django.db import DatabaseError
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import CreatorProfile

CALLERS = frozenset({"engagement", "content"})


@never_cache
@require_POST
def notification_recipient(request):
    if getattr(request, "service_caller", None) not in CALLERS:
        return JsonResponse({"detail": "Forbidden", "code": "forbidden"}, status=403)
    try:
        if request.GET or len(request.body) > 256:
            raise ValueError
        data = json.loads(request.body)
        if not isinstance(data, dict) or set(data) != {"creator_id"} or not isinstance(data["creator_id"], str):
            raise ValueError
        creator_id = uuid.UUID(data["creator_id"])
    except (ValueError, TypeError, UnicodeError):
        return JsonResponse({"detail": "Invalid request", "code": "invalid_request"}, status=400)
    try:
        profile = CreatorProfile.objects.filter(id=creator_id).only("id", "user_id", "handle").first()
    except DatabaseError:
        return JsonResponse({"detail": "Creators service unavailable", "code": "unavailable"}, status=503)
    if profile is None or profile.handle == f"erased-{profile.id.hex}":
        return JsonResponse({"detail": "Not found", "code": "not_found"}, status=404)
    return JsonResponse({"creator_id": str(profile.id), "account_id": str(profile.user_id)})
