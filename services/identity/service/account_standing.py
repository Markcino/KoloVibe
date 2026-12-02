"""FP-CM (CM-R-020): the account standing of one comment author, for a moderator reviewing an assigned comment case.

The Gateway calls this only after Moderation has confirmed that the reviewer is assigned to the report and has
resolved the author from the comment, so the caller never chooses the account freely. It returns one word and
nothing else about the person. Each read is audited. Creator measures (warned, restricted, suspended) are Creators'
to report and are combined by the Gateway.
"""

import uuid

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .accounts import _body, _error, _locked_account, _session_for_access
from .mfa import PRIVILEGED, privileged_enabled
from .models import Account, PrivacyRequest
from .security_audit import record


def standing(account_id):
    """`erased` once a deletion is approved (the account is closed and being erased), `suspended` for any other
    deactivated account, otherwise `active`. An unknown account is `erased`: rows are kept after erasure, so an id
    that resolves to nothing was never a live author."""
    account = Account.objects.filter(pk=account_id).only("id", "is_active").first()
    if account is None or PrivacyRequest.objects.filter(
            account_id=account_id, kind=PrivacyRequest.Kind.DELETION,
            status__in=(PrivacyRequest.Status.PROCESSING, PrivacyRequest.Status.COMPLETED)).exists():
        return "erased"
    return "active" if account.is_active else "suspended"


@never_cache
@require_POST
def lookup(request):
    if getattr(request, "service_caller", None) != "gateway":
        return _error("Forbidden", 403)
    try:
        data = _body(request, {"access_token", "account_id"})
        if set(data) != {"access_token", "account_id"}:
            raise ValueError
    except (ValueError, TypeError, UnicodeError):
        return _error("Invalid standing request")
    with transaction.atomic():
        # Authority first, so a caller without it learns nothing about the account.
        session = _session_for_access(data.get("access_token"))
        reviewer = _locked_account(session) if session is not None else None
        if reviewer is None:
            return _error("Invalid session", 401)
        if reviewer.role not in PRIVILEGED or not privileged_enabled() or session.mfa_verified_at is None:
            record("account.standing_read_denied", reviewer.id)
            return _error("Moderator sign-in with MFA required", 403)
        try:
            account_id = uuid.UUID(data["account_id"]) if isinstance(data["account_id"], str) else None
        except ValueError:
            account_id = None
        if account_id is None:
            return _error("Invalid standing request")
        result = standing(account_id)
        record("account.standing_read", reviewer.id)
    return JsonResponse({"account_id": str(account_id), "standing": result})
