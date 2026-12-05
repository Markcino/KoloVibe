"""Identity-owned preferences and privacy request receipts.

`preferences` is the legacy pair of switches over the FP-NT category matrix (notifications.py). No personal-data
deletion is performed here; review is in privacy_review.py. The account
retrieves its own completed access export here (`export`), re-authenticated, until it expires (access_export.py).
"""
import uuid

from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import access_export, notifications, privacy_lifecycle_policy, privacy_recovery_rules
from .accounts import (LOGIN_LIMIT, LOGIN_WINDOW, _body, _consume_reauthentication, _email_field, _error,
                       _locked_account, _reauthenticate_password, _session_for_access, _throttle_key)
from .models import Account, LoginSession, LoginThrottle, NotificationPreferences, PrivacyRequest
from .retention import maybe_purge
from .security_audit import record


def _preferences(row):
    """The legacy pair of switches, derived from the FP-NT category matrix (notifications.legacy_flags)."""
    return notifications.legacy_flags(row)


def _request(row):
    return {"id": str(row.id), "kind": row.kind, "status": row.status,
            "created_at": row.created_at.isoformat()}


@require_POST
def preferences(request):
    try:
        data = _body(request, {"access_token", "operation", "email_notifications", "push_notifications"})
        if data.get("operation") not in {"get", "patch"}:
            raise ValueError
        if data["operation"] == "get":
            if set(data) != {"access_token", "operation"}:
                raise ValueError
        elif (set(data) != {"access_token", "operation", "email_notifications", "push_notifications"}
              or type(data["email_notifications"]) is not bool
              or type(data["push_notifications"]) is not bool):
            raise ValueError
        session = _session_for_access(data["access_token"])
    except (ValueError, KeyError, TypeError):
        return _error("Invalid preferences")
    if session is None:
        return _error("Unauthorized", 401)
    if data["operation"] == "get":
        return JsonResponse(_preferences(NotificationPreferences.objects.filter(
            account_id=session.account_id).first()))
    with transaction.atomic():
        if _locked_account(session) is None:
            return _error("Unauthorized", 401)
        row, _ = NotificationPreferences.objects.select_for_update().get_or_create(
            account_id=session.account_id)
        notifications.apply_legacy_flags(row, data["email_notifications"], data["push_notifications"])
        row.save()
        record("account.preferences_updated", session.account_id)
    return JsonResponse(_preferences(row))


@require_POST
def privacy_requests(request):
    try:
        data = _body(request, {"access_token", "operation", "kind", "id", "current_password", "reauth_token"})
        if data.get("operation") not in {"list", "create", "export"}:
            raise ValueError
        if data["operation"] == "list":
            if set(data) != {"access_token", "operation"}:
                raise ValueError
        else:
            if data["operation"] == "create" and ("id" in data or data["kind"] not in PrivacyRequest.Kind.values):
                raise ValueError
            if data["operation"] == "export":
                # Retrieval of the account's own access export: the request id plus a fresh proof, like creation.
                if "kind" in data or not isinstance(data["id"], str):
                    raise ValueError
                data["id"] = str(uuid.UUID(data["id"]))
            if not {"current_password", "reauth_token"} & set(data):
                raise ValueError
            for field, minimum in (("current_password", 1), ("reauth_token", 32)):
                if field in data and (not isinstance(data[field], str)
                                      or not minimum <= len(data[field]) <= 128):
                    raise ValueError
        session = _session_for_access(data["access_token"])
    except (ValueError, KeyError, TypeError):
        return _error("Invalid privacy request")
    if session is None:
        return _error("Unauthorized", 401)
    if data["operation"] == "list":
        rows = PrivacyRequest.objects.filter(account_id=session.account_id).order_by("-created_at", "-id")[:40]
        return JsonResponse({"items": [_request(row) for row in rows]})
    with transaction.atomic():
        account = _locked_account(session)
        if account is None:
            return _error("Unauthorized", 401)
        if "reauth_token" in data:
            # A supplied token always takes precedence; never fall back after a bad proof.
            if not _consume_reauthentication(account, session, data["reauth_token"]):
                record("account.reauthentication_failed", account.id)
                return _error("Reauthentication failed")
        else:
            error = _reauthenticate_password(account, data["current_password"])
            if error is not None:
                return error
            record("account.reauthenticated", account.id)
        if data["operation"] == "export":
            status, body = access_export.retrieve(account, data["id"], timezone.now())
            if status != 200:
                record("account.privacy_export_denied", account.id)
            return JsonResponse(body, status=status)
        if PrivacyRequest.objects.filter(
            account=account, kind=data["kind"],
            status__in=PrivacyRequest.OPEN,
        ).exists():
            return JsonResponse({"detail": "An open request already exists", "code": "request_open"}, status=409)
        now = timezone.now()
        lifecycle_policy = None
        if data["kind"] == PrivacyRequest.Kind.DELETION:
            try:
                lifecycle_policy = privacy_lifecycle_policy.require_lifecycle()
            except (privacy_lifecycle_policy.InvalidPolicy, privacy_lifecycle_policy.PolicyRefused):
                pass
        row = PrivacyRequest.objects.create(
            account=account,
            kind=data["kind"],
            lifecycle_policy_id=lifecycle_policy.policy_id if lifecycle_policy else "",
            lifecycle_started_at=now if lifecycle_policy else None,
        )
        notifications.privacy_notice(record("account.privacy_request_received", account.id), row)
        if lifecycle_policy is not None:
            account.is_active = False
            account.privacy_deactivation_request_id = row.id
            account.save(update_fields=["is_active", "privacy_deactivation_request_id"])
            LoginSession.objects.filter(account=account, revoked_at__isnull=True).update(revoked_at=now)
            record("account.privacy_lifecycle_started", account.id)
    return JsonResponse(_request(row), status=201)


