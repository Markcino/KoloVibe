"""FP-NT notifications, owned by Identity (GD-03 option (a)): inbox, preferences, devices and delivery.

One delivery path (NT-R-001): producers name an event and a recipient; `enqueue` creates the inbox item once per
(event id, recipient, template key) and queues one delivery per enabled channel; `dispatch_due` hands queued
deliveries to the providers in `notification_providers`, the only module that talks to FCM or SMTP.

Titles are generic template text (NT-R-006). Nothing private is stored in an inbox item: the app opens the typed
target under the target's own authorization (NT-R-009). Security items and account-and-safety inbox items cannot be
turned off (NT-R-004); security email is mandatory. Marketing is never sent: the owner approved NT-D2 (a), no
marketing notifications until legal review, so the marketing category cannot be enabled at all here.

Values marked [OWNER VALUE] in FP-NT were accepted at the recommended values for development (NT-D3). They are
settings, never constants buried in code: NOTIFICATIONS_INBOX_DAYS, NOTIFICATIONS_MAX_PUSH_PER_HOUR.
"""
import hashlib
import json
import uuid
from datetime import UTC, datetime, time as clock, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, connection, transaction
from django.db.models import Count, Min, Q
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from .delivery_policy import MAX_DELIVERY_ATTEMPTS, backoff_delay
from .models import (Account, IdempotencyRecord, LoginSession, Notification, NotificationControl,
                     NotificationDelivery, NotificationDevice, NotificationPreferences)
from .security_audit import record

CATEGORIES = ("security", "account_safety", "activity", "transactional", "marketing")
CHANNELS = ("inbox", "push", "email")
SENT_CHANNELS = ("push", "email")
# Category defaults (FP-NT section 4). Marketing is off and cannot be turned on (NT-D2).
CATEGORY_DEFAULTS = {
    "security": {"inbox": True, "push": False, "email": True},
    "account_safety": {"inbox": True, "push": True, "email": True},
    "activity": {"inbox": True, "push": True, "email": False},
    "transactional": {"inbox": True, "push": True, "email": True},
    "marketing": {"inbox": False, "push": False, "email": False},
}
MANDATORY = {("security", "inbox"), ("security", "email"), ("account_safety", "inbox")}
QUIET_CATEGORIES = {"activity", "marketing"}        # NT-R-010: transactional and security ignore quiet hours
RATE_LIMITED_CATEGORIES = {"activity", "marketing"}  # NT-R-011: excess activity push goes to the inbox only


class Template:
    def __init__(self, category, title, channels, version=1):
        self.category, self.title, self.channels, self.version = category, title, frozenset(channels), version


# The versioned template registry (NT-R-013). English only; titles are generic and never name another person.
TEMPLATES = {
    "NT-MOD-OUTCOME": Template("account_safety", "A moderation decision was made", ("inbox", "push")),
    "NT-CR-MEASURE": Template("account_safety", "There is an update on your creator account",
                              ("inbox", "push", "email")),
    "NT-PV-REQUEST": Template("account_safety", "There is an update on your privacy request", ("inbox", "email")),
    "NT-SEC": Template("security", "There was a security change on your account", ("inbox", "email")),
    "NT-CR-UPLOAD": Template("activity", "There is an update on your video", ("inbox", "push")),
    "NT-EN-FOLLOW": Template("activity", "You have a new follower", ("inbox",)),
    "NT-CM": Template("activity", "There is new activity on a comment", ("inbox", "push")),
    "NT-BZ": Template("activity", "There is an update for your business", ("inbox", "push")),
    "NT-EV": Template("transactional", "There is an update on your event or ticket", ("inbox", "push", "email")),
    "NT-FN": Template("transactional", "There is an update on your earnings", ("inbox", "email")),
    "NT-AD": Template("transactional", "There is an update on your campaign", ("inbox", "email")),
    "NT-MKT": Template("marketing", "News from KoloVibe", ("push", "email")),
}
TARGET_TYPES = {"video", "creator", "creator_measure", "comment", "report", "appeal", "business_inquiry",
                "business_review", "business_verification", "event", "order", "ticket", "payment", "refund",
                "payout", "statement", "campaign", "account_security", "privacy_request"}
CONTROL_CHANNELS = ("push", "email")
MANDATORY_TEMPLATES = {"NT-SEC"}  # a security notice is never switched off, not even by an administrator
PAGE = 20
MAX_PAGE = 100
CURSOR_SALT = "kolovibe.identity.notifications.cursor.v1"
IDEMPOTENCY_HOURS = 24
# DEC-P2-24 O-E04-3 adopts DEC-P2-21's ten-attempt/full-jitter bounds for provider delivery too.
MAX_ATTEMPTS = MAX_DELIVERY_ATTEMPTS


