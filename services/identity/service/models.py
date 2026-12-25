"""Identity-owned account data. Public roles are never accepted from a client."""

import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.contrib.auth.password_validation import validate_password
from django.core.validators import validate_email
from django.db import models
from django.utils import timezone


class AccountManager(BaseUserManager):
    def create_user(self, email, password, display_name):
        if not email:
            raise ValueError("An email address is required")
        if not password:
            raise ValueError("A password is required")
        if len(password) > 128:
            raise ValueError("Password exceeds the allowed length")
        display_name = display_name.strip()
        if not 2 <= len(display_name) <= 80:
            raise ValueError("Display name must be between 2 and 80 characters")
        normalized = email.strip().casefold()
        validate_email(normalized)
        account = self.model(email=normalized, display_name=display_name)
        validate_password(password, user=account)
        account.set_password(password)
        account.save(using=self._db)
        return account

    def create_superuser(self, *args, **kwargs):
        raise RuntimeError("Privileged account creation requires approved MFA and audit controls")


class Account(AbstractBaseUser, PermissionsMixin):
    class Role(models.TextChoices):
        VIEWER = "viewer", "Viewer"
        CREATOR = "creator", "Creator"
        MODERATOR = "moderator", "Moderator"
        ADMINISTRATOR = "administrator", "Administrator"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    display_name = models.CharField(max_length=80)
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.VIEWER)
    is_active = models.BooleanField(default=True)
    privacy_deactivation_request_id = models.UUIDField(null=True, blank=True, editable=False)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    # O12 age gate: when the person confirmed at sign-up that they meet the minimum age, and the minimum then in force.
    # The date of birth itself is never stored (data minimization). Null for accounts created before the gate.
    age_confirmed_at = models.DateTimeField(null=True, blank=True)
    age_minimum_years = models.PositiveSmallIntegerField(null=True, blank=True)
    # D-10 profile photo: the revision an avatar image is bound to. Content asks Identity for it (avatar_authority);
    # attaching or removing a photo bumps it, so an image made for an older revision can never be attached.
    avatar_revision = models.PositiveIntegerField(default=0)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["display_name"]
    objects = AccountManager()

    def __str__(self):
        return str(self.id)


