"""The Content-owned shared image pipeline: intents, upload verification, owner views and deletion (P2-E17).

Design: docs/architecture/PHASE-02_Shared_Image_Pipeline.md; wire shapes DOC-205 P2AssetIntent, P2ImageHandoff and
P2ImageView. Only the Gateway may call `image_api`; Content checks the forwarded access token with Identity and derives
the actor from the live session. A malformed request is 400; an invalid session is 401; an unavailable Identity
service, a closed purpose or missing policy, or an unavailable owning domain fails closed with 503;
an actor the owning domain does not authorize, or an asset the actor does not own, is 404. Every purpose is closed
today by its capability flag (DEC-P2-24), so every operation answers 503. Only Identity has registered an authority
(avatar_profile, D-10); the other purposes would still answer 503 with their flags open.

The Gateway routes are `/api/v1/me/image-assets[/{id}[/complete]]` (gateway `own_images`, capability `images`).
`complete` is how Content checks the stored object itself, because a client's return from its upload is not
completion (design step 2).
"""
from datetime import timedelta
import hashlib
import hmac
import json
import logging
import re
from urllib.error import HTTPError, URLError
from uuid import UUID, uuid5

from django.conf import settings
from django.db import DatabaseError, transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_POST
from kombu.exceptions import KombuError

from . import image_authority, image_policy
from . import media_storage as storage
from .internal_client import signed_internal_request
from .models import ImageAsset, ImageDeleteReceipt, ImageDerivative, ImageEvidence

logger = logging.getLogger(__name__)
SHA256 = re.compile(r"[0-9a-f]{64}")
ETAG = re.compile(r'"[A-Za-z0-9-]{1,124}"')
MAX_BODY = 8192
FIELDS = {
    "intent": {"access_token", "idempotency_key", "purpose", "subject_id", "content_type", "size_bytes", "sha256"},
    "complete": {"access_token", "asset_id"},
    "detail": {"access_token", "asset_id"},
    "delete": {"access_token", "asset_id", "idempotency_key"},
}