def inbox_days():
    return int(getattr(settings, "NOTIFICATIONS_INBOX_DAYS", 90))


def max_push_per_hour():
    return int(getattr(settings, "NOTIFICATIONS_MAX_PUSH_PER_HOUR", 10))


def control_key(template_key):
    return template_key.lower().replace("-", "_")


TEMPLATE_CONTROLS = {control_key(key): key for key in TEMPLATES}


# ---------------------------------------------------------------- preferences

def effective(row):
    """The per-category channel matrix: stored choices over the defaults, with mandatory channels forced on."""
    stored = row.categories if row is not None and isinstance(row.categories, dict) else {}
    result = {}
    for category in CATEGORIES:
        values = dict(CATEGORY_DEFAULTS[category])
        for channel in CHANNELS:
            if type(stored.get(category, {}).get(channel)) is bool:
                values[channel] = stored[category][channel]
            if (category, channel) in MANDATORY:
                values[channel] = True
            if category == "marketing":
                values[channel] = False
        result[category] = values
    return result


def preferences_view(row):
    matrix = effective(row)
    quiet = row.quiet_hours if row is not None and row.quiet_hours else {"enabled": False}
    return {"categories": [{"category": category, **matrix[category]} for category in CATEGORIES],
            "quiet_hours": quiet, "version": row.version if row is not None else 1}


def _hhmm(value):
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        raise ValueError
    return clock(int(value[:2]), int(value[3:]))


def parse_preferences(data):
    """Validate a full P2Preferences body. Raises ValueError with a code for anything the contract rejects."""
    categories, version = data.get("categories"), data.get("version")
    if (not isinstance(categories, list) or len(categories) > 20 or type(version) is not int or version < 1
            or set(data) - {"categories", "quiet_hours", "version"}):
        raise ValueError("invalid_preferences")
    seen, stored = set(), {}
    for item in categories:
        if (not isinstance(item, dict) or set(item) != {"category", *CHANNELS}
                or item["category"] not in CATEGORIES or item["category"] in seen
                or any(type(item[channel]) is not bool for channel in CHANNELS)):
            raise ValueError("invalid_preferences")
        seen.add(item["category"])
        for channel in CHANNELS:
            if (item["category"], channel) in MANDATORY and not item[channel]:
                raise ValueError("mandatory_channel")
            if item["category"] == "marketing" and item[channel]:
                raise ValueError("marketing_unavailable")
        stored[item["category"]] = {channel: item[channel] for channel in CHANNELS}
    quiet = data.get("quiet_hours", None)
    if quiet is not None:
        if not isinstance(quiet, dict) or type(quiet.get("enabled")) is not bool:
            raise ValueError("invalid_preferences")
        if quiet["enabled"]:
            if set(quiet) != {"enabled", "timezone", "start", "end"} or not isinstance(quiet["timezone"], str) \
                    or not 1 <= len(quiet["timezone"]) <= 64:
                raise ValueError("invalid_preferences")
            try:
                ZoneInfo(quiet["timezone"])
                start, end = _hhmm(quiet["start"]), _hhmm(quiet["end"])
            except (ZoneInfoNotFoundError, ValueError, TypeError):
                raise ValueError("invalid_quiet_hours") from None
            if start == end:
                raise ValueError("invalid_quiet_hours")
        elif set(quiet) - {"enabled", "timezone", "start", "end"}:
            raise ValueError("invalid_preferences")
    return stored, quiet


def _quiet_window(row):
    quiet = row.quiet_hours if row is not None else {}
    if not isinstance(quiet, dict):
        raise ValueError("invalid_quiet_hours")
    if quiet == {}:  # the model's default means quiet hours are off
        return None
    parse_preferences({"categories": [], "version": 1, "quiet_hours": quiet})
    if not quiet["enabled"]:
        return None
    return ZoneInfo(quiet["timezone"]), _hhmm(quiet["start"]), _hhmm(quiet["end"])


def _inside_quiet(window, now):
    zone, start, end = window
    local = now.astimezone(zone).time().replace(second=0, microsecond=0)
    return start <= local < end if start < end else local >= start or local < end


def in_quiet_hours(row, now):
    window = _quiet_window(row)
    return window is not None and _inside_quiet(window, now)


