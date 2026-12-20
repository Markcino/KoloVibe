"""Finance staff API (issues 314 and 317; DEC-P2-30 P6 and P7): the internal HTTP path to the grant and period-close
functions in service/authority.py and service/periods.py.

Only the Gateway may call it (service_auth.py CALLER_PATHS), and only behind the Gateway's `finance` capability, which
is closed by default and has no staging capability. The Gateway authenticates the session at Identity, requires an
MFA administrator with a verified email, binds the actor from the session, and for a write consumes the person's
Identity step-up proof for this exact purpose, resource and action digest before it forwards anything. This module
re-validates every field of the signed envelope and still lets authority.py and periods.py decide: the administrator
and MFA rule, the step-up binding (recomputed here from the command Finance itself builds), the Finance grant,
the two-administrator grant change and the two-person period close.

Writes need an Idempotency-Key. The first successful answer is stored (FinanceStaffIdempotency) in the same
transaction as the effect; a retry by the same administrator with the same key and command gets that answer again,
with no new proof and no second effect. A different command under the same key is refused (409). A refusal is not
stored, so it can be retried with a new proof. Every request counts against a per-administrator budget (429).

Nothing here moves money, creates a live grant, closes a live book's period or authorizes a payout.
"""
import hashlib
import hmac
import json
import logging
import re
from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import authority, ledger, periods, policy, step_up_attestation
from .models import FinanceGrantChange, FinanceStaffAttempt, FinanceStaffIdempotency, Period

logger = logging.getLogger(__name__)
MAX_BODY = 4096
ENVELOPE = {"actor_id", "role", "mfa_verified", "email_verified", "idempotency_key", "origin", "data", "step_up"}
PROOF = {"account_id", "purpose", "resource_id", "action_digest"}
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
DIGEST = re.compile(r"[0-9a-f]{64}")
CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")  # the DOC-205 reason_code form, within authority.REASON_MAX
LIMIT = re.compile(r"[1-9][0-9]{0,2}")
# Abuse-control budget per administrator: an engineering security default, the same starting value as the Events
# and Business `admin` budget (DR-BZ-22), not a product policy value. Attempts count, successful or not.
BUDGET = (300, timedelta(hours=1))

# operation -> (write, allowed data fields). Every field of a write is required; read fields are optional.
OPERATIONS = {
    "staff_grant_list": (False, {"include_revoked", "limit"}),
    "staff_grant_change_list": (False, {"limit"}),
    "staff_grant_change_request": (True, {"action", "account_id", "grant", "environment", "reason_code"}),
    "staff_grant_change_decide": (True, {"change_id", "outcome", "request_digest"}),
    "staff_period_list": (False, {"book_id", "limit"}),
    "staff_period_close_request": (True, {"period_id"}),
    "staff_period_close_approve": (True, {"period_id"}),
}
PATHS = tuple(f"/internal/finance/{name}" for name in OPERATIONS)

# Refusal code -> HTTP status. Anything not named is a 403: an unknown refusal never becomes a success.
STATUS = {
    "invalid_request": 400, "change_unknown": 404, "period_unknown": 404,
    "change_pending": 409, "grant_exists": 409, "exclusive_grant_conflict": 409, "payee_conflict": 409,
    "grant_not_held": 409, "change_decided": 409, "request_changed": 409, "period_not_calendar_month": 409,
    "close_lag_not_elapsed": 409, "period_not_open": 409, "period_closed": 409, "close_not_requested": 409,
    "period_close_unapproved": 409,
}


class Invalid(ValueError):
    pass


def _error(status, code, detail="Finance staff request refused"):
    return JsonResponse({"detail": detail, "code": code}, status=status)


def _hmac(*parts):
    return hmac.new(settings.SECRET_KEY.encode(), "\0".join(parts).encode(), hashlib.sha256).hexdigest()


def _uuid(value):
    if not isinstance(value, str):
        raise Invalid
    try:
        parsed = UUID(value)
    except ValueError:
        raise Invalid from None
    if str(parsed) != value.lower():
        raise Invalid
    return parsed