class LoginSession(models.Model):
    """A revocable device session; raw refresh credentials never enter the database."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="login_sessions")
    family_id = models.UUIDField(default=uuid.uuid4, db_index=True)
    refresh_digest = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    rotated_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    authenticated_role = models.CharField(max_length=16, default="viewer")
    mfa_verified_at = models.DateTimeField(null=True, blank=True)


class UsedRefreshToken(models.Model):
    """Retains consumed digests until expiry so replay revokes the token family."""

    digest = models.CharField(max_length=64, primary_key=True)
    family_id = models.UUIDField(db_index=True)
    expires_at = models.DateTimeField()


class LoginThrottle(models.Model):
    """A bounded, hashed account-and-origin key for local login throttling."""

    key = models.CharField(max_length=64, primary_key=True)
    failures = models.PositiveSmallIntegerField(default=0)
    window_started_at = models.DateTimeField()


class CodeKind(models.TextChoices):
    """`token` rows are the retired 64-character links; `code` rows are six digits (ADR-013 A-1)."""

    TOKEN = "token", "Legacy long token"
    CODE = "code", "Six-digit code"


class EmailVerification(models.Model):
    """Single-use email proof. Only a keyed verifier is stored, never the raw code."""

    digest = models.CharField(max_length=64, primary_key=True)
    account = models.ForeignKey(Account, on_delete=models.CASCADE)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    kind = models.CharField(max_length=5, choices=CodeKind.choices, default=CodeKind.CODE)
    issue_id = models.UUIDField(default=uuid.uuid4, editable=False)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)


class PasswordReset(models.Model):
    """Single-use password reset proof. Raw codes are delivered by mail only."""

    digest = models.CharField(max_length=64, primary_key=True)
    account = models.ForeignKey(Account, on_delete=models.CASCADE)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    kind = models.CharField(max_length=5, choices=CodeKind.choices, default=CodeKind.CODE)
    issue_id = models.UUIDField(default=uuid.uuid4, editable=False)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)


class ReauthenticationToken(models.Model):
    """Short-lived, single-use proof bound to one account and login session."""

    digest = models.CharField(max_length=64, primary_key=True)
    account = models.ForeignKey(Account, on_delete=models.CASCADE)
    session = models.ForeignKey(LoginSession, on_delete=models.CASCADE)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)


class StepUpProof(models.Model):
    """Decision G: a short-lived, single-use proof of fresh reauthentication for one purpose.

    Bound to the account and login session that obtained it, the purpose, the service that may accept it
    (audience) and, where the purpose names one, the resource it was obtained for. Only a digest is stored.
    """

    digest = models.CharField(max_length=64, primary_key=True)
    account = models.ForeignKey(Account, on_delete=models.CASCADE)
    session = models.ForeignKey(LoginSession, on_delete=models.CASCADE)
    purpose = models.CharField(max_length=64)
    audience = models.CharField(max_length=32)
    resource_id = models.UUIDField(null=True, blank=True)
    # Action-bound purposes (step_up.ACTION_BOUND): the SHA-256 of the one action this proof was issued for, or ""
    # when the client bound only the purpose and resource; the action is then bound when the proof is consumed.
    action_digest = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["expires_at"], name="step_up_expiry")]


class EventReplayRecord(models.Model):
    """Auditable administrator replay request; stores identifiers and integrity metadata, never an event payload."""

    class Result(models.TextChoices):
        PENDING = "pending", "Pending"
        QUEUED = "queued", "Queued through the owning producer"
        REFUSED = "refused", "Refused"
        UNAVAILABLE = "unavailable", "Unavailable"
        RECOVERED = "recovered", "Recovered before producer contact"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    attempt_id = models.UUIDField(null=True, blank=True, unique=True, editable=False)
    actor = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="event_replays")
    producer = models.CharField(max_length=16)
    consumer = models.CharField(max_length=16)
    route = models.CharField(max_length=100)
    event_id = models.UUIDField(db_index=True)
    event_type = models.CharField(max_length=100)
    record_version = models.PositiveSmallIntegerField(default=2)
    event_version = models.PositiveSmallIntegerField()
    envelope_digest = models.CharField(max_length=64)
    reason_code = models.CharField(max_length=64)
    change_ticket = models.CharField(max_length=128)
    action_digest = models.CharField(max_length=64)
    step_up_digest = models.CharField(max_length=64, blank=True, default="")
    evidence_digest = models.CharField(max_length=64, blank=True, default="")
    evidence_reference = models.CharField(max_length=160, blank=True, default="")
    evidence_confirmed_at = models.DateTimeField(null=True, blank=True)
    result = models.CharField(max_length=12, choices=Result.choices, default=Result.PENDING)
    requested_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["producer", "event_id", "requested_at"], name="identity_replay_lookup")]


class NotificationPreferences(models.Model):
    """Account-owned delivery choices; no delivery is enabled by this record."""

    account = models.OneToOneField(Account, on_delete=models.CASCADE, primary_key=True)
    email_notifications = models.BooleanField(default=False)
    push_notifications = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)
    # FP-NT NT-R-004 and NT-R-010: per-category channel choices and quiet hours. Empty means the registry defaults
    # (notifications.CATEGORY_DEFAULTS). `version` is the revision a client must echo to change them (409 otherwise).
    categories = models.JSONField(default=dict)
    quiet_hours = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)


class PrivacyRequest(models.Model):
    """A person's access or deletion request and its administrative review (Decision C).

    received -> in_review -> declined, or -> processing once an administrator approves. An approved deletion
    deactivates the account and revokes its sessions at once; `completed` is reached only when every service has
    confirmed its part with nothing retained and Identity has de-identified the account, never by hand. Retention periods are not decided here (ADR-020).
    """

    class Kind(models.TextChoices):
        ACCESS = "access", "Access"
        DELETION = "deletion", "Deletion"

    class Status(models.TextChoices):
        RECEIVED = "received", "Received"
        IN_REVIEW = "in_review", "In review"
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        DECLINED = "declined", "Declined"

    OPEN = ("received", "in_review", "processing")

    class Decline(models.TextChoices):
        IDENTITY_NOT_CONFIRMED = "IDENTITY_NOT_CONFIRMED", "The requester's identity could not be confirmed"
        DUPLICATE_REQUEST = "DUPLICATE_REQUEST", "The same request is already being handled"
        WITHDRAWN = "WITHDRAWN", "The person withdrew the request"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.PROTECT)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.RECEIVED, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.UUIDField(null=True, blank=True)
    review_started_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    lifecycle_policy_id = models.CharField(max_length=64, blank=True, db_default="", editable=False)
    lifecycle_started_at = models.DateTimeField(null=True, blank=True, editable=False)
    recovered_at = models.DateTimeField(null=True, blank=True, editable=False)
    decline_code = models.CharField(max_length=32, choices=Decline.choices, blank=True, db_default="")
    # The retention policy whose approved evidence categories stayed when this request completed; empty when nothing
    # was retained (service/retention_policy.py).
    completed_under_policy = models.CharField(max_length=64, blank=True, db_default="", editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["account", "kind"], condition=models.Q(status__in=["received", "in_review", "processing"]),
                name="unique_open_privacy_request_kind"),
            models.CheckConstraint(
                condition=~models.Q(status="declined") | ~models.Q(decline_code=""),
                name="privacy_request_decline_has_code"),
            models.CheckConstraint(
                condition=(
                    models.Q(lifecycle_policy_id="", lifecycle_started_at__isnull=True)
                    | (~models.Q(lifecycle_policy_id="") & models.Q(
                        kind="deletion", lifecycle_started_at__isnull=False))
                ),
                name="privacy_request_lifecycle_is_complete"),
            models.CheckConstraint(
                condition=(
                    models.Q(recovered_at__isnull=True)
                    | models.Q(recovered_at__isnull=False, status="declined", decline_code="WITHDRAWN",
                               lifecycle_policy_id__gt="")
                ),
                name="privacy_request_recovery_is_withdrawn"),
        ]


class ErasureJob(models.Model):
    """One service's part of an approved deletion (Decision C slice 2a).

    `counts` is what the service removed per category; `retained` names categories it kept because their handling
    still waits on a retention decision. Both are category names and numbers only, never personal data.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.ForeignKey(PrivacyRequest, on_delete=models.PROTECT, related_name="erasure_jobs")
    service = models.CharField(max_length=16)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    counts = models.JSONField(default=dict)
    retained = models.JSONField(default=list)
    # Creators job only: the creator profile id Creators reported, which Moderation and Content key records by.
    creator_id = models.UUIDField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["request", "service"], name="one_erasure_job_per_service")]