def quiet_resume_at(row, now):
    """The next real eligible minute, or None if delivery is allowed now.

    Walk real UTC minutes, not guessed local end datetimes: a configured end may be skipped by a spring transition
    or occur twice in autumn. A validated start != end defines an open interval each local day, so this reaches
    that interval even across an offset transition. No provider, database or network call occurs in this loop.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("invalid_quiet_hours")
    window = _quiet_window(row)
    if window is None or not _inside_quiet(window, now):
        return None
    candidate = now.astimezone(UTC).replace(second=0, microsecond=0) + timedelta(minutes=1)
    while _inside_quiet(window, candidate):
        candidate += timedelta(minutes=1)
    return candidate


def legacy_flags(row):
    """The pre-FP-NT `me/preferences` switches, derived from the matrix: optional push or email for any category."""
    matrix = effective(row)
    optional = ("account_safety", "activity", "transactional")
    return {"email_notifications": any(matrix[c]["email"] for c in optional),
            "push_notifications": any(matrix[c]["push"] for c in (*optional, "security"))}


def apply_legacy_flags(row, email, push):
    """The legacy switches set the optional email and push channels of every non-marketing category at once."""
    stored = effective(row)
    for category in ("account_safety", "activity", "transactional"):
        stored[category]["email"], stored[category]["push"] = email, push
    stored["security"]["push"] = push
    row.categories = {category: stored[category] for category in CATEGORIES if category != "marketing"}
    row.email_notifications, row.push_notifications = email, push
    row.version += 1


# ---------------------------------------------------------------- creation

def _controls():
    return {row.key: row.enabled for row in NotificationControl.objects.all()}


def enqueue(account_id, key, event_id, target=None, now=None, source_context=None):
    """Within the caller's transaction: create the inbox item once and queue one delivery per enabled channel.

    Returns the item, the existing item for a redelivered event, or None when nothing is created (unknown or erased
    account, disabled template, marketing). `target` is {"type", "id", "context"} or None.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("Create a notification in the same transaction as its cause")
    template = TEMPLATES[key]
    event_id = uuid.UUID(str(event_id))
    if target is not None:
        if (not isinstance(target, dict) or target.get("type") not in TARGET_TYPES
                or set(target) - {"type", "id", "context"}):
            raise ValueError("Invalid notification target")
        uuid.UUID(str(target["id"]))
    if template.category == "marketing":
        return None
    account = Account.objects.filter(pk=account_id, is_active=True).first()
    if account is None:
        return None
    controls = _controls()
    if not controls.get(control_key(key), True) and key not in MANDATORY_TEMPLATES:
        return None
    existing = Notification.objects.filter(event_id=event_id, account=account, key=key).first()
    if existing is not None:
        return existing
    now = now or timezone.now()
    row = NotificationPreferences.objects.filter(account=account).first()
    matrix = effective(row)[template.category]
    try:
        with transaction.atomic():
            item = Notification.objects.create(
                account=account, key=key, category=template.category, template_version=template.version,
                event_id=event_id, title=template.title, created_at=now,
                target_type=target["type"] if target else "", target_id=target["id"] if target else None,
                target_context=dict(target.get("context", {})) if target else {},
                source_context=source_context or {},
                # The item exists for deduplication and push deep links even when the person hid this category's
                # inbox; it is simply never listed.
                deleted_at=None if matrix["inbox"] else now)
    except IntegrityError:
        return Notification.objects.get(event_id=event_id, account=account, key=key)
    for channel in SENT_CHANNELS:
        if channel in template.channels and matrix[channel]:
            NotificationDelivery.objects.create(notification=item, channel=channel, created_at=now,
                                                next_attempt_at=now)
    return item


def security_notice(event, account_id):
    """NT-SEC from an Identity security event (password changed or reset, MFA enrolled). The event id deduplicates."""
    return enqueue(account_id, "NT-SEC", event.id, {"type": "account_security", "id": str(event.id), "context": {}})


def privacy_notice(event, request):
    """NT-PV-REQUEST when a privacy request changes state; the target is the request, opened under its own checks."""
    return enqueue(request.account_id, "NT-PV-REQUEST", event.id,
                   {"type": "privacy_request", "id": str(request.id), "context": {}})


# ---------------------------------------------------------------- dispatch

def _retry(delivery, now, reason):
    delivery.reason = reason
    if delivery.attempts >= MAX_ATTEMPTS:
        delivery.state, delivery.finished_at = NotificationDelivery.State.FAILED, now
    else:
        delivery.next_attempt_at = now + timedelta(seconds=backoff_delay(delivery.attempts))


def _finish(delivery, state, now, reason=""):
    delivery.state, delivery.finished_at, delivery.reason = state, now, reason


def live_devices(account_id, now):
    return NotificationDevice.objects.filter(account_id=account_id, session__revoked_at__isnull=True,
                                             session__expires_at__gt=now, session__account__is_active=True)


def _defer_quiet(delivery, item, now):
    if delivery.channel != "push" or item.category not in QUIET_CATEGORIES:
        return False
    try:
        resume = quiet_resume_at(NotificationPreferences.objects.filter(account_id=item.account_id).first(), now)
    except (ValueError, TypeError, KeyError):
        _finish(delivery, NotificationDelivery.State.FAILED, now, "invalid_quiet_hours")
        return True
    if resume is None:
        return False
    delivery.next_attempt_at, delivery.reason, delivery.finished_at = resume, "quiet_hours", None
    return True


