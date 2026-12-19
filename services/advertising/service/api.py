"""Internal operation dispatcher: the only HTTP surface of the Advertising service.

The Gateway authenticates the caller against Identity and forwards a signed envelope; this service re-validates
every field, applies per-object authorization (authz.py) before validating the body, throttles, replays idempotent
results, and returns only allowlisted shapes. Nothing in the envelope names authority except the gateway-attested
actor, role, MFA and email state, and (Decision G) a step-up attestation.
"""
import hashlib
import hmac
import json
import logging
import re
from dataclasses import dataclass, field

from django.conf import settings
from django.db import DatabaseError, IntegrityError, transaction
from django.http import HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache

from . import authz, throttle
from .errors import ApiError
from .models import IdempotencyRecord
from .validation import uuid_text

logger = logging.getLogger(__name__)
ENVELOPE = {"actor_id", "role", "mfa_verified", "email_verified", "idempotency_key", "origin", "data", "step_up"}
PROOF = {"purpose", "resource_id", "action_digest"}
ANONYMOUS = "anonymous"  # a public read with no session; the Gateway sends the nil actor and no MFA, email or proof
NIL_ACTOR = "00000000-0000-0000-0000-000000000000"
DIGEST = re.compile(r"[0-9a-f]{64}")
KEY_PATTERN = re.compile(r"[A-Za-z0-9_-]{16,128}")
MAX_BODY = 8192
OPERATIONS = {}


@dataclass
class Context:
    actor_id: object
    role: str
    mfa_verified: bool
    email_verified: bool
    idempotency_key: str | None
    origin: str | None = None
    step_up: dict | None = None

    @property
    def throttle_key(self):
        """Who a request is counted against: the signed-in account, else the (Gateway-vouched) client address."""
        return "ip:" + (self.origin or "unknown") if self.role == ANONYMOUS else str(self.actor_id)


@dataclass
class Result:
    status: int
    body: dict | None
    secret: dict = field(default_factory=dict)  # returned once, never stored or replayed


@dataclass
class Operation:
    name: str
    handler: object
    roles: tuple
    mfa: bool
    verified_email: bool
    idempotent: bool
    budget: str | None
    member_roles: tuple | None = None  # advertiser roles entitled to the advertiser named in `data`
    secret_once: bool = False  # the answer carries a one-time secret: a replay is refused, never re-issued
    # Object entitlement decided before the body, the idempotency key or a replay is looked at, for operations whose
    # advertiser is not named in `data` (check-in resolves it from the event). The callback receives the
    # authenticated context and raises before replay.
    authorize: object = None


def operation(name, *, roles, mfa=False, verified_email=False, idempotent=False, budget=None, member_roles=None,
              secret_once=False, authorize=None):
    def register(handler):
        OPERATIONS[name] = Operation(name, handler, tuple(roles), mfa, verified_email, idempotent, budget,
                                     None if member_roles is None else tuple(member_roles), secret_once, authorize)
        return handler
    return register


def _error(status, detail, code):
    return JsonResponse({"detail": detail, "code": code}, status=status)


def _respond(result, extra=None):
    if result.status == 204:
        return HttpResponse(status=204)
    return JsonResponse({**result.body, **(extra or {})}, status=result.status)


def _digest(*parts):
    return hmac.new(settings.SECRET_KEY.encode(), "\0".join(parts).encode(), hashlib.sha256).hexdigest()