class AccountHold(models.Model):
    """A legal or investigative hold that stops an account's deletion from being approved (Decision C).

    Which situations justify a hold, and for how long, is a legal decision; these codes only name the reason.
    `note` is the administrator's private explanation and is never sent to the account holder.
    """

    class Reason(models.TextChoices):
        LEGAL_CLAIM = "LEGAL_CLAIM", "A legal claim or dispute"
        AUTHORITY_REQUEST = "AUTHORITY_REQUEST", "A request from a competent authority"
        FRAUD_INVESTIGATION = "FRAUD_INVESTIGATION", "A fraud or security investigation"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="holds")
    reason_code = models.CharField(max_length=32, choices=Reason.choices)
    note = models.CharField(max_length=500)
    placed_by = models.UUIDField()
    placed_at = models.DateTimeField()
    released_by = models.UUIDField(null=True, blank=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.CheckConstraint(
            condition=models.Q(released_by__isnull=True, released_at__isnull=True)
            | models.Q(released_by__isnull=False, released_at__isnull=False),
            name="account_hold_release_pair")]


class TotpFactor(models.Model):
    account = models.OneToOneField(Account, on_delete=models.CASCADE)
    encrypted_secret = models.TextField()
    last_step = models.BigIntegerField(default=-1)
    created_at = models.DateTimeField(auto_now_add=True)


class RecoveryCode(models.Model):
    account = models.ForeignKey(Account, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)
    used_at = models.DateTimeField(null=True, blank=True)


class MfaChallenge(models.Model):
    digest = models.CharField(max_length=64, primary_key=True)
    account = models.ForeignKey(Account, on_delete=models.CASCADE)
    role = models.CharField(max_length=16)
    throttle_key = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    failures = models.PositiveSmallIntegerField(default=0)
    used_at = models.DateTimeField(null=True, blank=True)


class SecurityEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor_id = models.UUIDField(null=True)
    kind = models.CharField(max_length=64)
    occurred_at = models.DateTimeField(default=timezone.now)


class AuditDelivery(models.Model):
    event = models.OneToOneField(SecurityEvent, on_delete=models.PROTECT, primary_key=True)
    attempts = models.PositiveIntegerField(default=0)
    delivered_at = models.DateTimeField(null=True)


class ModeratorInvitation(models.Model):
    """Mailbox-bound invitation; no account exists until TOTP enrollment succeeds."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_by = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="moderator_invitations")
    email = models.EmailField(max_length=254)
    display_name = models.CharField(max_length=80)
    reason = models.CharField(max_length=500)
    token_digest = models.CharField(max_length=64, unique=True)
    idempotency_digest = models.CharField(max_length=64)
    payload_digest = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    closed = models.BooleanField(default=False)
    revoked_at = models.DateTimeField(null=True)
    revocation_reason = models.CharField(max_length=500, blank=True)
    accepted_at = models.DateTimeField(null=True)
    accepted_account = models.OneToOneField(Account, on_delete=models.PROTECT, null=True, related_name="moderator_invitation")
    encrypted_secret = models.TextField(blank=True)
    password_hash = models.CharField(max_length=128, blank=True)
    setup_expires_at = models.DateTimeField(null=True)
    failures = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["created_by", "idempotency_digest"], name="moderator_invite_actor_key"),
            models.UniqueConstraint(fields=["email"], condition=models.Q(closed=False), name="moderator_invite_pending_email"),
        ]


class ModeratorInvitationEvent(models.Model):
    """Owning-service correlation; sensitive invitation data is never sent to Audit."""

    event = models.OneToOneField(SecurityEvent, primary_key=True, on_delete=models.PROTECT)
    invitation = models.ForeignKey(ModeratorInvitation, on_delete=models.PROTECT)


class LegalAcceptance(models.Model):
    """Decision B: one row per accepted version of a required legal document. Append-only (database trigger)."""

    class Context(models.TextChoices):
        REGISTRATION = "registration", "Registration"
        UPDATE = "update", "Update"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="legal_acceptances")
    document = models.CharField(max_length=16)
    version = models.CharField(max_length=32)
    sha256 = models.CharField(max_length=64)
    context = models.CharField(max_length=16, choices=Context.choices)
    accepted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["account", "document", "accepted_at"], name="legal_acceptance_lookup")]


class MarketingConsentEvent(models.Model):
    """Decision B: each grant or withdrawal of the optional marketing consent. The latest row is the current state.
    Append-only (database trigger)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="marketing_consents")
    granted = models.BooleanField()
    version = models.CharField(max_length=32)
    sha256 = models.CharField(max_length=64)
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["account", "recorded_at"], name="marketing_consent_lookup")]


class ConsentRecord(models.Model):
    """DOC-205 `P2ConsentState` (DEC-P2-24, DEC-P2-27 O5): each grant or withdrawal of one consent purpose.

    Identity sets every field: the id is the evidence id, `version` and `wording_hash` name the exact published
    wording the person saw, and `source` says which door wrote it. The latest row per account and purpose is the
    current state; none means not granted. Append-only (database trigger)."""

    class Source(models.TextChoices):
        CONSENT_API = "consent_api", "Consent API"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="consent_records")
    purpose = models.CharField(max_length=32)
    version = models.CharField(max_length=40)
    revision = models.PositiveIntegerField()
    granted = models.BooleanField()
    wording_hash = models.CharField(max_length=64)
    source = models.CharField(max_length=40, choices=Source.choices)
    recorded_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["account", "purpose", "recorded_at"], name="consent_record_lookup")]