def _push(delivery, item, providers, now):
    # Time may have entered quiet hours during the owner lookup. No provider attempt was made in that case.
    if _defer_quiet(delivery, item, now):
        delivery.attempts -= 1
        return
    if item.category in RATE_LIMITED_CATEGORIES:
        sent = NotificationDelivery.objects.filter(
            notification__account_id=item.account_id, notification__category__in=RATE_LIMITED_CATEGORIES,
            channel="push", state=NotificationDelivery.State.DELIVERED,
            finished_at__gt=now - timedelta(hours=1)).count()
        if sent >= max_push_per_hour():
            return _finish(delivery, NotificationDelivery.State.SUPPRESSED, now, "rate_limited")
    devices = list(live_devices(item.account_id, now))
    if not devices:
        return _finish(delivery, NotificationDelivery.State.SUPPRESSED, now, "no_device")
    outcomes = []
    for device in devices:
        outcome = providers.push.send(device.token, device.platform, item.title,
                                      {"notification_id": str(item.id), "key": item.key})
        if outcome == "invalid_token":
            device.delete()
        outcomes.append(outcome)
    if "ok" in outcomes:
        return _finish(delivery, NotificationDelivery.State.DELIVERED, now)
    if "transient" in outcomes:
        return _retry(delivery, now, "provider_unavailable")
    return _finish(delivery, NotificationDelivery.State.SUPPRESSED, now, "no_device")


def _email(delivery, item, providers, now):
    account = Account.objects.filter(pk=item.account_id, is_active=True).first()
    if account is None:
        return _finish(delivery, NotificationDelivery.State.SUPPRESSED, now, "account_inactive")
    outcome = providers.email.send(account.email, item.title)
    if outcome == "ok":
        return _finish(delivery, NotificationDelivery.State.DELIVERED, now)
    return _retry(delivery, now, "provider_unavailable")


def _delivery_rejection(item, channel):
    """Current local controls; called again after the potentially slow owner lookup."""
    suppressed, failed = NotificationDelivery.State.SUPPRESSED, NotificationDelivery.State.FAILED
    if not Account.objects.filter(pk=item.account_id, is_active=True).exists():
        return suppressed, "account_inactive"
    controls = _controls()
    if not controls.get(channel, True):
        return suppressed, "channel_disabled"
    if item.key not in TEMPLATES or item.category != TEMPLATES[item.key].category:
        return failed, "invalid_template"
    if not controls.get(control_key(item.key), True) and item.key not in MANDATORY_TEMPLATES:
        return suppressed, "template_disabled"
    preferences = NotificationPreferences.objects.filter(account_id=item.account_id).first()
    if (channel not in SENT_CHANNELS or channel not in TEMPLATES[item.key].channels
            or not effective(preferences)[item.category][channel]):
        return suppressed, "preference_disabled"
    return None


def _lock_push_recipient(account_id):
    """Serialize a recipient's push decision and outcome across workers (NT-R-011).

    Delivery-row locks alone do not coordinate two different notices for the same account. A transaction-scoped,
    namespaced PostgreSQL advisory lock covers the rate check, provider call and recorded outcome together. Other
    recipients proceed independently. SQLite is the local test profile; concurrent acceptance uses PostgreSQL.
    """
    if connection.vendor == "postgresql":
        key = int.from_bytes(hashlib.sha256(("identity.notification.push\0" + str(account_id)).encode()).digest()[:8],
                             byteorder="big", signed=True)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [key])