def _limit(data):
    raw = data.get("limit", "100")
    if not isinstance(raw, str) or not LIMIT.fullmatch(raw) or not 1 <= int(raw) <= 100:
        raise Invalid
    return int(raw)


def _envelope(body):
    envelope = json.loads(body)
    if not isinstance(envelope, dict) or set(envelope) != ENVELOPE:
        raise Invalid
    if (not isinstance(envelope["role"], str) or type(envelope["mfa_verified"]) is not bool
            or type(envelope["email_verified"]) is not bool or not isinstance(envelope["data"], dict)
            or (envelope["idempotency_key"] is not None and not isinstance(envelope["idempotency_key"], str))
            or (envelope["origin"] is not None and (not isinstance(envelope["origin"], str)
                                                     or len(envelope["origin"]) > 45))):
        raise Invalid
    actor = _uuid(envelope["actor_id"])
    raw = envelope["step_up"]
    step_up = attestation = None
    if raw is not None:
        if isinstance(raw, dict) and "attestation" in raw:
            raw = dict(raw)
            attestation = raw.pop("attestation")
        if (not isinstance(raw, dict) or set(raw) != PROOF or not isinstance(raw["purpose"], str)
                or not isinstance(raw["action_digest"], str) or not DIGEST.fullmatch(raw["action_digest"])):
            raise Invalid
        if _uuid(raw["account_id"]) != actor:  # the Gateway attests the proof of the person making the request
            raise Invalid
        step_up = {"account_id": str(actor), "purpose": raw["purpose"],
                   "resource_id": None if raw["resource_id"] is None else str(_uuid(raw["resource_id"])),
                   "action_digest": raw["action_digest"]}
    if step_up is not None:
        # SEC-02 (ADR-SEC-002): Identity, not only the Gateway, must have attested this step-up, role and MFA state.
        step_up_attestation.verify(attestation, step_up, role=envelope["role"], mfa_verified=envelope["mfa_verified"])
    proof = authority.StaffProof(actor, envelope["role"], envelope["mfa_verified"], step_up)
    return proof, envelope


def _lock(key):
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", [f"finance-staff:{key}"])


def _allow(actor_id):
    """Count one attempt; False when the administrator is over budget for the trailing window."""
    limit, window = BUDGET
    key = _hmac("finance-staff-budget", str(actor_id))
    now = timezone.now()
    with transaction.atomic():
        _lock(key)
        if FinanceStaffAttempt.objects.filter(key_digest=key, attempted_at__gt=now - window).count() >= limit:
            return False
        FinanceStaffAttempt.objects.create(key_digest=key, attempted_at=now)
    return True


# ---- operations: each returns (status, body) or raises a refusal ------------------------------------------------
def _grant_list(proof, data):
    include = data.get("include_revoked", "false")
    if include not in ("true", "false"):
        raise Invalid
    rows = authority.list_grants(proof, include_revoked=include == "true", limit=_limit(data))
    return 200, {"items": rows, "next_cursor": None}


def _grant_change_list(proof, data):
    return 200, {"items": authority.list_pending_changes(proof, limit=_limit(data)), "next_cursor": None}


def _grant_change_request(proof, data):
    if (not isinstance(data["action"], str) or not isinstance(data["grant"], str)
            or not isinstance(data["reason_code"], str) or not CODE.fullmatch(data["reason_code"])
            or not isinstance(data["environment"], str)):
        raise Invalid
    change = authority.request_change(proof, action=data["action"], account_id=_uuid(data["account_id"]),
                                      grant=data["grant"], reason_code=data["reason_code"],
                                      environment=data["environment"])
    return 202, authority.change_view(change)


def _grant_change_decide(proof, data):
    if (not isinstance(data["outcome"], str) or not isinstance(data["request_digest"], str)
            or not DIGEST.fullmatch(data["request_digest"])):
        raise Invalid
    change = authority.decide_change(proof, _uuid(data["change_id"]), outcome=data["outcome"],
                                     request_digest=data["request_digest"])
    return 202, authority.change_view(FinanceGrantChange.objects.select_related("decision").get(pk=change.pk))


