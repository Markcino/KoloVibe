"""Lease-backed media-worker processing for shared images (P2-E17 design steps 3, 5 and 6).

The same shape as service/media_processing.py for video: claim a lease, work in a private temporary directory,
upload under fresh Content-generated keys, then publish the result only if the lease, the state and the asset are
still what was claimed. Order of checks on the downloaded bytes: exact digest, signature and structure, claimed
type, decoder allowlist, header geometry against the policy, the configured scanners, and only then FFmpeg. Every
derivative is re-encoded, stripped of metadata segments and inspected again before it is stored.

A missing policy never rejects an upload: the asset stays `processing` and nothing is touched, so the owner's file
is not condemned for a configuration gap. Storage, encoder and database outages release the lease and propagate
for the task's bounded retry. The worker makes no network call to any other service.
"""
from datetime import timedelta
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.db import DatabaseError, connection, transaction
from django.db.models import Q
from django.utils import timezone

from . import image_encoding, image_inspection, image_policy, media_storage
from .images import evidence
from .media_encoding import EncoderUnavailable, InvalidMedia
from .models import ImageAsset, ImageDerivative

# A fixed key for the PostgreSQL transaction-level advisory lock that serializes claims, so the policy's
# worker_concurrency holds across every worker process. It is an identifier, not a limit.
CLAIM_LOCK = int.from_bytes(hashlib.sha256(b"kolovibe.content.images.claim").digest()[:8], "big", signed=True)


class LeaseBusy(Exception):
    pass


def _lease(policy):
    # Long enough for every bounded FFmpeg run plus the decoder version check; derived from the policy only.
    return timedelta(seconds=policy.wall_timeout_seconds * (len(policy.derivative_variants) + 2))


def _claim(asset, policy):
    token, now = uuid4(), timezone.now()
    with transaction.atomic():
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [CLAIM_LOCK])
        busy = (ImageAsset.objects.filter(state=ImageAsset.State.PROCESSING, lease_until__gt=now)
                .exclude(pk=asset.pk).count())
        if busy >= policy.worker_concurrency:
            raise LeaseBusy
        claimed = (ImageAsset.objects.filter(pk=asset.pk, state=ImageAsset.State.PROCESSING, deleted_at__isnull=True)
                   .filter(Q(lease_until__isnull=True) | Q(lease_until__lte=now))
                   .update(lease_id=token, lease_until=now + _lease(policy)))
    if not claimed:
        if ImageAsset.objects.filter(pk=asset.pk, state=ImageAsset.State.PROCESSING).exists():
            raise LeaseBusy
        return None
    return token


def _usage(directory):
    return sum(path.stat().st_size for path in directory.iterdir() if path.is_file())


def _render(asset, policy, directory, token):
    """Validate the original and produce stored derivatives; raises Rejected with a bounded reason."""
    Rejected = image_inspection.Rejected
    if asset.expected_bytes > policy.max_input_bytes[asset.purpose]:
        raise Rejected("input_too_large")
    if asset.expected_bytes > policy.scratch_limit_bytes:
        raise Rejected("scratch_limit")
    source = directory / "source"
    media_storage.download_image(asset.quarantine_key, asset.source_etag, asset.expected_bytes, source)
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != asset.source_sha256:
        raise Rejected("checksum_mismatch")
    info = image_inspection.inspect(data)
    if info.kind != image_policy.CONTENT_TYPES[asset.content_type]:
        raise Rejected("type_mismatch")
    if info.kind not in policy.decoder_allowlist:
        raise Rejected("decoder_not_allowed")
    image_inspection.check_limits(info, policy)
    image_inspection.scan(data, policy.scanners)
    del data
    if _usage(directory) >= policy.scratch_limit_bytes:
        raise Rejected("scratch_limit")
    version = image_encoding.decoder_version(policy)
    outputs = []
    for variant in policy.derivative_variants:
        output = directory / f"{variant.name}.jpg"
        remaining = policy.scratch_limit_bytes - _usage(directory)
        if remaining <= 0:
            raise Rejected("scratch_limit")
        try:
            image_encoding.render(source, info.kind, variant, output, policy,
                                  output_limit=min(policy.max_output_bytes, remaining))
        except image_encoding.RenderTimeout:
            raise Rejected("decode_timeout") from None
        except InvalidMedia:
            raise Rejected("decode_failed") from None
        clean, result = image_inspection.strip_jpeg_metadata(output.read_bytes())
        if (max(result.width, result.height) > variant.max_edge or not 0 < len(clean) <= policy.max_output_bytes
                or result.width > info.width or result.height > info.height):
            raise Rejected("output_invalid")
        output.write_bytes(clean)
        if _usage(directory) > policy.scratch_limit_bytes:
            raise Rejected("scratch_limit")
        outputs.append((variant, output, hashlib.sha256(clean).hexdigest(), result, len(clean)))
    stored = []
    for variant, output, digest, result, size in outputs:
        key = f"images/derivatives/{asset.id}/{token}/{variant.name}.jpg"
        media_storage.put_image_derivative(key, output, policy.max_output_bytes)
        stored.append(ImageDerivative(asset_id=asset.id, variant=variant.name, storage_key=key, sha256=digest,
                                      width=result.width, height=result.height, size_bytes=size))
    return info, version, stored