def dispatch_due(providers, limit=100, now=None):
    """Hand a bounded batch of due deliveries to the providers. Returns counts by resulting state."""
    from .notification_intake import ContractViolation, TransientError, delivery_allowed

    counts = {}
    fixed_now = now
    due_at = now or timezone.now()
    due = list(NotificationDelivery.objects.filter(state=NotificationDelivery.State.QUEUED, next_attempt_at__lte=due_at)
               .order_by("next_attempt_at", "id").values_list("id", flat=True)[:limit])
    for ident in due:
        with transaction.atomic():
            # Use the same order as preference updates: recipient lock, then delivery row. Holding the row while
            # waiting for the recipient would deadlock against a preference update that wakes queued holds.
            candidate = (NotificationDelivery.objects.filter(pk=ident, state=NotificationDelivery.State.QUEUED)
                         .values_list("channel", "notification__account_id").first())
            if candidate is None:
                continue
            if candidate[0] == "push":
                _lock_push_recipient(candidate[1])
            delivery = (NotificationDelivery.objects.select_for_update(skip_locked=True)
                        .filter(pk=ident, state=NotificationDelivery.State.QUEUED, next_attempt_at__lte=due_at).first())
            if delivery is None:
                continue
            item = delivery.notification
            if (delivery.channel, item.account_id) != candidate:
                continue
            now = fixed_now or timezone.now()
            rejection = _delivery_rejection(item, delivery.channel)
            if rejection:
                delivery.attempts += 1
                _finish(delivery, rejection[0], now, rejection[1])
            elif _defer_quiet(delivery, item, now):
                pass
            else:
                delivery.attempts += 1
                try:
                    allowed = delivery_allowed(item, now=now)
                except TransientError:
                    _retry(delivery, fixed_now or timezone.now(), "source_unavailable")
                except ContractViolation:
                    _finish(delivery, NotificationDelivery.State.FAILED, now, "source_context_invalid")
                else:
                    now = fixed_now or timezone.now()
                    if not allowed:
                        _finish(delivery, NotificationDelivery.State.SUPPRESSED, now, "recipient_not_authorized")
                    else:
                        rejection = _delivery_rejection(item, delivery.channel)
                        if rejection:
                            _finish(delivery, rejection[0], now, rejection[1])
                        elif delivery.channel == "push":
                            _push(delivery, item, providers, now)
                        else:
                            _email(delivery, item, providers, now)
            delivery.save(update_fields=["state", "reason", "attempts", "next_attempt_at", "finished_at"])
            counts[delivery.state] = counts.get(delivery.state, 0) + 1
    return counts


def purge_expired(now=None):
    """Inbox items older than the inbox window (NT-R-003) are removed with their deliveries."""
    now = now or timezone.now()
    removed, _ = Notification.objects.filter(created_at__lt=now - timedelta(days=inbox_days())).delete()
    IdempotencyRecord.objects.filter(created_at__lt=now - timedelta(hours=IDEMPOTENCY_HOURS)).delete()
    return removed


def erase(account):
    """Within the erasure transaction (NT-R-015): inbox items, deliveries, devices and replay records go."""
    for model in (Notification, NotificationDevice, IdempotencyRecord):
        model.objects.filter(account=account).delete()


def export_part(account, limit):
    """Access export (NT-R-015): the person's inbox items and devices, never a push token."""
    return {
        "notifications": [{"key": row.key, "title": row.title, "created_at": row.created_at.isoformat(),
                           "read_at": row.read_at.isoformat() if row.read_at else None}
                          for row in Notification.objects.filter(account=account, deleted_at__isnull=True)
                          .order_by("created_at")[:limit]],
        "notification_devices": [{"platform": row.platform, "app_version": row.app_version, "locale": row.locale,
                                  "registered_at": row.registered_at.isoformat()}
                                 for row in NotificationDevice.objects.filter(account=account)
                                 .order_by("registered_at")[:limit]],
    }


# ---------------------------------------------------------------- idempotency

