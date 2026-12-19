"""FP-CM comments on published videos, owned by Engagement (GD-07 option (a)). Called only by the Gateway, except the
restricted moderation read, which only Moderation may call.

The Gateway authenticates the person and sends a server-built actor (account id, role, display name, email
verification, creator id, whether posting is allowed). For operations on a video it also sends the video it verified
as published and public, with that video's creator id. Engagement decides everything else: visibility, ownership,
state changes, word-list holds, blocks, rate limits and idempotency.

Plain text only (CM-R-003): NFC-normalized, control characters removed, never rendered as markup. No comment text is
logged. Values FP-CM marks [OWNER VALUE] use the approved recommended values (CM-D1) as settings; the per-video flood
limit has no recommended value, so posting fails closed until an administrator sets it.

Not here yet: reports, auto-hide and moderation decisions (Moderation's shared Report, next batch), and the
`comment.created`/`comment.removed` events (they need the signed domain envelope of DEC-P2-21 item 4).
"""
import hashlib
import json
import re
import unicodedata
import uuid
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from .models import (Comment, CommentAuthor, CommentBlock, CommentConfiguration, CommentIdempotency,
                     CreatorCommentDefaults, VideoCommentSettings)

MAX_PAGE = 50
MAX_BLOCK_PAGE = 100
WORDS_MAX = 100
WORD_LENGTH = 80
CURSOR_SALT = "kolovibe.engagement.comments.cursor.v1"
IDEMPOTENCY_HOURS = 24
CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")


def max_length():
    return int(getattr(settings, "COMMENTS_MAX_LENGTH", 500))


def edit_window():
    return timedelta(minutes=int(getattr(settings, "COMMENTS_EDIT_WINDOW_MINUTES", 15)))


def rate_per_minute():
    return int(getattr(settings, "COMMENTS_RATE_PER_MINUTE", 5))


def rate_per_day():
    return int(getattr(settings, "COMMENTS_RATE_PER_DAY", 200))


class Refused(Exception):
    def __init__(self, status, code, detail=None, retry_after=None):
        super().__init__(code)
        self.status, self.code, self.detail, self.retry_after = status, code, detail, retry_after


def _refuse(status, code, detail=None, retry_after=None):
    raise Refused(status, code, detail, retry_after)


# ---------------------------------------------------------------- input

def clean_text(value):
    if not isinstance(value, str) or len(value) > 4 * max_length():
        _refuse(400, "invalid_text")
    text = CONTROL.sub("", unicodedata.normalize("NFC", value)).strip()
    if not 1 <= len(text) <= max_length():
        _refuse(400, "invalid_text")
    return text


def clean_words(value):
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > WORDS_MAX:
        _refuse(400, "invalid_word_list")
    words = []
    for item in value:
        if not isinstance(item, str):
            _refuse(400, "invalid_word_list")
        word = CONTROL.sub("", unicodedata.normalize("NFC", item)).strip().casefold()
        if not 1 <= len(word) <= WORD_LENGTH:
            _refuse(400, "invalid_word_list")
        if word not in words:
            words.append(word)
    return words