class AccessExport(models.Model):
    """The assembled copy of a person's data for an approved access request (Decision C, mandate 3.3).

    Each participating service delivers its own part (`AccessExportPart`); Identity assembles its own when the request
    is approved. The export becomes ready when every part has arrived, and can be retrieved only by the account itself,
    after re-authentication, until `expires_at`. The retrieval window is configuration
    (`KOLOVIBE_EXPORT_RETRIEVAL_SECONDS`), an owner decision with no default. Expired data is purged.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.OneToOneField(PrivacyRequest, on_delete=models.PROTECT, related_name="access_export")
    created_at = models.DateTimeField(auto_now_add=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    purged_at = models.DateTimeField(null=True, blank=True)
    retrievals = models.PositiveIntegerField(default=0)


class ErasureCompletionNotice(models.Model):
    """#310 / FP-PV-04: the one email that tells a person their deletion is complete (service/completion_notice.py).

    Queued in the completing transaction, before the account is de-identified, so the address survives the erasure
    only as long as delivery needs it: it is cleared as soon as the notice is sent, fails for good or is withheld. The
    copy id and version name the owner-approved wording it was queued under; a different copy is never sent instead.
    """

    class State(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        WITHHELD = "withheld", "Withheld"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request = models.OneToOneField(PrivacyRequest, on_delete=models.PROTECT, related_name="completion_notice")
    address = models.CharField(max_length=254, blank=True)
    copy_id = models.CharField(max_length=64)
    copy_version = models.PositiveIntegerField()
    state = models.CharField(max_length=8, choices=State.choices, default=State.QUEUED)
    reason = models.CharField(max_length=32, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["state", "next_attempt_at"], name="completion_notice_due")]
        constraints = [models.CheckConstraint(
            condition=models.Q(state="queued") | models.Q(address=""), name="completion_notice_address_only_queued")]


class AccessExportPart(models.Model):
    """One service's part of an access export: its own records of the person, or the names of withheld categories."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    export = models.ForeignKey(AccessExport, on_delete=models.CASCADE, related_name="parts")
    service = models.CharField(max_length=16)
    delivered_at = models.DateTimeField(null=True, blank=True)
    creator_id = models.UUIDField(null=True, blank=True)
    data = models.JSONField(default=dict)
    withheld = models.JSONField(default=list)
    truncated = models.JSONField(default=list)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["export", "service"], name="unique_export_part_service")]


class Notification(models.Model):
    """FP-NT: one inbox item. Created once per (source event, recipient, template key) (NT-R-002). The title is the
    template's generic text; nothing private is stored here, only a typed target the app opens under its own
    authorization. `deleted_at` hides the item from the person but keeps the deduplication key."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="notifications")
    key = models.CharField(max_length=16)
    category = models.CharField(max_length=16)
    template_version = models.PositiveIntegerField()
    event_id = models.UUIDField()
    title = models.CharField(max_length=160)
    target_type = models.CharField(max_length=32, blank=True, default="")
    target_id = models.UUIDField(null=True, blank=True)
    target_context = models.JSONField(default=dict)
    # Only verified ids/type/version needed to repeat the source owner's signed entitlement read. No event body,
    # recipient list, callback URL or signature is retained in this record.
    source_context = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event_id", "account", "key"], name="notification_once")]
        indexes = [models.Index(fields=["account", "-created_at", "-id"], name="notification_inbox"),
                   models.Index(fields=["created_at"], name="notification_age")]


class NotificationDevice(models.Model):
    """A push token bound to the live login session that registered it (NT-R-005). Push goes only to devices whose
    session is still live, so a revoked or expired session gets no further pushes even before the row is removed."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="notification_devices")
    session = models.ForeignKey(LoginSession, on_delete=models.CASCADE, related_name="notification_devices")
    token = models.CharField(max_length=4096)
    token_digest = models.CharField(max_length=64, unique=True)
    platform = models.CharField(max_length=8)
    app_version = models.CharField(max_length=40)
    locale = models.CharField(max_length=30)
    registered_at = models.DateTimeField(default=timezone.now)


class NotificationDelivery(models.Model):
    """One channel's delivery of one notification, with retry state (NT-R-012). Inbox items have no row here: the
    inbox row itself is the delivery."""

    class State(models.TextChoices):
        QUEUED = "queued"
        DELIVERED = "delivered"
        FAILED = "failed"
        SUPPRESSED = "suppressed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name="deliveries")
    channel = models.CharField(max_length=8)
    state = models.CharField(max_length=12, choices=State.choices, default=State.QUEUED)
    reason = models.CharField(max_length=32, blank=True, default="")
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["notification", "channel"], name="notification_channel_once")]
        indexes = [models.Index(fields=["state", "next_attempt_at"], name="notification_delivery_due")]