def _request_hash(operation, body):
    return hashlib.sha256(json.dumps([operation, body], sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def idempotent(account, operation, key, body, apply):
    """Within the caller's transaction and account lock: replay the stored answer for a repeated key, refuse a
    different request under the same key, otherwise apply and store. `apply` returns (status, body)."""
    if not isinstance(key, str) or not 1 <= len(key) <= 200:
        return 400, {"detail": "Idempotency-Key required", "code": "idempotency_key_required"}
    digest = _request_hash(operation, body)
    previous = IdempotencyRecord.objects.filter(account=account, operation=operation, key=key,
                                                created_at__gt=timezone.now() - timedelta(hours=IDEMPOTENCY_HOURS)
                                                ).first()
    if previous is not None:
        if previous.request_hash != digest:
            return 409, {"detail": "Idempotency key reused for a different request", "code": "idempotency_conflict"}
        return previous.status, previous.response
    IdempotencyRecord.objects.filter(account=account, operation=operation, key=key).delete()  # an expired record
    status, answer = apply()
    if status < 300:  # only an effect is replayed; a refusal can be retried under the same key
        IdempotencyRecord.objects.create(account=account, operation=operation, key=key, request_hash=digest,
                                         status=status, response=answer)
    return status, answer


# ---------------------------------------------------------------- views

def _answer(status, body):
    if status == 204:
        return HttpResponse(status=204)
    return JsonResponse(body, status=status)


def _fail(code, status=400, detail=None):
    return JsonResponse({"detail": detail or code.replace("_", " ").capitalize(), "code": code}, status=status)


def _target(item):
    if not item.target_type or item.target_id is None:
        return None
    return {"type": item.target_type, "id": str(item.target_id), "context": item.target_context}


def item_view(item):
    return {"id": str(item.id), "key": item.key, "created_at": item.created_at.isoformat(),
            "read_at": item.read_at.isoformat() if item.read_at else None, "title": item.title,
            "target": _target(item)}


def _visible(account):
    return Notification.objects.filter(account=account, deleted_at__isnull=True,
                                       created_at__gte=timezone.now() - timedelta(days=inbox_days()))


def _session(token):
    from .accounts import _session_for_access
    return _session_for_access(token) if isinstance(token, str) else None


def _locked(session):
    from .accounts import _locked_account
    return _locked_account(session)


def _uuid(value):
    if not isinstance(value, str):
        raise ValueError
    parsed = uuid.UUID(value)
    if str(parsed) != value:
        raise ValueError
    return parsed


def _parse_body(request, allowed):
    from .accounts import _body
    data = _body(request, allowed | {"access_token", "operation"})
    if not isinstance(data.get("operation"), str):
        raise ValueError
    return data


INBOX_FIELDS = {
    "list": {"cursor", "limit", "unread_only", "category"},
    "unread_count": set(),
    "get": {"id"},
    "read": {"id", "idempotency_key"},
    "read_all": {"through_created_at", "idempotency_key"},
    "delete": {"id", "idempotency_key"},
}


def _list(account, data):
    limit = data.get("limit", PAGE)
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE:
        raise ValueError
    rows = _visible(account)
    if data.get("unread_only") is True:
        rows = rows.filter(read_at__isnull=True)
    elif "unread_only" in data and data["unread_only"] is not False:
        raise ValueError
    if "category" in data:
        if data["category"] not in CATEGORIES:
            raise ValueError
        rows = rows.filter(category=data["category"])
    if data.get("cursor") is not None:
        if not isinstance(data["cursor"], str) or len(data["cursor"]) > 512:
            raise ValueError
        try:
            position = signing.loads(data["cursor"], salt=CURSOR_SALT + str(account.id))
            created, ident = parse_datetime(position["t"]), uuid.UUID(position["i"])
        except (signing.BadSignature, KeyError, TypeError, ValueError):
            raise ValueError from None
        if created is None:
            raise ValueError
        rows = rows.filter(Q(created_at__lt=created) | Q(created_at=created, id__lt=ident))
    page = list(rows.order_by("-created_at", "-id")[:limit + 1])
    cursor = None
    if len(page) > limit:
        page = page[:limit]
        cursor = signing.dumps({"t": page[-1].created_at.isoformat(), "i": str(page[-1].id)},
                               salt=CURSOR_SALT + str(account.id), compress=False)
    return {"items": [item_view(item) for item in page], "next_cursor": cursor}


@require_POST
def inbox(request):
    """NT-R-003: the signed-in account's own inbox. Every id is resolved within the account; another account's id
    answers 404 exactly like a missing one."""
    try:
        data = _parse_body(request, set().union(*INBOX_FIELDS.values()))
        operation = data["operation"]
        if operation not in INBOX_FIELDS or set(data) - {"access_token", "operation"} - INBOX_FIELDS[operation]:
            raise ValueError
        if "id" in INBOX_FIELDS[operation]:
            data["id"] = _uuid(data["id"])
    except (ValueError, KeyError, TypeError, UnicodeError):
        return _fail("invalid_request")
    session = _session(data.get("access_token"))
    if session is None:
        return _fail("unauthorized", 401)
    account = session.account
    try:
        if operation == "list":
            return JsonResponse(_list(account, data))
    except ValueError:
        return _fail("invalid_request")
    if operation == "unread_count":
        return JsonResponse({"unread_count": _visible(account).filter(read_at__isnull=True).count()})
    if operation == "get":
        item = _visible(account).filter(pk=data["id"]).first()
        return JsonResponse(item_view(item)) if item else _fail("not_found", 404)
    with transaction.atomic():
        account = _locked(session)
        if account is None:
            return _fail("unauthorized", 401)
        command = {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in data.items()
                   if k not in ("access_token", "idempotency_key")}

        def apply():
            now = timezone.now()
            if operation == "read_all":
                through = parse_datetime(data.get("through_created_at") or "") if isinstance(
                    data.get("through_created_at"), str) else None
                if through is None or through.tzinfo is None:
                    return 400, {"detail": "Invalid request", "code": "invalid_request"}
                updated = _visible(account).filter(read_at__isnull=True, created_at__lte=through).update(read_at=now)
                return 202, {"through_created_at": through.isoformat(), "read_at": now.isoformat(),
                             "updated_count": updated}
            item = _visible(account).select_for_update().filter(pk=data["id"]).first()
            if item is None:
                return 404, {"detail": "Not found", "code": "not_found"}
            if operation == "read":
                if item.read_at is None:
                    item.read_at = now
                    item.save(update_fields=["read_at"])
                return 202, {"notification_id": str(item.id), "read_at": item.read_at.isoformat()}
            item.deleted_at = now
            item.save(update_fields=["deleted_at"])
            return 204, None

        status, body = idempotent(account, "notifications." + operation, data.get("idempotency_key"), command, apply)
    return _answer(status, body)


@require_POST
def preferences(request):
    """NT-R-004 and NT-R-010: the per-category matrix and quiet hours, changed only at the observed version."""
    try:
        data = _parse_body(request, {"categories", "quiet_hours", "version", "idempotency_key"})
        if data["operation"] not in ("get", "put"):
            raise ValueError
        if data["operation"] == "get" and set(data) != {"access_token", "operation"}:
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeError):
        return _fail("invalid_preferences")
    session = _session(data.get("access_token"))
    if session is None:
        return _fail("unauthorized", 401)
    if data["operation"] == "get":
        return JsonResponse(preferences_view(NotificationPreferences.objects.filter(
            account_id=session.account_id).first()))
    body = {k: v for k, v in data.items() if k not in ("access_token", "operation", "idempotency_key")}
    try:
        stored, quiet = parse_preferences(body)
    except ValueError as error:
        return _fail(str(error))
    with transaction.atomic():
        _lock_push_recipient(session.account_id)
        account = _locked(session)
        if account is None:
            return _fail("unauthorized", 401)

        def apply():
            row, _ = NotificationPreferences.objects.select_for_update().get_or_create(account=account)
            if body["version"] != row.version:
                return 409, {"detail": "Preferences changed since they were read", "code": "version_conflict"}
            merged = effective(row)
            merged.update({category: values for category, values in stored.items()})
            row.categories = {category: merged[category] for category in CATEGORIES if category != "marketing"}
            if quiet is not None:
                row.quiet_hours = quiet if quiet["enabled"] else {"enabled": False}
            flags = legacy_flags(row)
            row.email_notifications, row.push_notifications = flags["email_notifications"], flags["push_notifications"]
            row.version += 1
            row.save()
            if quiet is not None:
                NotificationDelivery.objects.filter(
                    notification__account=account, channel="push", notification__category__in=QUIET_CATEGORIES,
                    state=NotificationDelivery.State.QUEUED, reason="quiet_hours",
                ).update(next_attempt_at=timezone.now())
            record("account.preferences_updated", account.id)
            return 200, preferences_view(row)

        status, answer = idempotent(account, "notifications.preferences", data.get("idempotency_key"), body, apply)
    return _answer(status, answer)


def device_view(device):
    return {"id": str(device.id), "platform": device.platform, "state": "active",
            "registered_at": device.registered_at.isoformat()}


def token_digest(token):
    from .accounts import _digest
    return _digest("push-token\0" + token)


@require_POST
def devices(request):
    """NT-R-005: register a push token against the calling session, or remove one of the account's devices.

    A token already held by another session or account moves to this session atomically (the device changed hands
    or signed in again); it is never shared between two rows."""
    try:
        data = _parse_body(request, {"token", "platform", "app_version", "locale", "device_id", "idempotency_key"})
        operation = data["operation"]
        if operation == "register":
            if (set(data) - {"access_token", "operation", "idempotency_key"}
                    != {"token", "platform", "app_version", "locale"}
                    or not isinstance(data["token"], str) or not 1 <= len(data["token"]) <= 4096
                    or data["platform"] not in ("android", "ios")
                    or not isinstance(data["app_version"], str) or len(data["app_version"]) > 40
                    or not isinstance(data["locale"], str) or len(data["locale"]) > 30):
                raise ValueError
        elif operation == "remove":
            if set(data) - {"access_token", "operation", "idempotency_key"} != {"device_id"}:
                raise ValueError
            data["device_id"] = _uuid(data["device_id"])
        else:
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeError):
        return _fail("invalid_device")
    session = _session(data.get("access_token"))
    if session is None:
        return _fail("unauthorized", 401)
    with transaction.atomic():
        account = _locked(session)
        if account is None:
            return _fail("unauthorized", 401)
        # The token itself never enters the replay record: only its digest does.
        command = {"operation": operation, **({"device_id": str(data["device_id"])} if operation == "remove" else {
            "token_digest": token_digest(data["token"]), "platform": data["platform"],
            "app_version": data["app_version"], "locale": data["locale"]})}

        def apply():
            if operation == "remove":
                removed, _ = NotificationDevice.objects.filter(pk=data["device_id"], account=account).delete()
                return (204, None) if removed else (404, {"detail": "Not found", "code": "not_found"})
            digest = token_digest(data["token"])
            NotificationDevice.objects.filter(token_digest=digest).exclude(session=session).delete()
            device = NotificationDevice.objects.select_for_update().filter(token_digest=digest).first()
            if device is None:
                # One push registration per session: a refreshed token replaces the old one.
                NotificationDevice.objects.filter(session=session).delete()
                device = NotificationDevice(account=account, session=session, token_digest=digest)
            device.token, device.platform = data["token"], data["platform"]
            device.app_version, device.locale = data["app_version"], data["locale"]
            device.save()
            return 202, device_view(device)

        status, answer = idempotent(account, "notifications.device_" + operation, data.get("idempotency_key"),
                                    command, apply)
    return _answer(status, answer)