def held_by(words, text):
    folded = text.casefold()
    return any(re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", folded) for word in words)


def _uuid(value):
    if not isinstance(value, str) or str(uuid.UUID(value)) != value:
        raise ValueError
    return uuid.UUID(value)


def _version(data, required=True):
    value = data.get("version")
    if value is None and not required:
        return None
    if type(value) is not int or value < 1:
        _refuse(400, "invalid_request")
    return value


# ---------------------------------------------------------------- projection

def _author(account_id, authors):
    row = authors.get(account_id)
    if row is None:
        return None
    return {"public_account_id": str(row.public_id), "display_name": row.display_name or "KoloVibe member",
            "avatar_asset_id": str(row.avatar_id) if row.avatar_id else None}


def removed_by_platform(item):
    """A platform removal keeps the row published and hidden, so an upheld appeal can restore it; everyone, its author
    included, sees a removed placeholder."""
    return item.removal_source == "platform" and item.state == Comment.State.PUBLISHED


def view(item, actor_id, authors, reply_counts, pinned_id):
    platform = removed_by_platform(item)
    gone = platform or item.state in (Comment.State.REMOVED, Comment.State.DELETED)
    own = actor_id is not None and item.author_account_id == actor_id
    appeal = (own and item.removal_source == "platform" and item.decision_id is not None)
    return {"id": str(item.id), "video_id": str(item.video_id),
            "parent_id": str(item.parent_id) if item.parent_id else None,
            "text": None if gone else item.text, "state": "removed" if platform else item.state,
            "version": item.version,
            "created_at": item.created_at.isoformat(),
            "author": None if gone else _author(item.author_account_id, authors),
            "removal_source": item.removal_source or None,
            "decision_id": str(item.decision_id) if appeal else None,
            "appeal_allowed": appeal, "pinned": not gone and item.id == pinned_id,
            "visible_reply_count": reply_counts.get(item.id, 0), "own": own}


def _blocked_with(account_id):
    """Accounts in a block relation with this account, in either direction (CM-R-015)."""
    if account_id is None:
        return set()
    rows = CommentBlock.objects.filter(Q(blocker_account_id=account_id) | Q(blocked_account_id=account_id))
    return {row.blocked_account_id if row.blocker_account_id == account_id else row.blocker_account_id
            for row in rows}


def _public():
    return Q(state=Comment.State.PUBLISHED, platform_hidden=False)


def _visible(actor, video_creator_id):
    """What one viewer may see: public comments of accounts not in a block relation, their own comments in any
    state but deleted, and, for the video's owner, held comments. Removed and deleted comments appear only as
    placeholders, and only where visible replies hang from them (handled by the caller)."""
    account = actor["account_id"] if actor else None
    rule = _public()
    if account is not None:
        rule |= Q(author_account_id=account) & ~Q(state=Comment.State.DELETED)
        if actor.get("creator_id") and str(video_creator_id) == actor["creator_id"]:
            rule |= Q(state=Comment.State.HELD)
    return rule


def _reply_counts(ids, blocked):
    rows = (Comment.objects.filter(parent_id__in=ids).filter(_public()).exclude(author_account_id__in=blocked)
            .values("parent_id").annotate(total=Count("id")))
    return {row["parent_id"]: row["total"] for row in rows}


def _page(queryset, order, cursor, limit, salt, key=uuid.UUID):
    if order == "top":
        queryset = queryset.annotate(top=Count("replies", filter=Q(replies__state=Comment.State.PUBLISHED,
                                                                   replies__platform_hidden=False)))
        ordering = ("-top", "-created_at", "-id")
    else:
        ordering = ("-created_at", "-id")
    if cursor is not None:
        try:
            position = signing.loads(cursor, salt=salt)
            created, ident = parse_datetime(position["t"]), key(position["i"])
            if created is None:
                raise ValueError
        except (signing.BadSignature, KeyError, TypeError, ValueError):
            _refuse(400, "invalid_cursor")
        after = Q(created_at__lt=created) | Q(created_at=created, id__lt=ident)
        if order == "top":
            top = position.get("n")
            if type(top) is not int:
                _refuse(400, "invalid_cursor")
            after = Q(top__lt=top) | Q(top=top) & after
        queryset = queryset.filter(after)
    rows = list(queryset.order_by(*ordering)[:limit + 1])
    following = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1]
        position = {"t": last.created_at.isoformat(), "i": str(last.id)}
        if order == "top":
            position["n"] = last.top
        following = signing.dumps(position, salt=salt, compress=False)
    return rows, following


def _listing(rows, following, actor, blocked, pinned_id, lead=None):
    items = ([lead] if lead is not None else []) + rows
    authors = {row.account_id: row for row in CommentAuthor.objects.filter(
        account_id__in={item.author_account_id for item in items if item.author_account_id})}
    counts = _reply_counts([item.id for item in items], blocked)
    account = actor["account_id"] if actor else None
    result = []
    for item in items:
        if item.state in (Comment.State.REMOVED, Comment.State.DELETED) and not counts.get(item.id) \
                and item.author_account_id != account:
            continue  # a placeholder is shown only where visible replies hang from it, or to its own author
        result.append(view(item, account, authors, counts, pinned_id))
    return {"items": result, "next_cursor": following}


def _settings(video):
    """The video's settings, created from the creator's defaults the first time anyone touches the video."""
    row = VideoCommentSettings.objects.filter(video_id=video["video_id"]).first()
    if row is not None:
        if str(row.creator_id) != video["creator_id"]:
            _refuse(409, "video_owner_changed")
        return row
    defaults = CreatorCommentDefaults.objects.filter(creator_id=video["creator_id"]).first()
    try:
        with transaction.atomic():
            return VideoCommentSettings.objects.create(
                video_id=video["video_id"], creator_id=video["creator_id"],
                enabled=defaults is None or defaults.default_mode == "open",
                word_list=list(defaults.word_list) if defaults else [])
    except IntegrityError:
        return VideoCommentSettings.objects.get(video_id=video["video_id"])


def _limit(data):
    limit = data.get("limit", 20)
    if type(limit) is not int or not 1 <= limit <= MAX_PAGE:
        _refuse(400, "invalid_request")
    cursor = data.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > 512):
        _refuse(400, "invalid_cursor")
    return limit, cursor