def _run(op, ctx, data):
    if not op.idempotent:
        return op.handler(ctx, data), {}
    if ctx.idempotency_key is None or not KEY_PATTERN.fullmatch(ctx.idempotency_key):
        raise ApiError(400, "A valid Idempotency-Key is required", "idempotency_key_required")
    key = _digest("idem", ctx.idempotency_key)
    payload = hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    lookup = {"actor_id": ctx.actor_id, "operation": op.name, "key_digest": key}

    def replay(record):
        if record.payload_digest != payload:
            raise ApiError(409, "Idempotency-Key was used with a different request", "idempotency_conflict")
        if op.secret_once:  # DOC-205: the code is shown once; a replay omits it and says so
            raise ApiError(409, "The one-time secret is no longer available", "invitation_secret_unavailable")
        return Result(record.status, record.body), {}

    try:
        with transaction.atomic():
            record = IdempotencyRecord.objects.select_for_update().filter(**lookup).first()
            if record is not None:
                return replay(record)
            result = op.handler(ctx, data)
            IdempotencyRecord.objects.create(**lookup, payload_digest=payload, status=result.status,
                                             body=result.body or {})
            return result, result.secret
    except IntegrityError:  # a concurrent first request won the key; its recorded result is the answer
        record = IdempotencyRecord.objects.filter(**lookup).first()
        if record is None:
            raise
        return replay(record)


def _proof(raw):
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) != PROOF:
        raise ValueError
    purpose, resource, digest = raw["purpose"], raw["resource_id"], raw["action_digest"]
    if not isinstance(purpose, str) or not 1 <= len(purpose) <= 64:
        raise ValueError
    if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
        raise ValueError
    return {"purpose": purpose, "resource_id": None if resource is None else str(uuid_text(resource)),
            "action_digest": digest}


def _context(body):
    envelope = json.loads(body)
    if not isinstance(envelope, dict) or set(envelope) != ENVELOPE:
        raise ValueError
    key = envelope["idempotency_key"]
    if (type(envelope["mfa_verified"]) is not bool or type(envelope["email_verified"]) is not bool
            or not isinstance(envelope["role"], str) or not isinstance(envelope["data"], dict)
            or (key is not None and not isinstance(key, str))
            or (envelope["origin"] is not None and (not isinstance(envelope["origin"], str)
                                                     or len(envelope["origin"]) > 45))
            or (envelope["role"] == ANONYMOUS) != (envelope["actor_id"] == NIL_ACTOR)
            or (envelope["role"] == ANONYMOUS and (envelope["mfa_verified"] or envelope["email_verified"]
                                                   or envelope["step_up"] is not None))):
        raise ValueError
    return Context(uuid_text(envelope["actor_id"]), envelope["role"], envelope["mfa_verified"],
                   envelope["email_verified"], key, envelope["origin"], _proof(envelope["step_up"])), envelope["data"]


@never_cache
def dispatch(request, operation):
    if request.method != "POST":
        return _error(405, "Method not allowed", "method_not_allowed")
    if getattr(request, "service_caller", None) != "gateway":
        return _error(403, "Forbidden", "forbidden")
    op = OPERATIONS.get(operation)
    if op is None:
        return _error(404, "Not found", "not_found")
    try:
        if request.GET or len(request.body) > MAX_BODY:
            raise ValueError
        ctx, data = _context(request.body)
    except (ValueError, TypeError, UnicodeError, ApiError):
        return _error(400, "Invalid request", "invalid_request")
    if ctx.role not in op.roles or (op.mfa and not ctx.mfa_verified):
        return _error(403, "Forbidden", "forbidden")
    if op.verified_email and not ctx.email_verified:
        return _error(403, "Verified email required", "verified_email_required")
    try:
        if op.budget and not throttle.allow(op.budget, ctx.throttle_key):
            return _error(429, "Too many requests", "rate_limited")
        if op.member_roles is not None:  # entitlement is decided before the body or key is validated
            authz.gate(ctx.actor_id, data, op.member_roles)
        if op.authorize is not None:
            op.authorize(ctx, data)
        result, secret = _run(op, ctx, data)
        return _respond(result, secret)
    except ApiError as error:
        return _error(error.status, error.detail, error.code)
    except DatabaseError:
        logger.error("Advertising database unavailable")
        return _error(503, "Advertising service unavailable", "service_unavailable")


from . import advertisers, appeals, billing, campaign_enforcement, campaigns, creatives, delivery, enforcement, fraud_review, grants, measurement, review, verification  # noqa: E402,F401  (registers the operations)