def control_view(row, key):
    if row is None:
        return {"key": key, "enabled": True, "version": 1, "changed_at": timezone.now().isoformat()}
    return {"key": row.key, "enabled": row.enabled, "version": row.version, "changed_at": row.changed_at.isoformat()}


def _admin(session):
    from .mfa import privileged_enabled
    account = _locked(session)
    if account is None:
        return None, _fail("unauthorized", 401)
    if (account.role != Account.Role.ADMINISTRATOR or not privileged_enabled() or session.mfa_verified_at is None
            or not account.email_verified_at):
        record("account.notification_admin_denied", account.id)
        return None, _fail("forbidden", 403, "Administrator sign-in with MFA required")
    return account, None


def metrics(window_end, hours=24):
    """Counts only: no recipient, title or token (NT-R-014)."""
    window_start = window_end - timedelta(hours=hours)
    rows = NotificationDelivery.objects.filter(created_at__gte=window_start, created_at__lt=window_end)
    counts = dict(rows.values_list("state").annotate(total=Count("id")))
    oldest = NotificationDelivery.objects.filter(state=NotificationDelivery.State.QUEUED).aggregate(
        oldest=Min("created_at"))["oldest"]
    return {"window_start": window_start.isoformat(), "window_end": window_end.isoformat(),
            "queued": counts.get("queued", 0), "delivered": counts.get("delivered", 0),
            "failed": counts.get("failed", 0), "suppressed": counts.get("suppressed", 0),
            "oldest_pending_at": oldest.isoformat() if oldest else None}