def list_comments(actor, video, data):
    limit, cursor = _limit(data)
    order = data.get("order", "newest")
    if order not in ("newest", "top"):
        _refuse(400, "invalid_request")
    config = _settings(video)
    if not config.enabled:
        # CM-R-009: kept, hidden from everyone while off; the reader is told why the list is empty.
        return 200, {"items": [], "next_cursor": None, "comments_off": True}
    blocked = _blocked_with(actor["account_id"])
    rule = _visible(actor, video["creator_id"])
    rows = (Comment.objects.filter(video_id=video["video_id"], parent__isnull=True)
            .filter(rule | Q(state__in=(Comment.State.REMOVED, Comment.State.DELETED)))
            .exclude(author_account_id__in=blocked))
    pinned = config.pinned if config.pinned_id and config.pinned.state == Comment.State.PUBLISHED \
        and not config.pinned.platform_hidden and config.pinned.author_account_id not in blocked else None
    if pinned is not None:
        rows = rows.exclude(pk=pinned.pk)
    salt = f"{CURSOR_SALT}:{video['video_id']}:{order}:{actor['account_id']}"
    lead = pinned if cursor is None else None
    # The pinned comment counts toward the first page, so no page is longer than the contract's 50 items.
    page, following = _page(rows, order, cursor, max(limit - 1, 1) if lead is not None else limit, salt)
    return 200, {**_listing(page, following, actor, blocked, pinned.pk if pinned else None, lead=lead),
                 "comments_off": False}


def _comment(comment_id, lock=False):
    rows = Comment.objects.select_for_update() if lock else Comment.objects
    item = rows.filter(pk=comment_id).first()
    if item is None:
        _refuse(404, "not_found")
    return item


def _visible_to(item, actor, blocked):
    account = actor["account_id"]
    if item.author_account_id in blocked:
        return False
    if item.author_account_id == account and item.state != Comment.State.DELETED:
        return True
    if item.state == Comment.State.HELD:
        return actor.get("creator_id") == str(item.video_creator_id)
    return item.state == Comment.State.PUBLISHED and not item.platform_hidden


def context(actor, data):
    """The video a comment belongs to, so the Gateway can check that video is still public before a reply. A comment
    the person may not see answers 404 like a missing one."""
    item = _comment(_uuid(data["comment_id"]))
    if not _visible_to(item, actor, _blocked_with(actor["account_id"])):
        _refuse(404, "not_found")
    return 200, {"comment_id": str(item.id), "video_id": str(item.video_id),
                 "parent_id": str(item.parent_id) if item.parent_id else None}


def list_replies(actor, video, data):
    limit, cursor = _limit(data)
    parent = _comment(_uuid(data["comment_id"]))
    if str(parent.video_id) != video["video_id"] or parent.parent_id is not None:
        _refuse(404, "not_found")
    config = _settings(video)
    if not config.enabled:
        return 200, {"items": [], "next_cursor": None}
    blocked = _blocked_with(actor["account_id"])
    rule = _visible(actor, video["creator_id"])
    rows = Comment.objects.filter(parent=parent).filter(rule).exclude(author_account_id__in=blocked)
    salt = f"{CURSOR_SALT}:{parent.id}:replies:{actor['account_id']}"
    page, following = _page(rows, "newest", cursor, limit, salt)
    return 200, _listing(page, following, actor, blocked, None)


def _may_post(actor):
    if not actor.get("email_verified"):
        _refuse(403, "verified_email_required")
    if not actor.get("posting_allowed"):
        _refuse(403, "posting_restricted")


def _rate(actor, video_id, now):
    config = CommentConfiguration.objects.filter(pk=1).first()
    if config is None or config.per_video_flood_limit is None:
        _refuse(503, "comments_not_configured", "Comments are not configured yet")
    mine = Comment.objects.filter(author_account_id=actor["account_id"])
    if mine.filter(created_at__gt=now - timedelta(minutes=1)).count() >= rate_per_minute():
        _refuse(429, "rate_limited", retry_after=60)
    if mine.filter(created_at__gt=now - timedelta(days=1)).count() >= rate_per_day():
        _refuse(429, "rate_limited", retry_after=3600)
    if Comment.objects.filter(video_id=video_id, created_at__gt=now - timedelta(minutes=1)).count() \
            >= config.per_video_flood_limit:
        _refuse(429, "video_flood_limited", retry_after=60)


