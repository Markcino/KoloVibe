"""FP-NT recipient resolution for Engagement's domain facts (catalogue `notification_resolution`, DOC-205
`p2_notification_context_engagement`). Identity alone calls it, signed, for a fact Engagement really committed.

Recipients are computed from current state, never from the event: a comment that is no longer visible, a follow that
was undone or a blocked pair resolves to nobody. The answer holds account ids, generic categories and a typed target
only; never comment text. A creator's account comes from Creators' signed read (owner decision of 2 December 2026:
owners ask Creators), because only Creators knows which account owns a creator profile.
"""
import json
from datetime import timedelta
from urllib.error import HTTPError
from uuid import UUID

from django.db import DatabaseError
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import events
from .models import Comment, CommentBlock, CreatorFollow

FIELDS = {"event_id", "event_type", "aggregate_version", "cursor"}
RESOURCE = {events.COMMENT_CREATED: "comment_id", events.COMMENT_REMOVED: "comment_id",
            events.FOLLOW_CREATED: "creator_id"}
CATEGORY, TEMPLATE = "activity", {events.COMMENT_CREATED: "NT-CM", events.COMMENT_REMOVED: "NT-CM",
                                  events.FOLLOW_CREATED: "NT-EN-FOLLOW"}
TTL = timedelta(minutes=15)


class Unavailable(Exception):
    """A dependency could not answer: Identity delays and retries, it never widens the recipients."""


def creator_account(creator_id):
    """The live account behind a creator profile, from Creators; None when there is no such profile."""
    from .internal_client import signed_internal_request

    try:
        with signed_internal_request("creators", "/internal/creators/notification-recipient", method="POST",
                                     timeout=3, payload=json.dumps({"creator_id": str(creator_id)}).encode()) as answer:
            raw = answer.read(1025)
            data = json.loads(raw) if answer.status == 200 and len(raw) <= 1024 else None
    except HTTPError as error:
        with error:
            if error.code == 404:
                return None
        raise Unavailable from None
    except (OSError, ValueError, KeyError) as error:  # unreachable, malformed or unconfigured: never a guess
        raise Unavailable from error
    if (not isinstance(data, dict) or set(data) != {"creator_id", "account_id"}
            or data["creator_id"] != str(creator_id)):
        raise Unavailable
    return UUID(data["account_id"])


def _blocked(first, second):
    """CM-R-015: a block either way suppresses the notice, as it hides the comments."""
    return CommentBlock.objects.filter(Q(blocker_account_id=first, blocked_account_id=second)
                                       | Q(blocker_account_id=second, blocked_account_id=first)).exists()


def _comment_created(comment_id):
    from .comments import removed_by_platform

    item = Comment.objects.select_related("parent").filter(pk=comment_id).first()
    if (item is None or item.state != Comment.State.PUBLISHED or removed_by_platform(item) or item.platform_hidden
            or item.author_account_id is None):
        return []  # held, hidden, removed or deleted text notifies nobody
    author, accounts = item.author_account_id, []
    creator = creator_account(item.video_creator_id)
    if creator is not None:
        accounts.append(creator)
    parent = item.parent
    if (parent is not None and parent.state == Comment.State.PUBLISHED and not removed_by_platform(parent)
            and not parent.platform_hidden and parent.author_account_id is not None):
        accounts.append(parent.author_account_id)
    seen, recipients = set(), []
    for account in accounts:
        if account == author or account in seen or _blocked(author, account):
            continue
        seen.add(account)
        recipients.append(account)
    target = {"type": "comment", "id": str(item.id), "context": {"video_id": str(item.video_id)}}
    return [(account, target) for account in recipients]


def _comment_removed(comment_id):
    from .comments import removed_by_platform

    item = Comment.objects.filter(pk=comment_id).first()
    if item is None or item.author_account_id is None:
        return []
    if not (item.state == Comment.State.REMOVED or removed_by_platform(item)):
        return []  # restored since: nothing to tell the author
    return [(item.author_account_id, {"type": "comment", "id": str(item.id),
                                      "context": {"video_id": str(item.video_id)}})]


def _follow_created(creator_id, follower):
    if follower is None or not CreatorFollow.objects.filter(creator_id=creator_id, account_id=follower).exists():
        return []  # unfollowed since
    account = creator_account(creator_id)
    if account is None or account == follower or _blocked(follower, account):
        return []
    return [(account, {"type": "creator", "id": str(creator_id), "context": {}})]


def resolve(resource_id, data):
    """(status, body) for one resolution request."""
    event_type = data["event_type"]
    if event_type not in RESOURCE:
        raise ValueError
    event_id, version = UUID(data["event_id"]), data["aggregate_version"]
    if type(version) is not int or version < 1 or data["cursor"] is not None:
        raise ValueError  # every Engagement answer fits one page, so no cursor is ever issued
    fact = events.published_fact(event_id, event_type)
    if fact is None or fact["data"].get(RESOURCE[event_type]) != str(resource_id):
        return 404, {"detail": "Unknown event or resource", "code": "not_found"}
    if fact["aggregate_version"] != version:
        return 409, {"detail": "Aggregate version does not match the event", "code": "stale_version"}
    if event_type == events.COMMENT_CREATED:
        pairs = _comment_created(resource_id)
    elif event_type == events.COMMENT_REMOVED:
        pairs = _comment_removed(resource_id)
    else:
        follower = fact["data"].get("follower_id")
        pairs = _follow_created(resource_id, UUID(follower) if follower else None)
    now = timezone.now()
    return 200, {"event_id": str(event_id), "event_type": event_type, "resource_id": str(resource_id),
                 "aggregate_version": version, "next_cursor": None, "resolved_at": now.isoformat(),
                 "expires_at": (now + TTL).isoformat(),
                 "recipient_page": [{"account_id": str(account), "category": CATEGORY,
                                     "template_key": TEMPLATE[event_type], "target": target}
                                    for account, target in pairs]}


@never_cache
@require_POST
def notification_context(request, resource_id):
    if getattr(request, "service_caller", None) != "identity":
        return JsonResponse({"detail": "Forbidden", "code": "forbidden"}, status=403)
    try:
        if request.GET or len(request.body) > 1024:
            raise ValueError
        data = json.loads(request.body)
        if not isinstance(data, dict) or set(data) != FIELDS:
            raise ValueError
        status, body = resolve(resource_id, data)
    except (ValueError, TypeError, KeyError, AttributeError):
        return JsonResponse({"detail": "Invalid request", "code": "invalid_request"}, status=400)
    except (Unavailable, DatabaseError):
        return JsonResponse({"detail": "Engagement service unavailable", "code": "unavailable"}, status=503)
    return JsonResponse(body, status=status)
