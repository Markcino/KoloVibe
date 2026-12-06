"""FP-NT: turn another service's verified domain fact into notices (catalogue `notification_resolution`, DOC-205
`P2NotificationContext`).

The fact carries ids only. Identity asks the owning service, with a signed POST, who should be told; the owner answers
from its current state, so an undone follow or a hidden comment resolves to nobody. The answer is checked field by
field before anything is created, and the inbox and every notice commit in one transaction, so a redelivery creates
nothing twice. An owner that cannot answer is retried; an answer that breaks the contract is never partly applied.

The ids-only source context is retained transactionally with each notice so a queued delivery repeats the same
signed entitlement read against current owner state. The original recipient and target must still match.
"""
import json
import uuid
from datetime import datetime
from urllib.error import HTTPError

from django.db import transaction
from django.utils import timezone

from .delivery_policy import TransientError
from .events import accept_once
from .notifications import CATEGORIES, TEMPLATES, enqueue

# event type -> (owning producer, template keys it may name, target types it may name)
ROUTES = {
    "kolovibe.engagement.comment.created.v1": ("engagement", {"NT-CM"}, {"comment"}),
    "kolovibe.engagement.comment.removed.v1": ("engagement", {"NT-CM"}, {"comment"}),
    "kolovibe.engagement.follow.created.v1": ("engagement", {"NT-EN-FOLLOW"}, {"creator"}),
}
PRODUCERS = {event_type: frozenset({route[0]}) for event_type, route in ROUTES.items()}
CONTEXT_PATHS = {"engagement": "/internal/engagement/notification-context/"}
CONTEXT_KEYS = {"video_id", "business_id", "advertiser_id", "organizer_id", "event_id", "creative_id"}
ANSWER_FIELDS = {"event_id", "event_type", "resource_id", "aggregate_version", "recipient_page", "next_cursor",
                 "resolved_at", "expires_at"}
RECIPIENT_FIELDS = {"account_id", "category", "template_key", "target"}
MAX_ANSWER_BYTES = 64 * 1024
MAX_PAGE = 100
MAX_PAGES = 10
MAX_CURSOR = 512


class ContractViolation(ValueError):
    """The owner's answer broke P2NotificationContext: terminal, never partly applied."""