class ImageError(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status, self.code = status, code


def _session_actor(token):
    if not isinstance(token, str) or not 1 <= len(token) <= 2048:
        raise ImageError(401, "invalid_session")
    try:
        payload = json.dumps({"access_token": token}, separators=(",", ":")).encode()
        with signed_internal_request("identity", "/internal/auth/image-session", method="POST", payload=payload) as peer:
            if peer.status != 200:
                raise ValueError("Unexpected identity response")
            raw = peer.read(1025)
        if len(raw) > 1024:
            raise ValueError("Identity response too large")
        data = json.loads(raw)
        if not isinstance(data, dict) or set(data) != {"actor_id"}:
            raise ValueError("Invalid identity response")
        return UUID(data["actor_id"])
    except HTTPError as error:
        if error.code == 401:
            raise ImageError(401, "invalid_session") from None
        logger.warning("Image session validation unavailable")
        raise ImageError(503, "identity_unavailable") from None
    except (URLError, TimeoutError, OSError, KeyError, TypeError, ValueError, AttributeError, RuntimeError):
        logger.warning("Image session validation unavailable")
        raise ImageError(503, "identity_unavailable") from None


def _response(body, status):
    response = HttpResponse(status=204) if status == 204 else JsonResponse(body, status=status)
    response["Cache-Control"] = "no-store"
    return response


def view(asset):
    """DOC-205 P2ImageView: a derivative id only when ready, a reason code only when rejected."""
    body = {"id": str(asset.id), "state": asset.state, "purpose": asset.purpose, "subject_id": str(asset.subject_id)}
    if asset.state == ImageAsset.State.READY:
        body["derivative_id"] = str(asset.derivative_id)
    if asset.state == ImageAsset.State.REJECTED:
        body["reason_code"] = asset.reason_code
    return body


def evidence(kind, *, purpose, subject_id, actor_id=None, asset_id=None, reason_code=None, policy_digest=""):
    ImageEvidence.objects.create(kind=kind, purpose=purpose, subject_id=subject_id, actor_id=actor_id,
                                 asset_id=asset_id, reason_code=reason_code, policy_digest=policy_digest)


def _policy(purpose):
    try:
        return image_policy.for_purpose(purpose)
    except image_policy.PolicyUnavailable:
        raise ImageError(503, "policy_unavailable") from None


def _replay_window_open(created_at, policy, now):
    """DEC-P2-27 O7: an idempotency key answers its first result for the approved expiry, then is refused.

    The key is never reused for new work after the window: the asset id is derived from it, so a late repeat is
    told the key expired instead of silently starting a second upload.
    """
    if now - created_at >= timedelta(hours=policy.idempotency_expiry_hours):
        raise ImageError(409, "idempotency_expired")


def _authorize(purpose, actor_id, subject_id, *, asset=None):
    try:
        decision = image_authority.authorize(purpose, actor_id, subject_id)
    except image_authority.AuthorityUnavailable:
        raise ImageError(503, "owner_authorization_unavailable") from None
    if not decision.allowed:
        evidence("intent_denied" if asset is None else "access_denied", purpose=purpose, subject_id=subject_id,
                 actor_id=actor_id, asset_id=asset.id if asset else None, reason_code="not_authorized")
        raise ImageError(404, "not_found")
    return decision


def _owned(actor_id, asset_id):
    asset = ImageAsset.objects.filter(pk=asset_id, author_id=actor_id, deleted_at__isnull=True).first()
    if asset is None:
        raise ImageError(404, "not_found")
    return asset


def _request_digest(purpose, subject_id, content_type, size, sha256):
    canonical = json.dumps([purpose, str(subject_id), content_type, size, sha256], separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _valid_idempotency_key(key):
    return isinstance(key, str) and 1 <= len(key) <= 200


def create_intent(actor_id, data):
    purpose, content_type, size, digest = data["purpose"], data["content_type"], data["size_bytes"], data["sha256"]
    key = data["idempotency_key"]
    subject_id = UUID(data["subject_id"])
    if (purpose not in image_policy.PURPOSE_OWNERS or content_type not in image_policy.CONTENT_TYPES
            or type(size) is not int or size < 1 or not isinstance(digest, str) or not SHA256.fullmatch(digest)
            or not _valid_idempotency_key(key)):
        raise ValueError("Invalid image intent")
    policy = _policy(purpose)
    if image_policy.CONTENT_TYPES[content_type] not in policy.decoder_allowlist:
        raise ImageError(400, "decoder_not_allowed")
    if size > policy.max_input_bytes[purpose]:
        raise ImageError(400, "input_too_large")
    decision = _authorize(purpose, actor_id, subject_id)
    asset_id = uuid5(actor_id, key)
    request_digest = _request_digest(purpose, subject_id, content_type, size, digest)
    now = timezone.now()
    with transaction.atomic():
        asset = ImageAsset.objects.select_for_update().filter(pk=asset_id).first()
        if asset is not None:
            if asset.author_id != actor_id or asset.request_digest != request_digest:
                raise ImageError(409, "idempotency_conflict")
            _replay_window_open(asset.created_at, policy, now)
            if asset.state != ImageAsset.State.QUARANTINED or asset.source_etag or asset.expires_at <= now:
                raise ImageError(409, "intent_closed")
        else:
            asset = ImageAsset.objects.create(
                id=asset_id, author_id=actor_id, purpose=purpose, subject_id=subject_id,
                subject_revision=decision.subject_revision, content_type=content_type, expected_bytes=size,
                source_sha256=digest, request_digest=request_digest, intent_policy_digest=policy.digest,
                expires_at=now + timedelta(seconds=policy.upload_expiry_seconds))
            evidence("intent_created", purpose=purpose, subject_id=subject_id, actor_id=actor_id, asset_id=asset.id,
                     policy_digest=policy.digest)
    seconds = int((asset.expires_at - timezone.now()).total_seconds())
    if seconds <= 0:
        raise ImageError(409, "intent_closed")
    return _response({"asset_id": str(asset.id),
                      "upload_url": storage.sign_image_upload(asset.quarantine_key, content_type, size, seconds),
                      "expires_at": asset.expires_at.isoformat(),
                      # DOC-205 P2ImageHandoff.upload_headers: the client sends these signed headers unchanged.
                      "upload_headers": storage.image_upload_headers(content_type, size)}, 202)


def _enqueue(asset_id):
    from .media_tasks import process_image

    # The scoped Content broker account may publish only to its own exchange (as for video, media_api._enqueue).
    process_image.apply_async(args=[str(asset_id)], queue="kolovibe.content.media",
                              exchange="kolovibe.content.media", routing_key="kolovibe.content.media", retry=False)


def _queue(asset_id):
    """Best effort after commit: a broker outage leaves the asset processing, and calling `complete` again requeues."""
    try:
        _enqueue(asset_id)
    except (KombuError, OSError, RuntimeError, ImportError):
        logger.warning("Image processing could not be queued; completing again will retry")


def complete(actor_id, asset_id):
    """Verify the stored quarantine object server-side, then hand the asset to the media worker."""
    asset = _owned(actor_id, asset_id)
    policy = _policy(asset.purpose)
    decision = _authorize(asset.purpose, actor_id, asset.subject_id, asset=asset)
    if decision.subject_revision != asset.subject_revision:
        raise ImageError(409, "stale_subject")
    if asset.state == ImageAsset.State.QUARANTINED:
        try:
            length, content_type, etag = storage.inspect_upload(asset.quarantine_key)
        except storage.ObjectMissing:
            raise ImageError(409, "upload_missing") from None
        matches = (length == asset.expected_bytes and content_type == asset.content_type
                   and isinstance(etag, str) and ETAG.fullmatch(etag) is not None)
        with transaction.atomic():
            asset = ImageAsset.objects.select_for_update().filter(pk=asset.pk, deleted_at__isnull=True).first()
            if asset is None:
                raise ImageError(404, "not_found")
            if asset.state == ImageAsset.State.QUARANTINED:
                asset.state = ImageAsset.State.PROCESSING if matches else ImageAsset.State.REJECTED
                asset.source_etag = etag if matches else ""
                asset.reason_code = None if matches else "storage_mismatch"
                asset.state_changed_at = timezone.now()
                asset.save(update_fields=["state", "source_etag", "reason_code", "state_changed_at"])
                evidence("upload_verified" if matches else "upload_rejected", purpose=asset.purpose,
                         subject_id=asset.subject_id, actor_id=actor_id, asset_id=asset.id,
                         reason_code=asset.reason_code, policy_digest=policy.digest)
                if matches:
                    transaction.on_commit(lambda asset_id=asset.id: _queue(asset_id))
                return _response(view(asset), 202 if matches else 200)
    if asset.state == ImageAsset.State.PROCESSING:
        _queue(asset.id)
        return _response(view(asset), 202)
    return _response(view(asset), 200)


def detail(actor_id, asset_id):
    asset = _owned(actor_id, asset_id)
    _policy(asset.purpose)
    _authorize(asset.purpose, actor_id, asset.subject_id, asset=asset)
    return _response(view(asset), 200)


def delete(actor_id, asset_id, idempotency_key):
    """Hide the asset from every use at once. Bytes are kept until a reviewed retention purge (DEC-P2-04): no
    destructive storage operation runs here."""
    asset = ImageAsset.objects.filter(pk=asset_id, author_id=actor_id).first()
    if asset is None:
        raise ImageError(404, "not_found")
    policy = _policy(asset.purpose)
    _authorize(asset.purpose, actor_id, asset.subject_id, asset=asset)
    key_digest = hmac.new(settings.SECRET_KEY.encode(), ("image-delete\0" + idempotency_key).encode(),
                          hashlib.sha256).hexdigest()
    request_digest = hashlib.sha256(json.dumps(["delete", str(asset_id)], separators=(",", ":")).encode()).hexdigest()
    with transaction.atomic():
        current = ImageAsset.objects.select_for_update().filter(pk=asset.pk, author_id=actor_id).first()
        if current is None:
            raise ImageError(404, "not_found")
        lookup = {"actor_id": actor_id, "asset_id": current.id, "key_digest": key_digest}
        receipt = ImageDeleteReceipt.objects.filter(**lookup).first()
        if receipt is not None:
            if receipt.request_digest != request_digest:
                raise ImageError(409, "idempotency_conflict")
            _replay_window_open(receipt.created_at, policy, timezone.now())
            return _response(receipt.body, receipt.status)
        if current.state != ImageAsset.State.DELETED:
            now = timezone.now()
            current.state, current.deleted_at, current.state_changed_at = ImageAsset.State.DELETED, now, now
            current.derivative_id = current.lease_id = current.lease_until = None
            current.save(update_fields=["state", "deleted_at", "state_changed_at", "derivative_id", "lease_id",
                                        "lease_until"])
            evidence("deleted", purpose=current.purpose, subject_id=current.subject_id, actor_id=actor_id,
                     asset_id=current.id, policy_digest=policy.digest)
        receipt = ImageDeleteReceipt.objects.create(**lookup, request_digest=request_digest, status=204, body=None)
        return _response(receipt.body, receipt.status)


def attachable(asset_id, purpose, subject_id, subject_revision):
    """What an owning domain may attach: a ready asset of exactly this purpose, subject and revision, or None.

    The owning domain still checks the actor's current authority and owns attachment approval (design step 6).
    `attachment_api` exposes it to the purpose's owning service only.
    """
    asset = ImageAsset.objects.filter(pk=asset_id, purpose=purpose, subject_id=subject_id,
                                      state=ImageAsset.State.READY, deleted_at__isnull=True).first()
    if asset is None or asset.subject_revision != subject_revision:
        return None
    return {"asset_id": str(asset.id), "derivative_id": str(asset.derivative_id), "author_id": str(asset.author_id),
            "subject_revision": asset.subject_revision}


@require_POST
def image_api(request, operation):
    if getattr(request, "service_caller", None) != "gateway":
        return _response({"detail": "Forbidden"}, 403)
    try:
        if len(request.body) > MAX_BODY:
            raise ValueError("Request too large")
        data = json.loads(request.body)
        if operation not in FIELDS or not isinstance(data, dict) or set(data) != FIELDS[operation]:
            raise ValueError("Invalid image request")
        actor_id = _session_actor(data["access_token"])
        if operation == "intent":
            return create_intent(actor_id, data)
        asset_id = UUID(data["asset_id"])
        if operation == "delete":
            if not _valid_idempotency_key(data["idempotency_key"]):
                raise ValueError("Invalid idempotency key")
            return delete(actor_id, asset_id, data["idempotency_key"])
        return {"complete": complete, "detail": detail}[operation](actor_id, asset_id)
    except ImageError as error:
        return _response({"detail": error.code, "code": error.code}, error.status)
    except (storage.StorageUnavailable, storage.ObjectChanged, DatabaseError, KombuError, RuntimeError, OSError):
        return _response({"detail": "Images temporarily unavailable", "code": "unavailable"}, 503)
    except (ValueError, TypeError, AttributeError, KeyError):
        return _response({"detail": "Invalid image request", "code": "invalid_request"}, 400)


ATTACHMENT_FIELDS = {"purpose", "asset_id", "subject_id", "subject_revision"}


@require_POST
def attachment_api(request):
    """The owning domain asks whether one asset may be attached (design step 6). Only that purpose's owner may ask.

    The answer is the `attachable` binding, or 404 when the asset is not ready for exactly this purpose, subject and
    revision. No URL, key or image byte is ever returned.
    """
    try:
        if len(request.body) > MAX_BODY:
            raise ValueError("Request too large")
        data = json.loads(request.body)
        if not isinstance(data, dict) or set(data) != ATTACHMENT_FIELDS:
            raise ValueError("Invalid attachment request")
        purpose, revision = data["purpose"], data["subject_revision"]
        if purpose not in image_policy.PURPOSE_OWNERS or type(revision) is not int or revision < 0:
            raise ValueError("Invalid attachment request")
        asset_id, subject_id = UUID(data["asset_id"]), UUID(data["subject_id"])
    except (ValueError, TypeError, AttributeError, KeyError):
        return _response({"detail": "Invalid attachment request", "code": "invalid_request"}, 400)
    owner = image_policy.PURPOSE_OWNERS[purpose]
    if owner is None or getattr(request, "service_caller", None) != owner:
        return _response({"detail": "Forbidden"}, 403)
    try:
        binding = attachable(asset_id, purpose, subject_id, revision)
    except DatabaseError:
        return _response({"detail": "Images temporarily unavailable", "code": "unavailable"}, 503)
    if binding is None:
        return _response({"detail": "not_found", "code": "not_found"}, 404)
    return _response(binding, 200)


READ_FIELDS = {"purpose", "asset_id", "derivative_id", "variant"}
READ_SECONDS = 120  # long enough to load one preview; a signed URL never grants later access (design step 7)


@require_POST
def read_api(request):
    """The owning domain, having authorized this reader, asks for one short signed read of one derivative variant.

    Only the purpose's owner may ask, only for a ready, undeleted asset whose current derivative is the one named.
    """
    try:
        if len(request.body) > MAX_BODY:
            raise ValueError("Request too large")
        data = json.loads(request.body)
        if not isinstance(data, dict) or set(data) != READ_FIELDS:
            raise ValueError("Invalid read request")
        purpose, variant = data["purpose"], data["variant"]
        if purpose not in image_policy.PURPOSE_OWNERS or not isinstance(variant, str) or not re.fullmatch(
                r"[a-z][a-z0-9_]{0,31}", variant):
            raise ValueError("Invalid read request")
        asset_id, derivative_id = UUID(data["asset_id"]), UUID(data["derivative_id"])
    except (ValueError, TypeError, AttributeError, KeyError):
        return _response({"detail": "Invalid read request", "code": "invalid_request"}, 400)
    owner = image_policy.PURPOSE_OWNERS[purpose]
    if owner is None or getattr(request, "service_caller", None) != owner:
        return _response({"detail": "Forbidden"}, 403)
    try:
        asset = ImageAsset.objects.filter(pk=asset_id, purpose=purpose, derivative_id=derivative_id,
                                          state=ImageAsset.State.READY, deleted_at__isnull=True).first()
        stored = (ImageDerivative.objects.filter(asset_id=asset_id, variant=variant).first()
                  if asset is not None else None)
        if stored is None:
            return _response({"detail": "not_found", "code": "not_found"}, 404)
        url = storage.sign_image_read(stored.storage_key, READ_SECONDS)
    except (DatabaseError, storage.StorageUnavailable, RuntimeError, OSError):
        return _response({"detail": "Images temporarily unavailable", "code": "unavailable"}, 503)
    return _response({"url": url, "expires_in": READ_SECONDS}, 200)
