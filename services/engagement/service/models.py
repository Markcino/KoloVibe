import uuid

from django.db import models
from django.utils import timezone


class VideoLike(models.Model):
    video_id = models.UUIDField()
    account_id = models.UUIDField()
    creator_id = models.UUIDField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(default=timezone.now, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["video_id", "account_id"], name="unique_video_account_like"),
        ]


class CreatorFollow(models.Model):
    creator_id = models.UUIDField()
    account_id = models.UUIDField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["creator_id", "account_id"], name="unique_creator_account_follow"),
        ]


class WatchSession(models.Model):
    session_id = models.UUIDField(default=uuid.uuid4, unique=True)
    account_id = models.UUIDField()
    video_id = models.UUIDField()
    creator_user_id = models.UUIDField()
    duration_ms = models.PositiveIntegerField()
    revision = models.PositiveIntegerField()
    started_at = models.DateTimeField()
    last_sample_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    position_ms = models.PositiveIntegerField(default=0)
    qualified_at = models.DateTimeField(null=True)
    invalidated = models.BooleanField(default=False)

    class Meta:
        indexes = [models.Index(fields=["video_id", "qualified_at"], name="eng_watch_video_qual_idx")]
        constraints = [
            models.UniqueConstraint(fields=["account_id", "video_id"], name="watch_account_video_unique"),
        ]


class QualifiedWatch(models.Model):
    """A server-qualified play retained when the renewable session is replaced.

    Qualification identity/time never changes. Only validated progress from the
    same session may increase watched_ms; null represents unknown legacy time.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session_id = models.UUIDField(db_index=True)
    account_id = models.UUIDField()
    video_id = models.UUIDField()
    creator_user_id = models.UUIDField()
    qualified_at = models.DateTimeField()
    duration_ms = models.PositiveIntegerField()
    watched_ms = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["account_id", "video_id", "qualified_at"], name="qualified_watch_once"),
            models.CheckConstraint(condition=models.Q(watched_ms__isnull=True)
                                   | models.Q(watched_ms__lte=models.F("duration_ms")), name="qualified_time_within_duration"),
        ]
        indexes = [models.Index(fields=["qualified_at", "video_id"], name="eng_qualified_range_idx"),
                   models.Index(fields=["video_id", "qualified_at"], name="eng_qualified_video_idx"),
                   models.Index(fields=["creator_user_id", "qualified_at"], name="eng_qualified_creator_idx")]


class VideoShare(models.Model):
    """One share intent per account/video/UTC day; no reward is emitted."""

    account_id = models.UUIDField()
    video_id = models.UUIDField()
    creator_id = models.UUIDField(db_index=True)
    day = models.DateField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account_id", "video_id", "day"], name="unique_daily_video_share")]
        indexes = [models.Index(fields=["creator_id", "day"], name="eng_share_creator_day_idx")]


class FraudHold(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account_id = models.UUIDField()
    video_id = models.UUIDField(db_index=True)
    reason_code = models.CharField(max_length=64)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["active", "video_id", "id"], name="eng_active_hold_scope")]


class CommentAuthor(models.Model):
    """FP-CM: the public face of a commenting account. `public_id` is what other people see and block; the account id
    never leaves Engagement. The display name is the one Identity reported at the account's latest comment, and so is
    `avatar_id`, the approved profile photo's id (D-10); Identity checks it again each time the app asks to show it."""

    account_id = models.UUIDField(primary_key=True)
    public_id = models.UUIDField(unique=True, default=uuid.uuid4)
    display_name = models.CharField(max_length=120)
    avatar_id = models.UUIDField(null=True, blank=True)