def _remember_author(actor):
    """The name and approved photo id Identity reported now; the photo itself is checked again whenever it is shown."""
    face = {"display_name": (actor.get("display_name") or "")[:120],
            "avatar_id": uuid.UUID(actor["avatar_id"]) if actor.get("avatar_id") else None}
    author, created = CommentAuthor.objects.get_or_create(account_id=actor["account_id"], defaults=face)
    changed = [key for key, value in face.items() if getattr(author, key) != value]
    if not created and changed:
        for key in changed:
            setattr(author, key, face[key])
        author.save(update_fields=changed)


def _created(item, actor, pinned_id=None):
    authors = {row.account_id: row for row in CommentAuthor.objects.filter(account_id=item.author_account_id)}
    return view(item, actor["account_id"], authors, {}, pinned_id)


def post(actor, video, data, parent_id=None):
    _may_post(actor)
    text = clean_text(data.get("text"))
    now = timezone.now()
    config = _settings(video)
    if not config.enabled:
        _refuse(403, "comments_off")
    parent = None
    if parent_id is not None:
        parent = _comment(parent_id)
        if str(parent.video_id) != video["video_id"]:
            _refuse(404, "not_found")
        if parent.parent_id is not None:
            parent = parent.parent  # CM-R-004: a reply to a reply attaches to the top-level parent
        # A parent the person cannot see, including one by an account in a block relation, answers 404 (CM-R-015).
        if not _visible_to(parent, actor, _blocked_with(actor["account_id"])):
            _refuse(404, "not_found")
    _rate(actor, video["video_id"], now)
    _remember_author(actor)
    state = Comment.State.HELD if config.word_list and held_by(config.word_list, text) else Comment.State.PUBLISHED
    item = Comment.objects.create(video_id=video["video_id"], video_creator_id=video["creator_id"], parent=parent,
                                  author_account_id=actor["account_id"], text=text, state=state, created_at=now)
    if state == Comment.State.PUBLISHED:  # a held comment notifies only once its creator releases it
        _notify_created(item)
    return 202, _created(item, actor)


def _notify_created(item):
    from .events import COMMENT_CREATED, record_domain_event

    record_domain_event(COMMENT_CREATED, aggregate_id=item.id, aggregate_version=item.version,
                        data={"comment_id": str(item.id), "video_id": str(item.video_id),
                              "parent_id": str(item.parent_id) if item.parent_id else None})


def _notify_removed(item, reason_code):
    from .events import COMMENT_REMOVED, record_domain_event

    record_domain_event(COMMENT_REMOVED, aggregate_id=item.id, aggregate_version=item.version,
                        data={"comment_id": str(item.id), "video_id": str(item.video_id), "reason_code": reason_code})


def _own(item, actor):
    if item.author_account_id is None or item.author_account_id != actor["account_id"]:
        _refuse(404, "not_found")


def edit(actor, data):
    _may_post(actor)
    item = _comment(_uuid(data["comment_id"]), lock=True)
    _own(item, actor)
    text = clean_text(data.get("text"))
    if _version(data) != item.version:
        _refuse(409, "version_conflict")
    if item.state not in (Comment.State.PUBLISHED, Comment.State.HELD) or removed_by_platform(item):
        _refuse(409, "comment_not_editable")
    now = timezone.now()
    if now - item.created_at > edit_window():
        _refuse(409, "edit_window_closed")
    words = VideoCommentSettings.objects.filter(video_id=item.video_id).values_list("word_list", flat=True).first()
    item.history = [*item.history, {"text": item.text, "replaced_at": now.isoformat()}]
    item.text, item.edited_at, item.version = text, now, item.version + 1
    if item.state == Comment.State.PUBLISHED and words and held_by(words, text):
        item.state = Comment.State.HELD
    item.save()
    return 200, _created(item, actor)


def _gone(item, state, source):
    item.state, item.removal_source, item.text, item.history = state, source, None, []
    item.version += 1
    item.save()
    VideoCommentSettings.objects.filter(pinned=item).update(pinned=None)


def delete(actor, data):
    item = _comment(_uuid(data["comment_id"]), lock=True)
    _own(item, actor)
    version = _version(data, required=False)
    if version is not None and version != item.version:
        _refuse(409, "version_conflict")
    if item.state != Comment.State.DELETED:
        _gone(item, Comment.State.DELETED, "author")
    return 204, None


def _owned_video(actor, video):
    if not actor.get("creator_id") or actor["creator_id"] != video["creator_id"]:
        _refuse(404, "not_found")


def _video_comment(video, data, lock=True):
    item = _comment(_uuid(data["comment_id"]), lock=lock)
    if str(item.video_id) != video["video_id"]:
        _refuse(404, "not_found")
    return item