def _period_list(proof, data):
    book = data.get("book_id")
    rows = periods.list_periods(proof, None if book is None else _uuid(book), limit=_limit(data))
    return 200, {"items": rows, "next_cursor": None}


def _period_view(period):
    period = Period.objects.select_related("close_request", "close_approval").get(pk=period.pk)
    return periods.period_view(period, policy.period_rules())


def _period_close_request(proof, data):
    return 202, _period_view(periods.request_close(proof, _uuid(data["period_id"])))


def _period_close_approve(proof, data):
    return 202, _period_view(periods.approve_close(proof, _uuid(data["period_id"])))


HANDLERS = {
    "staff_grant_list": _grant_list, "staff_grant_change_list": _grant_change_list,
    "staff_grant_change_request": _grant_change_request, "staff_grant_change_decide": _grant_change_decide,
    "staff_period_list": _period_list, "staff_period_close_request": _period_close_request,
    "staff_period_close_approve": _period_close_approve,
}


def _write(operation, proof, envelope, data):
    key = envelope["idempotency_key"]
    if key is None or not KEY.fullmatch(key):
        return _error(400, "idempotency_key_required")
    lookup = {"actor_id": proof.actor_id, "operation": operation,
              "key_digest": _hmac("finance-staff-idempotency", key)}
    payload = hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    def replay(record):
        if record.payload_digest != payload:
            return _error(409, "idempotency_conflict")
        return JsonResponse(record.body, status=record.status)

    try:
        with transaction.atomic():
            record = FinanceStaffIdempotency.objects.filter(**lookup).first()
            if record is not None:
                return replay(record)  # the stored answer: no proof is needed and no effect is applied again
            status, body = HANDLERS[operation](proof, data)
            FinanceStaffIdempotency.objects.create(**lookup, payload_digest=payload, status=status, body=body)
            return JsonResponse(body, status=status)
    except IntegrityError:  # a concurrent first request with this key won; its stored answer is the answer
        record = FinanceStaffIdempotency.objects.filter(**lookup).first()
        if record is None:
            raise
        return replay(record)


@csrf_exempt
@never_cache
@require_POST
def dispatch(request, operation):
    if getattr(request, "service_caller", None) != "gateway":
        return _error(403, "caller_not_allowed")
    if operation not in OPERATIONS:
        return _error(404, "not_found")
    write, fields = OPERATIONS[operation]
    try:
        if request.GET or len(request.body) > MAX_BODY:
            raise Invalid
        proof, envelope = _envelope(request.body)
        data = envelope["data"]
        if set(data) - fields or (write and set(data) != fields):
            raise Invalid
    except step_up_attestation.Unattested:
        return _error(403, "step_up_required")
    except (Invalid, ValueError, TypeError, UnicodeError):
        return _error(400, "invalid_request")
    # DOC-205: an MFA administrator with a verified email. authority.py re-checks the role and MFA on every call.
    if proof.role != authority.ADMINISTRATOR or proof.mfa_verified is not True:
        return _error(403, "administrator_mfa_required")
    if envelope["email_verified"] is not True:
        return _error(403, "verified_email_required")
    try:
        if not _allow(proof.actor_id):
            return _error(429, "rate_limited", "Too many requests")
        if write:
            return _write(operation, proof, envelope, data)
        status, body = HANDLERS[operation](proof, data)
        return JsonResponse(body, status=status)
    except Invalid:
        return _error(400, "invalid_request")
    except (authority.AuthorityRefused, periods.PeriodRefused, ledger.LedgerError) as refused:
        code = getattr(refused, "code", None) or (refused.args[0] if refused.args else "refused")
        return _error(STATUS.get(code, 403), code if isinstance(code, str) and CODE.fullmatch(code) else "refused")
    except policy.PolicyUnavailable:
        return _error(503, "policy_unavailable", "Finance policy unavailable")
    except DatabaseError:
        logger.error("Finance database unavailable")
        return _error(503, "service_unavailable", "Finance service unavailable")