@require_POST
def privacy_recovery(request):
    """Recover a still-open reversible deletion request using an inactive account's password."""
    try:
        data = _body(request, {"email", "current_password", "request_id"})
        email = _email_field(data)
        password, request_id = data["current_password"], data["request_id"]
        if (not isinstance(password, str) or not 1 <= len(password) <= 128
                or not isinstance(request_id, str)):
            raise ValueError
        request_id = str(uuid.UUID(request_id))
    except (ValueError, KeyError, TypeError, UnicodeError, ValidationError):
        return _error("Invalid recovery request")

    now = timezone.now()
    maybe_purge()
    key = _throttle_key(email, request.META.get("REMOTE_ADDR", ""))
    with transaction.atomic():
        throttle, _ = LoginThrottle.objects.select_for_update().get_or_create(
            key=key, defaults={"window_started_at": now})
        if now - throttle.window_started_at >= LOGIN_WINDOW:
            throttle.failures = 0
            throttle.window_started_at = now
        if throttle.failures >= LOGIN_LIMIT:
            record("account.privacy_recovery_denied")
            return _error("Too many recovery attempts", 429)

        item = (PrivacyRequest.objects.select_for_update()
                .filter(pk=request_id, account__email=email).first())
        if item is None:
            account = Account.objects.filter(email=email).first()
            if account is None or not account.check_password(password):
                throttle.failures += 1
                throttle.save(update_fields=["failures", "window_started_at"])
                record("account.privacy_recovery_denied", account.id if account is not None else None)
                return _error("Recovery unavailable", 401)
            throttle.failures += 1
            throttle.save(update_fields=["failures", "window_started_at"])
            record("account.privacy_recovery_denied", account.id)
            return _error("Recovery unavailable", 401)

        account = Account.objects.select_for_update().get(pk=item.account_id)
        if account.email != email or not account.check_password(password):
            throttle.failures += 1
            throttle.save(update_fields=["failures", "window_started_at"])
            record("account.privacy_recovery_denied", account.id)
            return _error("Recovery unavailable", 401)

        decision = privacy_recovery_rules.plan_owner_recovery(
            authenticated_account_id=account.id,
            request_account_id=item.account_id,
            request_kind=item.kind,
            request_status=item.status,
            decline_code=item.decline_code,
            request_id=item.id,
            deactivation_request_id=account.privacy_deactivation_request_id,
            request_created_at=item.created_at,
            lifecycle_policy_id=item.lifecycle_policy_id,
            lifecycle_started_at=item.lifecycle_started_at,
            now=now,
        )
        if not decision.allowed or account.is_active:
            throttle.failures += 1
            throttle.save(update_fields=["failures", "window_started_at"])
            record("account.privacy_recovery_denied", account.id)
            return JsonResponse(
                {"detail": "Recovery unavailable", "code": "recovery_unavailable"}, status=409)

        PrivacyRequest.objects.filter(pk=item.pk).update(
            status=decision.request_status,
            decline_code=decision.decline_code,
            decided_at=now,
            recovered_at=now,
        )
        account.is_active = True
        account.privacy_deactivation_request_id = None
        account.save(update_fields=["is_active", "privacy_deactivation_request_id"])
        throttle.failures = 0
        throttle.save(update_fields=["failures", "window_started_at"])
        record("account.privacy_recovery_succeeded", account.id)
        item.refresh_from_db()

    return JsonResponse({"status": "recovered", "request": _request(item)})