class Comment(models.Model):
    """FP-CM: a plain-text comment on a published video, or a reply one level deep (CM-R-004)."""

    class State(models.TextChoices):
        PUBLISHED = "published"
        HELD = "held"          # matched the creator's word list; visible to its author and the video owner only
        REMOVED = "removed"    # by the video's creator or the platform
        DELETED = "deleted"    # by its author, or by account erasure

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    video_id = models.UUIDField()
    video_creator_id = models.UUIDField()
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="replies")
    author_account_id = models.UUIDField(null=True, blank=True)
    text = models.TextField(null=True, blank=True)
    # Earlier texts, kept for moderators only (CM-R-006); cleared on deletion and erasure.
    history = models.JSONField(default=list)
    state = models.CharField(max_length=10, choices=State.choices, default=State.PUBLISHED)
    platform_hidden = models.BooleanField(default=False)  # CM-R-013: hidden pending a moderation decision
    removal_source = models.CharField(max_length=10, blank=True, default="")
    decision_id = models.UUIDField(null=True, blank=True)
    # Moderation decisions already applied (most recent 50), so a redelivered decision changes nothing twice.
    applied_decisions = models.JSONField(default=list, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["video_id", "created_at"], name="eng_comment_video_idx"),
                   models.Index(fields=["parent", "created_at"], name="eng_comment_parent_idx"),
                   models.Index(fields=["author_account_id", "created_at"], name="eng_comment_author_idx")]
        constraints = [models.CheckConstraint(condition=models.Q(state__in=["removed", "deleted"], text__isnull=True)
                                              | models.Q(state__in=["published", "held"], text__isnull=False),
                                              name="eng_comment_text_matches_state")]


class VideoCommentSettings(models.Model):
    """CM-R-009 to CM-R-011: the video owner's choices. Absent means the creator's defaults applied at first use."""

    video_id = models.UUIDField(primary_key=True)
    creator_id = models.UUIDField()
    enabled = models.BooleanField(default=True)
    word_list = models.JSONField(default=list)
    pinned = models.ForeignKey(Comment, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    version = models.PositiveIntegerField(default=1)


class CreatorCommentDefaults(models.Model):
    creator_id = models.UUIDField(primary_key=True)
    default_mode = models.CharField(max_length=10, default="open")
    word_list = models.JSONField(default=list)
    version = models.PositiveIntegerField(default=1)


class CommentBlock(models.Model):
    """CM-R-015: neither account sees the other's comments or replies, and neither can reply to the other."""

    blocker_account_id = models.UUIDField()
    blocked_account_id = models.UUIDField()
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["blocker_account_id", "blocked_account_id"],
                                               name="eng_comment_block_once")]


class CommentConfiguration(models.Model):
    """The administrator-set values FP-CM leaves to the owner with no default (per-video flood limit, retention
    policy). One row; posting fails closed until both are set."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    per_video_flood_limit = models.PositiveIntegerField(null=True, blank=True)
    retention_policy_id = models.UUIDField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    changed_by = models.UUIDField(null=True, blank=True)
    reason_code = models.CharField(max_length=80, blank=True, default="")


class CommentIdempotency(models.Model):
    """CM-R-005: the first successful answer to (account, operation, key) is replayed; a different request under the
    same key is refused."""

    id = models.BigAutoField(primary_key=True)
    account_id = models.UUIDField()
    operation = models.CharField(max_length=40)
    key = models.CharField(max_length=200)
    request_hash = models.CharField(max_length=64)
    status = models.PositiveSmallIntegerField()
    response = models.JSONField(null=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account_id", "operation", "key"], name="eng_comment_idem_once")]


class ViewsSnapshot(models.Model):
    """A finalized calendar month (UTC) of qualified views per creator account (DEC-P2-27 O11; audit BE-10/11).

    Written once with all its rows and its domain fact in one transaction, and never changed: Finance verifies the
    rows against `snapshot_hash` and uses them as allocation weights only. A view has no money value."""
    snapshot_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    period = models.CharField(max_length=7, unique=True)
    rule_version = models.CharField(max_length=80)
    snapshot_hash = models.CharField(max_length=64)
    row_count = models.PositiveIntegerField()
    total_views = models.BigIntegerField()
    finalized_at = models.DateTimeField(default=timezone.now)


class ViewsSnapshotRow(models.Model):
    snapshot = models.ForeignKey(ViewsSnapshot, on_delete=models.PROTECT, related_name="rows")
    creator_account_id = models.UUIDField()
    qualified_views = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["snapshot", "creator_account_id"], name="eng_views_snapshot_row_once"),
            models.CheckConstraint(condition=models.Q(qualified_views__gte=1), name="eng_views_snapshot_row_positive"),
        ]