def creator_remove(actor, video, data):
    """CM-R-010: the video's owner removes any comment on it. Not a platform decision: no appeal (CM-D3 (a))."""
    _owned_video(actor, video)
    item = _video_comment(video, data)
    if item.state not in (Comment.State.REMOVED, Comment.State.DELETED):
        _gone(item, Comment.State.REMOVED, "creator")
        _notify_removed(item, "creator_removed")
    return 204, None


def read_settings(actor, video, data):
    """The owner reads the video's settings and their version, so a later change or pin can name it."""
    _owned_video(actor, video)
    if data:
        _refuse(400, "invalid_request")
    return 200, _settings_view(_settings(video))


def video_settings(actor, video, data):
    _owned_video(actor, video)
    if type(data.get("enabled")) is not bool:
        _refuse(400, "invalid_request")
    words = clean_words(data.get("word_list"))
    row = _settings(video)
    row = VideoCommentSettings.objects.select_for_update().get(pk=row.pk)
    version = _version(data, required=False)
    if version is not None and version != row.version:
        _refuse(409, "version_conflict")
    if "pinned_comment_id" in data:
        _pin(row, video, data["pinned_comment_id"])
    row.enabled = data["enabled"]
    if words is not None:
        row.word_list = words
    row.version += 1
    row.save()
    return 200, _settings_view(row)


def _settings_view(row):
    return {"enabled": row.enabled, "pinned_comment_id": str(row.pinned_id) if row.pinned_id else None,
            "word_list": list(row.word_list), "version": row.version}


def _pin(row, video, comment_id):
    if comment_id is None:
        row.pinned = None
        return
    item = _video_comment(video, {"comment_id": comment_id}, lock=False)
    if item.parent_id is not None or item.state != Comment.State.PUBLISHED or item.platform_hidden:
        _refuse(409, "comment_not_pinnable")
    row.pinned = item


def pin(actor, video, data):
    _owned_video(actor, video)
    row = VideoCommentSettings.objects.select_for_update().get(pk=_settings(video).pk)
    if _version(data) != row.version:
        _refuse(409, "version_conflict")
    if "comment_id" not in data:
        _refuse(400, "invalid_request")
    _pin(row, video, data["comment_id"])
    row.version += 1
    row.save()
    return 200, {"comment_id": str(row.pinned_id) if row.pinned_id else None, "version": row.version}


def held(actor, video, data):
    _owned_video(actor, video)
    limit, cursor = _limit(data)
    rows = Comment.objects.filter(video_id=video["video_id"], state=Comment.State.HELD)
    salt = f"{CURSOR_SALT}:{video['video_id']}:held:{actor['account_id']}"
    page, following = _page(rows, "newest", cursor, limit, salt)
    return 200, _listing(page, following, actor, set(), None)


def release(actor, video, data):
    """Only a word-list hold can be released; platform-hidden, removed and deleted comments cannot."""
    _owned_video(actor, video)
    item = _video_comment(video, data)
    if _version(data) != item.version:
        _refuse(409, "version_conflict")
    if item.state != Comment.State.HELD:
        _refuse(409, "comment_not_held")
    item.state, item.version = Comment.State.PUBLISHED, item.version + 1
    item.save()
    _notify_created(item)  # a released hold is the first moment the comment is visible
    return 200, _created(item, actor)


def read_defaults(actor, data):
    """The creator's defaults for new videos; before the first save, the built-in default at version 1."""
    if not actor.get("creator_id"):
        _refuse(403, "creator_required")
    if data:
        _refuse(400, "invalid_request")
    row = CreatorCommentDefaults.objects.filter(creator_id=actor["creator_id"]).first()
    if row is None:
        return 200, {"default_mode": "open", "word_list": [], "version": 1}
    return 200, {"default_mode": row.default_mode, "word_list": list(row.word_list), "version": row.version}


def defaults(actor, data):
    if not actor.get("creator_id"):
        _refuse(403, "creator_required")
    if data.get("default_mode") not in ("open", "disabled"):
        _refuse(400, "invalid_request")
    words = clean_words(data.get("word_list", []))
    row, _ = CreatorCommentDefaults.objects.select_for_update().get_or_create(creator_id=actor["creator_id"])
    if _version(data) != row.version:
        _refuse(409, "version_conflict")
    row.default_mode, row.word_list, row.version = data["default_mode"], words, row.version + 1
    row.save()
    return 200, {"default_mode": row.default_mode, "word_list": row.word_list, "version": row.version}


def _block_view(row, author):
    return {"account_id": str(author.public_id), "display_name": author.display_name or "KoloVibe member",
            "created_at": row.created_at.isoformat()}