@require_POST
def administer(request):
    """NT-R-014: delivery metrics, and template and channel switches for an administrator signed in with MFA.

    Changing a template, or enabling a channel, consumes a step-up proof; disabling a channel is the emergency stop
    and needs none. Every change records the actor, key, version and reason in the security trail."""
    from .step_up import consume_for_session
    try:
        data = _parse_body(request, {"key", "enabled", "version", "reason_code", "step_up_token", "idempotency_key"})
        operation = data["operation"]
        if operation == "metrics":
            if set(data) != {"access_token", "operation"}:
                raise ValueError
        elif operation in ("template", "channel"):
            if (not {"key", "enabled", "version", "reason_code"} <= set(data)
                    or type(data["enabled"]) is not bool or type(data["version"]) is not int or data["version"] < 1
                    or not isinstance(data["reason_code"], str) or not 1 <= len(data["reason_code"]) <= 80
                    or not data["reason_code"].replace("_", "a").isalnum() or not data["reason_code"][0].isalpha()
                    or data["reason_code"] != data["reason_code"].lower()):
                raise ValueError
            known = TEMPLATE_CONTROLS if operation == "template" else CONTROL_CHANNELS
            if data["key"] not in known:
                return _fail("not_found", 404)
        else:
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeError):
        return _fail("invalid_request")
    session = _session(data.get("access_token"))
    if session is None:
        return _fail("unauthorized", 401)
    with transaction.atomic():
        account, error = _admin(session)
        if error is not None:
            return error
        if operation == "metrics":
            record("account.notification_metrics_read", account.id)
            return JsonResponse(metrics(timezone.now()))
        key = data["key"]
        needs_proof = operation == "template" or data["enabled"]
        purpose = "identity.notification_template" if operation == "template" else "identity.notification_channel"
        command = {k: data[k] for k in ("key", "enabled", "version", "reason_code")}

        def apply():
            row = NotificationControl.objects.select_for_update().filter(key=key).first()
            current = row.version if row else 1
            if data["version"] != current:
                return 409, {"detail": "Changed since it was read", "code": "version_conflict"}
            if operation == "template" and not data["enabled"] and TEMPLATE_CONTROLS[key] in MANDATORY_TEMPLATES:
                return 409, {"detail": "Security notices cannot be disabled", "code": "mandatory_template"}
            if needs_proof and not consume_for_session(session, data.get("step_up_token"), purpose, None):
                record("account.step_up_rejected", account.id)
                return 403, {"detail": "Step-up required", "code": "step_up_required"}
            row = row or NotificationControl(key=key, kind=operation)
            row.enabled, row.version = data["enabled"], current + 1
            row.reason_code, row.changed_by, row.changed_at = data["reason_code"], account.id, timezone.now()
            row.save()
            record("account.notification_control_changed", account.id)
            return 200, control_view(row, key)

        status, answer = idempotent(account, "notifications.admin_" + operation, data.get("idempotency_key"),
                                    command, apply)
    return _answer(status, answer)