def _finish(asset, token, policy, *, reason=None, result=None):
    """Publish one outcome under the lease; a lost lease, a deletion or an earlier result wins and this is dropped."""
    with transaction.atomic():
        current = ImageAsset.objects.select_for_update().filter(pk=asset.pk).first()
        if (current is None or current.lease_id != token or current.state != ImageAsset.State.PROCESSING
                or current.deleted_at is not None):
            return False
        now = timezone.now()
        current.lease_id = current.lease_until = None
        current.state_changed_at = now
        current.processed_policy_digest = policy.digest
        fields = ["lease_id", "lease_until", "state_changed_at", "processed_policy_digest", "state"]
        if reason is not None:
            current.state, current.reason_code = ImageAsset.State.REJECTED, reason
            fields.append("reason_code")
        else:
            info, version, derivatives = result
            current.state, current.derivative_id = ImageAsset.State.READY, uuid4()
            current.source_kind, current.source_width, current.source_height = info.kind, info.width, info.height
            current.decoder_version = version
            fields += ["derivative_id", "source_kind", "source_width", "source_height", "decoder_version"]
            ImageDerivative.objects.bulk_create(derivatives)
        current.save(update_fields=fields)
        evidence("processing_rejected" if reason else "processing_ready", purpose=current.purpose,
                 subject_id=current.subject_id, asset_id=current.id, reason_code=reason,
                 policy_digest=policy.digest)
    return True


def _release(asset, token):
    ImageAsset.objects.filter(pk=asset.pk, lease_id=token).update(lease_id=None, lease_until=None)


def process(asset_id):
    """Process one verified upload. Returns the final state it published, or None when it published nothing."""
    asset = ImageAsset.objects.filter(pk=asset_id, state=ImageAsset.State.PROCESSING,
                                      deleted_at__isnull=True).first()
    if asset is None or not asset.source_etag:
        return None
    try:
        policy = image_policy.for_purpose(asset.purpose)
    except image_policy.PolicyUnavailable:
        return None
    token = _claim(asset, policy)
    if token is None:
        return None
    try:
        with TemporaryDirectory(prefix="kolovibe-image-") as directory:
            result = _render(asset, policy, Path(directory), token)
    except image_inspection.Rejected as rejected:
        return ImageAsset.State.REJECTED if _finish(asset, token, policy, reason=rejected.reason) else None
    except media_storage.ObjectMissing:
        return ImageAsset.State.REJECTED if _finish(asset, token, policy, reason="upload_missing") else None
    except media_storage.ObjectChanged:
        return ImageAsset.State.REJECTED if _finish(asset, token, policy, reason="upload_changed") else None
    except (media_storage.StorageUnavailable, EncoderUnavailable, DatabaseError, OSError):
        _release(asset, token)
        raise
    return ImageAsset.State.READY if _finish(asset, token, policy, result=result) else None