def blocks(actor, data):
    limit = data.get("limit", 50)
    if type(limit) is not int or not 1 <= limit <= MAX_BLOCK_PAGE:
        _refuse(400, "invalid_request")
    cursor = data.get("cursor")
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) > 512):
        _refuse(400, "invalid_cursor")
    rows, following = _page(CommentBlock.objects.filter(blocker_account_id=actor["account_id"]), "newest", cursor,
                            limit, f"{CURSOR_SALT}:blocks:{actor['account_id']}", key=int)
    authors = {row.account_id: row for row in CommentAuthor.objects.filter(
        account_id__in=[row.blocked_account_id for row in rows])}
    return 200, {"items": [_block_view(row, authors[row.blocked_account_id])
                           for row in rows if row.blocked_account_id in authors], "next_cursor": following}


def _public_account(value):
    author = CommentAuthor.objects.filter(public_id=_uuid(value)).first()
    if author is None:
        _refuse(404, "not_found")
    return author


def block(actor, data):
    author = _public_account(data.get("account_id"))
    if author.account_id == actor["account_id"]:
        _refuse(400, "cannot_block_self")
    row, _ = CommentBlock.objects.get_or_create(blocker_account_id=actor["account_id"],
                                                blocked_account_id=author.account_id)
    return 202, _block_view(row, author)


def unblock(actor, data):
    author = _public_account(data.get("account_id"))
    removed, _ = CommentBlock.objects.filter(blocker_account_id=actor["account_id"],
                                             blocked_account_id=author.account_id).delete()
    if not removed:
        _refuse(404, "not_found")
    return 204, None