def _canonical_uuid(value):
    try:
        if isinstance(value, str) and str(uuid.UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise ContractViolation("Not a canonical id")


def _instant(value):
    try:
        moment = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None:
        raise ContractViolation("Timestamp without a zone")
    return moment


def _recipient(row, templates, targets):
    if not isinstance(row, dict) or set(row) != RECIPIENT_FIELDS:
        raise ContractViolation("Unexpected recipient fields")
    key, target = row["template_key"], row["target"]
    if not isinstance(key, str) or not isinstance(target, dict) or not isinstance(target.get("type"), str):
        raise ContractViolation("Unexpected recipient values")
    if key not in templates or row["category"] not in CATEGORIES or row["category"] != TEMPLATES[key].category:
        raise ContractViolation("Template or category not allowed for this fact")
    if (not isinstance(target, dict) or set(target) != {"type", "id", "context"} or target["type"] not in targets
            or not isinstance(target["context"], dict) or set(target["context"]) - CONTEXT_KEYS):
        raise ContractViolation("Target not allowed for this fact")
    for value in target["context"].values():
        _canonical_uuid(value)
    return _canonical_uuid(row["account_id"]), key, {"type": target["type"], "id": _canonical_uuid(target["id"]),
                                                     "context": dict(target["context"])}


def _page(producer, resource_id, body):
    from .internal_client import signed_internal_request

    try:
        with signed_internal_request(producer, CONTEXT_PATHS[producer] + resource_id, method="POST", timeout=5,
                                     payload=json.dumps(body, separators=(",", ":")).encode()) as answer:
            raw = answer.read(MAX_ANSWER_BYTES + 1)
            status = answer.status
    except HTTPError as error:
        with error:
            code = error.code
        if code in (404, 409):
            # The owner does not hold this fact at this version: replaying it can never succeed.
            raise ContractViolation("The owner refused the fact") from None
        raise TransientError("The owner could not answer") from None
    except (OSError, ValueError, KeyError, RuntimeError):
        raise TransientError("The owner could not be reached") from None
    if status != 200 or len(raw) > MAX_ANSWER_BYTES:
        raise ContractViolation("Unexpected owner answer")
    try:
        return json.loads(raw)
    except ValueError:
        raise ContractViolation("Unreadable owner answer") from None


def resolve(event_id, event_type, envelope, producer, now=None):
    """Every (account_id, template_key, target) the owner names for this fact, validated; raises otherwise."""
    owner, templates, targets = ROUTES[event_type]
    if producer != owner:
        raise ContractViolation("Only the owning service may raise this fact")
    resource_id = _canonical_uuid(envelope["aggregate_id"])
    version, cursor, recipients = envelope["aggregate_version"], None, []
    for _ in range(MAX_PAGES):
        answer = _page(owner, resource_id, {"event_id": str(event_id), "event_type": event_type,
                                            "aggregate_version": version, "cursor": cursor})
        if not isinstance(answer, dict) or set(answer) != ANSWER_FIELDS:
            raise ContractViolation("Unexpected answer fields")
        if (answer["event_id"] != str(event_id) or answer["event_type"] != event_type
                or answer["resource_id"] != resource_id or answer["aggregate_version"] != version
                or type(answer["aggregate_version"]) is not int):
            raise ContractViolation("The answer is about another fact")
        resolved, expires = _instant(answer["resolved_at"]), _instant(answer["expires_at"])
        if not resolved < expires or expires <= (now or timezone.now()):
            raise ContractViolation("The answer has expired")
        page = answer["recipient_page"]
        if not isinstance(page, list) or len(page) > MAX_PAGE:
            raise ContractViolation("Unexpected recipient page")
        recipients.extend(_recipient(row, templates, targets) for row in page)
        cursor = answer["next_cursor"]
        if cursor is None:
            return recipients
        if not isinstance(cursor, str) or not 0 < len(cursor) <= MAX_CURSOR:
            raise ContractViolation("Unexpected cursor")
    raise ContractViolation("Too many recipient pages")


def receive(event_id, event_type, envelope, producer):
    """Create each notice once. Returns False for a fact already handled."""
    recipients = resolve(event_id, event_type, envelope, producer)
    with transaction.atomic():
        if not accept_once(event_id, event_type):
            return False
        for account_id, key, target in recipients:  # enqueue keeps one notice per event, account and template
            enqueue(account_id, key, event_id, target, source_context={
                "producer": producer, "event_type": event_type,
                "aggregate_id": envelope["aggregate_id"], "aggregate_version": envelope["aggregate_version"],
            })
    return True


def delivery_allowed(item, now=None):
    """A source-owned notice is sent only while its owner still names this same recipient/key/target.

    Older source-owned rows have no proof needed to repeat the read: never guess a version or send them unchecked.
    Identity's own security/privacy notices use their existing account/channel checks and need no remote lookup.
    A transient owner outage is raised to the bounded dispatcher retry, not interpreted as entitlement.
    """
    source = item.source_context
    sourced_keys = set().union(*(route[1] for route in ROUTES.values()))
    if source == {} and item.key not in sourced_keys:
        return True
    if (not isinstance(source, dict)
            or set(source) != {"producer", "event_type", "aggregate_id", "aggregate_version"}
            or not isinstance(source["event_type"], str) or source["event_type"] not in ROUTES
            or type(source["aggregate_version"]) is not int or source["aggregate_version"] < 1):
        raise ContractViolation("Missing or invalid source context")
    _canonical_uuid(source["aggregate_id"])
    owner, templates, _ = ROUTES[source["event_type"]]
    if source["producer"] != owner or item.key not in templates:
        raise ContractViolation("Source does not own this notice")
    target = {"type": item.target_type, "id": str(item.target_id), "context": item.target_context}
    return any(account == str(item.account_id) and key == item.key and current_target == target
               for account, key, current_target in resolve(item.event_id, source["event_type"], source, owner, now=now))