class NotificationControl(models.Model):
    """NT-R-014: an administrator's switch for one template (`nt_cr_upload`) or channel (`push`, `email`). No row
    means enabled at version 1."""

    key = models.CharField(max_length=80, primary_key=True)
    kind = models.CharField(max_length=8)
    enabled = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)
    reason_code = models.CharField(max_length=80)
    changed_by = models.UUIDField()
    changed_at = models.DateTimeField(default=timezone.now)


class IdempotencyRecord(models.Model):
    """DOC-205 P2Idempotency: the first answer to (account, operation, key) is replayed for the same request and a
    different request under the same key is refused with 409. Records expire after IDEMPOTENCY_HOURS."""

    id = models.BigAutoField(primary_key=True)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name="idempotency_records")
    operation = models.CharField(max_length=64)
    key = models.CharField(max_length=200)
    request_hash = models.CharField(max_length=64)
    status = models.PositiveSmallIntegerField()
    response = models.JSONField(null=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account", "operation", "key"], name="idempotency_once")]
        indexes = [models.Index(fields=["created_at"], name="idempotency_age")]


class ProfilePhoto(models.Model):
    """D-10: a profile photo is a ready Content image bound to the account and its avatar revision.

    Identity holds only ids, never image bytes or URLs. A submitted photo is `pending` and is not public until a
    moderator approves it. At most one photo per account is pending and at most one is approved.
    """

    class State(models.TextChoices):
        PENDING = "pending", "Waiting for review"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        WITHDRAWN = "withdrawn", "Replaced before review"
        REPLACED = "replaced", "Replaced by a newer approved photo"
        REMOVED = "removed", "Removed by the person"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.CASCADE)
    asset_id = models.UUIDField(unique=True)
    derivative_id = models.UUIDField()
    subject_revision = models.PositiveIntegerField()
    state = models.CharField(max_length=10, choices=State.choices, default=State.PENDING)
    reason_code = models.CharField(max_length=16, null=True, blank=True)
    submitted_at = models.DateTimeField(default=timezone.now)
    decided_at = models.DateTimeField(null=True, blank=True)
    # The Moderation decision that approved or rejected this photo; a replay with the same id answers the same.
    decision_id = models.UUIDField(null=True, blank=True, unique=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["account"], condition=models.Q(state="pending"),
                                    name="one_pending_profile_photo"),
            models.UniqueConstraint(fields=["account"], condition=models.Q(state="approved"),
                                    name="one_approved_profile_photo"),
        ]


class OutboundEmail(models.Model):
    """E-18: one transactional email waiting for Identity's mail dispatcher (service/outbound_mail.py).

    Queued in the same transaction as the row it belongs to (a verification or reset code, a registration notice, a
    moderator invitation), so an HTTP request never waits for SMTP. The body is encrypted at rest because it can hold
    a one-time code; the address and the body are cleared as soon as the email is sent, fails for good, expires or is
    superseded by a newer email of the same kind.
    """

    class Kind(models.TextChoices):
        VERIFICATION = "verification", "Email verification code"
        RESET_CODE = "reset_code", "Password reset code"
        REGISTRATION_NOTICE = "registration_notice", "Existing-address registration notice"
        MODERATOR_INVITATION = "moderator_invitation", "Moderator invitation"

    class State(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"
        EXPIRED = "expired", "Expired"
        SUPERSEDED = "superseded", "Superseded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, null=True, blank=True)
    kind = models.CharField(max_length=24, choices=Kind.choices)
    address = models.CharField(max_length=254, blank=True)
    subject = models.CharField(max_length=200)
    encrypted_body = models.TextField(blank=True)
    state = models.CharField(max_length=10, choices=State.choices, default=State.QUEUED)
    reason = models.CharField(max_length=32, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["state", "next_attempt_at"], name="outbound_email_due"),
                   models.Index(fields=["account", "kind", "state"], name="outbound_email_account")]
        constraints = [models.CheckConstraint(
            condition=models.Q(state="queued") | (models.Q(address="") & models.Q(encrypted_body="")),
            name="outbound_email_content_only_queued")]