def configuration_view(row):
    return {"max_length": max_length(), "edit_window_minutes": int(edit_window().total_seconds() // 60),
            "anonymous_read": False, "auto_hide_reports": int(getattr(settings, "COMMENTS_AUTO_HIDE_REPORTS", 3)),
            "rate_per_minute": rate_per_minute(), "rate_per_day": rate_per_day(),
            "per_video_flood_limit": row.per_video_flood_limit if row else None,
            "retention_policy_id": str(row.retention_policy_id) if row and row.retention_policy_id else None,
            "version": row.version if row else 1}


def configuration(actor, data, write):
    if actor.get("role") != "administrator" or not actor.get("mfa_verified"):
        _refuse(403, "forbidden")
    row = CommentConfiguration.objects.select_for_update().filter(pk=1).first() if write else \
        CommentConfiguration.objects.filter(pk=1).first()
    if not write:
        return 200, configuration_view(row)
    fixed = configuration_view(None)
    for key in ("max_length", "edit_window_minutes", "anonymous_read", "auto_hide_reports", "rate_per_minute",
                "rate_per_day"):
        if data.get(key) != fixed[key]:
            _refuse(409, "approved_value_fixed", "Approved values change only by an owner decision")
    flood, policy, reason = data.get("per_video_flood_limit"), data.get("retention_policy_id"), data.get("reason_code")
    if (type(flood) is not int or flood < 1 or not isinstance(reason, str)
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,79}", reason)):
        _refuse(400, "invalid_request")
    current = row.version if row else 1
    if _version(data) != current:
        _refuse(409, "version_conflict")
    row = row or CommentConfiguration(pk=1)
    row.per_video_flood_limit, row.retention_policy_id = flood, _uuid(policy)
    row.version, row.changed_by, row.reason_code = current + 1, actor["account_id"], reason
    row.save()
    return 200, configuration_view(row)


def moderation_read(comment_id):
    """Restricted context for Moderation: the current text even when hidden or held, never the author's account."""
    item = _comment(comment_id)
    authors = {row.account_id: row for row in CommentAuthor.objects.filter(account_id=item.author_account_id)}
    result = view(item, None, authors, _reply_counts([item.id], set()), None)
    if item.state in (Comment.State.PUBLISHED, Comment.State.HELD):
        result["text"] = item.text
    return 200, result


def moderation_author(comment_id):
    """CM-R-020: the author's account, only so that the reviewer's Gateway can ask Identity and Creators for one standing
    word. It never reaches the reviewer: the Gateway drops it. None once the author is erased."""
    item = _comment(comment_id)
    return 200, {"author_account_id": str(item.author_account_id) if item.author_account_id else None}


def reportable(comment_id, data):
    """CM-R-012: a reporter can report only a comment they can see now, and never their own."""
    account = _uuid(data["reporter_account_id"])
    item = _comment(comment_id)
    if item.author_account_id == account:
        _refuse(409, "cannot_report_own")
    if removed_by_platform(item) or not _visible_to(item, {"account_id": account, "creator_id": None},
                                                    _blocked_with(account)):
        _refuse(404, "not_found")
    return 200, {"comment_id": str(item.id), "video_id": str(item.video_id), "version": item.version}


MODERATION_ACTIONS = {"hide", "unhide", "remove", "restore"}


def apply_decision(comment_id, data):
    """Apply one Moderation decision. Idempotent by decision id: the same decision applied twice is one change.
    `hide` (threshold or reviewer) and `unhide` (a no-violation outcome) never touch a platform removal; `restore`
    undoes only the removal it names."""
    action, decision = data["action"], _uuid(data["decision_id"])
    if action not in MODERATION_ACTIONS:
        raise ValueError
    expected = data.get("version")
    if expected is not None and type(expected) is not int:
        raise ValueError
    item = _comment(comment_id, lock=True)
    if item.state != Comment.State.PUBLISHED:
        _refuse(409, "comment_not_moderatable")  # deleted, held or creator-removed: nothing for the platform to do
    if item.applied_decisions and str(decision) in item.applied_decisions:
        return 200, {"applied": True, "version": item.version}
    if expected is not None and expected != item.version:
        _refuse(409, "version_conflict")
    platform = removed_by_platform(item)
    if action == "hide":
        changed = not item.platform_hidden
        item.platform_hidden = True
    elif action == "unhide":
        changed = item.platform_hidden and not platform
        item.platform_hidden = item.platform_hidden and platform
    elif action == "remove":
        changed = not platform
        item.platform_hidden, item.removal_source, item.decision_id = True, "platform", decision
        VideoCommentSettings.objects.filter(pinned=item).update(pinned=None)
    else:
        restore = _uuid(data["restores"])
        if not platform or item.decision_id != restore:
            _refuse(409, "decision_not_current")
        changed = True
        item.platform_hidden, item.removal_source, item.decision_id = False, "", None
    if changed:
        item.version += 1
    item.applied_decisions = [*item.applied_decisions[-49:], str(decision)]
    item.save()
    if action == "remove" and changed:
        _notify_removed(item, "platform_removed")
    return 200, {"applied": True, "version": item.version}


def appealable(comment_id, data):
    """CM-R-014: only the affected author may appeal, and only the platform removal that is current."""
    account, decision = _uuid(data["account_id"]), _uuid(data["decision_id"])
    item = _comment(comment_id)
    if item.author_account_id != account or not removed_by_platform(item) or item.decision_id != decision:
        _refuse(404, "not_found")
    return 200, {"comment_id": str(item.id), "video_id": str(item.video_id), "decision_id": str(decision)}


MODERATION_OPERATIONS = {
    "read": (lambda comment_id, data: moderation_read(comment_id), set(), False),
    "author": (lambda comment_id, data: moderation_author(comment_id), set(), False),
    "reportable": (reportable, {"reporter_account_id"}, False),
    "apply": (apply_decision, {"action", "decision_id", "version", "restores"}, True),
    "appealable": (appealable, {"account_id", "decision_id"}, False),
}


# ---------------------------------------------------------------- transport

OPERATIONS = {
    # operation: (handler, needs video, write)
    "list": (list_comments, True, False),
    "post": (post, True, True),
    "context": (lambda actor, data: context(actor, data), False, False),
    "replies": (list_replies, True, False),
    "reply": (lambda actor, video, data: post(actor, video, data, _uuid(data["comment_id"])), True, True),
    "edit": (lambda actor, data: edit(actor, data), False, True),
    "delete": (lambda actor, data: delete(actor, data), False, True),
    "creator_remove": (creator_remove, True, True),
    "settings": (video_settings, True, True),
    "settings_read": (read_settings, True, False),
    "pin": (pin, True, True),
    "held": (held, True, False),
    "release": (release, True, True),
    "defaults": (lambda actor, data: defaults(actor, data), False, True),
    "defaults_read": (lambda actor, data: read_defaults(actor, data), False, False),
    "blocks": (lambda actor, data: blocks(actor, data), False, False),
    "block": (lambda actor, data: block(actor, data), False, True),
    "unblock": (lambda actor, data: unblock(actor, data), False, True),
    "configuration": (lambda actor, data: configuration(actor, data, False), False, False),
    "configure": (lambda actor, data: configuration(actor, data, True), False, True),
}
ACTOR_FIELDS = {"account_id", "role", "display_name", "avatar_id", "email_verified", "mfa_verified", "creator_id",
                "posting_allowed"}


def _actor(value):
    if not isinstance(value, dict) or set(value) != ACTOR_FIELDS:
        raise ValueError
    _uuid(value["account_id"])
    if (value["role"] not in ("viewer", "creator", "moderator", "administrator")
            or not isinstance(value["display_name"], str) or len(value["display_name"]) > 120
            or any(type(value[k]) is not bool for k in ("email_verified", "mfa_verified", "posting_allowed"))):
        raise ValueError
    for key in ("creator_id", "avatar_id"):
        if value[key] is not None:
            _uuid(value[key])
    return {**value, "account_id": uuid.UUID(value["account_id"])}


def _video(value):
    if not isinstance(value, dict) or set(value) != {"video_id", "creator_id"}:
        raise ValueError
    _uuid(value["video_id"])
    _uuid(value["creator_id"])
    return value


def _replayed(actor, operation, key, body, apply):
    if not isinstance(key, str) or not 1 <= len(key) <= 200:
        _refuse(400, "idempotency_key_required")
    digest = hashlib.sha256(json.dumps([operation, body], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    previous = CommentIdempotency.objects.filter(
        account_id=actor["account_id"], operation=operation, key=key,
        created_at__gt=timezone.now() - timedelta(hours=IDEMPOTENCY_HOURS)).first()
    if previous is not None:
        if previous.request_hash != digest:
            _refuse(409, "idempotency_conflict")
        return previous.status, previous.response
    CommentIdempotency.objects.filter(account_id=actor["account_id"], operation=operation, key=key).delete()
    status, answer = apply()
    CommentIdempotency.objects.create(account_id=actor["account_id"], operation=operation, key=key,
                                      request_hash=digest, status=status, response=answer)
    return status, answer


def _answer(status, body, retry_after=None):
    if status == 204:
        return HttpResponse(status=204)
    response = JsonResponse(body, status=status)
    if retry_after:
        response["Retry-After"] = str(retry_after)
    return response


@require_POST
def comments_api(request):
    if getattr(request, "service_caller", None) != "gateway":
        return JsonResponse({"detail": "Forbidden", "code": "forbidden"}, status=403)
    try:
        if len(request.body) > 16384:
            raise ValueError
        envelope = json.loads(request.body)
        if not isinstance(envelope, dict) or not {"operation", "actor", "data"} <= set(envelope) or set(envelope) - {
                "operation", "actor", "video", "data", "idempotency_key"}:
            raise ValueError
        operation = envelope["operation"]
        handler, needs_video, write = OPERATIONS[operation]
        actor, data = _actor(envelope["actor"]), envelope["data"]
        if not isinstance(data, dict):
            raise ValueError
        video = _video(envelope.get("video")) if needs_video else None
        if not needs_video and "video" in envelope:
            raise ValueError
        if "comment_id" in data:
            _uuid(data["comment_id"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return JsonResponse({"detail": "Invalid comment request", "code": "invalid_request"}, status=400)
    args = (actor, video, data) if needs_video else (actor, data)
    try:
        with transaction.atomic():
            if write:
                status, body = _replayed(actor, operation, envelope.get("idempotency_key"),
                                         {"video": video, "data": data}, lambda: handler(*args))
            else:
                status, body = handler(*args)
    except Refused as refusal:
        return _answer(refusal.status, {"detail": refusal.detail or refusal.code.replace("_", " ").capitalize(),
                                        "code": refusal.code}, refusal.retry_after)
    except (ValueError, TypeError, KeyError):
        return JsonResponse({"detail": "Invalid comment request", "code": "invalid_request"}, status=400)
    except DatabaseError:
        return JsonResponse({"detail": "Engagement service unavailable", "code": "unavailable"}, status=503)
    return _answer(status, body)


@require_POST
def moderation_comment(request, comment_id):
    """Moderation's only door into comments (`/internal/moderation/comments/<id>`): one operation per call."""
    if getattr(request, "service_caller", None) != "moderation":
        return JsonResponse({"detail": "Forbidden", "code": "forbidden"}, status=403)
    try:
        if len(request.body) > 4096:
            raise ValueError
        envelope = json.loads(request.body or b'{"operation":"read","data":{}}')
        if not isinstance(envelope, dict) or set(envelope) != {"operation", "data"} \
                or not isinstance(envelope["data"], dict):
            raise ValueError
        handler, allowed, write = MODERATION_OPERATIONS[envelope["operation"]]
        data = envelope["data"]
        if set(data) - allowed:
            raise ValueError
        if write:
            with transaction.atomic():
                status, body = handler(comment_id, data)
        else:
            status, body = handler(comment_id, data)
    except Refused as refusal:
        return _answer(refusal.status, {"detail": refusal.detail or "Refused", "code": refusal.code})
    except (ValueError, KeyError, TypeError, AttributeError):
        return JsonResponse({"detail": "Invalid request", "code": "invalid_request"}, status=400)
    except DatabaseError:
        return JsonResponse({"detail": "Engagement service unavailable", "code": "unavailable"}, status=503)
    return _answer(status, body)
