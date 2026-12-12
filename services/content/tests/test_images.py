"""Shared Content image pipeline (#384; P2-E17, DEC-P2-24, DEC-P2-26): policy, inspection, authorization, worker."""
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path
import secrets
import shutil
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
from types import ModuleType
from unittest import skipUnless
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4, uuid5
import zlib

from django.db import DatabaseError, close_old_connections
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings, skipUnlessDBFeature
from django.utils import timezone

from service import image_authority, image_encoding, image_inspection, image_policy, image_processing, images
from service import media_storage
from service.service_auth import CALLER_PATHS as CONTENT_CALLER_PATHS
from service.image_authority import Decision
from service.image_inspection import Rejected
from service.media_encoding import SAFE_ENV, EncoderUnavailable, InvalidMedia
from service.models import ImageAsset, ImageDeleteReceipt, ImageDerivative, ImageEvidence

from . import image_fixtures as fx

REPOSITORY = Path(__file__).resolve().parents[3]


def sha(data):
    return hashlib.sha256(data).hexdigest()


class PolicyTests(SimpleTestCase):
    def test_absent_policy_file_closes_every_purpose(self):
        with override_settings(CONTENT_IMAGE_POLICY=None):
            with self.assertRaises(image_policy.PolicyUnavailable):
                image_policy.load()
            for purpose in fx.PURPOSES:
                with self.assertRaises(image_policy.PolicyUnavailable):
                    image_policy.for_purpose(purpose)

    def test_the_repository_provisional_policy_stays_closed_and_a_null_key_fails_closed(self):
        import yaml

        block = yaml.safe_load((REPOSITORY / "docs/architecture/PHASE-02_Provisional_Policy.yaml").read_text())
        provisional = block["shared_images"]
        with override_settings(CONTENT_IMAGE_POLICY=provisional):
            for purpose in fx.PURPOSES:
                self.assertFalse(image_policy.purpose_enabled(purpose))
                with self.assertRaises(image_policy.PolicyUnavailable) as caught:
                    image_policy.for_purpose(purpose)
                self.assertEqual(caught.exception.key, "purposes")
        # DEC-P2-27 O7 moved the approved values into the live keys (O7PolicyTests checks each one). The capability
        # flags are what keeps every purpose closed, and a later null still closes the pipeline by name.
        opened = dict(provisional, purposes={p: {"capability_enabled": True} for p in fx.PURPOSES})
        with override_settings(CONTENT_IMAGE_POLICY=dict(opened, max_output_bytes=None)):
            with self.assertRaises(image_policy.PolicyUnavailable) as caught:
                image_policy.load()
        self.assertEqual(caught.exception.key, "max_output_bytes")

    def test_every_null_or_missing_key_closes_the_pipeline_and_is_named(self):
        for key in image_policy.KEYS:
            for value in (fx.policy(**{key: None}), {k: v for k, v in fx.POLICY.items() if k != key}):
                with self.subTest(key=key), override_settings(CONTENT_IMAGE_POLICY=value):
                    with self.assertRaises(image_policy.PolicyUnavailable) as caught:
                        image_policy.load()
                    self.assertEqual(caught.exception.key, key)
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(additional_fail_closed_settings={"worker_concurrency": None})):
            with self.assertRaises(image_policy.PolicyUnavailable) as caught:
                image_policy.load()
            self.assertEqual(caught.exception.key, "worker_concurrency")
        sizes = dict(fx.POLICY["max_input_bytes"], avatar_profile=None)
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(max_input_bytes=sizes)):
            with self.assertRaises(image_policy.PolicyUnavailable):
                image_policy.load()

    def test_malformed_or_unimplemented_values_fail_closed(self):
        variant = fx.POLICY["derivative_variants"][0]
        cases = {
            "max_width": [True, 0, -1, 65536, "640", 1.5],
            "max_frames": [2],  # multi-frame needs a later reviewed policy and code
            "upload_expiry_seconds": [604801],  # beyond what a SigV4 URL can carry
            "decoder_allowlist": [[], ["GIF"], ["JPEG", "JPEG"], "JPEG"],
            "metadata_strip_policy": [["EXIF", "maker"], []],
            "scanner_policy": [{"scanners": ["clamav"]}, {"scanners": []}, {"scanners": ["content_structural_v1"],
                                                                            "extra": 1}, ["content_structural_v1"]],
            "derivative_variants": [[], [dict(variant, format="png")], [dict(variant, format=[])],
                                    [variant, dict(variant)],
                                    [dict(variant, max_edge=481)], [dict(variant, quality=1)],
                                    [dict(variant, name="../x")], [dict(variant, extra=1)]],
            "max_decoded_pixels": [640 * 480 + 1],
        }
        for key, values in cases.items():
            for value in values:
                with self.subTest(key=key, value=value), override_settings(CONTENT_IMAGE_POLICY=fx.policy(**{key: value})):
                    with self.assertRaises(image_policy.PolicyUnavailable):
                        image_policy.load()
        for flag in ("svg_enabled", "animated_enabled"):
            with override_settings(CONTENT_IMAGE_POLICY=fx.policy(**{flag: True})):
                with self.assertRaises(image_policy.PolicyUnavailable):
                    image_policy.load()
        purposes = dict(fx.POLICY["purposes"], event_image={"capability_enabled": "yes"})
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(purposes=purposes)):
            with self.assertRaises(image_policy.PolicyUnavailable):
                image_policy.load()

    def test_metadata_policy_requires_every_approved_strip_category(self):
        required = ("EXIF", "GPS", "XMP", "comments")
        for missing in required:
            policy = fx.policy(metadata_strip_policy=[name for name in required if name != missing])
            with self.subTest(missing=missing), override_settings(CONTENT_IMAGE_POLICY=policy):
                with self.assertRaises(image_policy.PolicyUnavailable) as caught:
                    image_policy.load()
                self.assertEqual(caught.exception.key, "metadata_strip_policy")
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(metadata_strip_policy=[*required, "ICC"])):
            self.assertEqual(image_policy.load().metadata_strip_policy, {*required, "ICC"})

    def test_a_complete_policy_loads_with_a_stable_digest_and_each_flag_is_separate(self):
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy()):
            first = image_policy.load()
            self.assertEqual(first.digest, image_policy.load().digest)
            self.assertEqual(first.scanners, ("content_structural_v1",))
            self.assertEqual([v.name for v in first.derivative_variants], ["thumb", "display"])
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(max_width=641)):
            self.assertNotEqual(first.digest, image_policy.load().digest)
        purposes = dict(fx.POLICY["purposes"], ad_creative={"capability_enabled": False})
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(purposes=purposes)):
            image_policy.for_purpose("event_image")
            with self.assertRaises(image_policy.PolicyUnavailable):
                image_policy.for_purpose("ad_creative")
            with self.assertRaises(ValueError):
                image_policy.for_purpose("cover_photo")


class InspectionTests(SimpleTestCase):
    def setUp(self):
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy()):
            self.policy = image_policy.load()

    def rejected(self, data, reason):
        with self.assertRaises(Rejected) as caught:
            info = image_inspection.inspect(data)
            image_inspection.check_limits(info, self.policy)
            image_inspection.scan(data, self.policy.scanners)
        self.assertEqual(caught.exception.reason, reason)

    def test_valid_images_report_type_and_header_geometry(self):
        cases = [(fx.png(20, 10), ("PNG", 20, 10)), (fx.jpeg_structure(30, 15), ("JPEG", 30, 15)),
                 (fx.jpeg_structure(30, 15, sof=0xC2, components=1), ("JPEG", 30, 15)),
                 (fx.webp_lossless(40, 25), ("WebP", 40, 25)), (fx.webp_extended(17, 9), ("WebP", 17, 9))]
        for data, (kind, width, height) in cases:
            info = image_inspection.inspect(data)
            self.assertEqual((info.kind, info.width, info.height, info.frames), (kind, width, height, 1))
            image_inspection.check_limits(info, self.policy)

    def test_signature_decides_the_type_never_a_name_or_claimed_mime(self):
        for data in (b"", b"\x00" * 64, secrets.token_bytes(256), fx.SVG_WITH_SCRIPT, fx.ANIMATED_GIF,
                     b"<html><body>fixture</body></html>", b"%PDF-1.7 fixture", b"BM" + b"\x00" * 60,
                     b"RIFF\x10\x00\x00\x00WAVEfmt "):
            self.rejected(data, "unsupported_type")

    def test_polyglots_and_appended_payloads_are_rejected(self):
        self.rejected(fx.jpeg_structure(metadata=False, trailing=fx.ZIP_TAIL), "trailing_data")
        self.rejected(fx.png(trailing=fx.ZIP_TAIL), "trailing_data")
        self.rejected(fx.webp_lossless(trailing=fx.ZIP_TAIL), "trailing_data")
        self.rejected(fx.png(trailing=fx.SVG_WITH_SCRIPT), "trailing_data")
        # A PNG body behind a JPEG signature (the benchmark's polyglot case).
        self.rejected(b"\xff\xd8\xff" + fx.png()[3:], "malformed")
        # A second image hidden after the first image's end marker.
        self.rejected(fx.jpeg_structure(metadata=False) + fx.jpeg_structure(metadata=False), "trailing_data")

    def test_active_content_hidden_in_metadata_is_refused_by_the_structural_scanner(self):
        for marker in (b"<script>x</script>", b"<?php echo 1; ?>", b"<svg onload=x>", b"%PDF-1.4"):
            self.rejected(fx.png(extra=[(b"tEXt", b"Comment\x00" + marker)]), "scanner_rejected")
        with self.assertRaises(Rejected) as caught:
            image_inspection.scan(fx.png(), ("antivirus_v9",))
        self.assertEqual(caught.exception.reason, "scanner_unavailable")

    def test_truncated_corrupt_and_unknown_structures_are_malformed(self):
        jpeg, png = fx.jpeg_structure(), fx.png()
        for data in (jpeg[:-2], jpeg[:len(jpeg) // 2], png[:-12], png[:40], fx.webp_lossless()[:-3]):
            self.rejected(data, "malformed")
        corrupt = bytearray(png)
        corrupt[20] ^= 0xFF  # inside IHDR: the CRC no longer matches
        self.rejected(bytes(corrupt), "malformed")
        self.rejected(fx.png(extra=[(b"zzZZ", b"unknown")]), "malformed")
        self.rejected(fx.png(header=(0, 10)), "malformed")
        self.rejected(fx.jpeg_structure(sof=0xC3), "unsupported_type")  # lossless coding
        self.rejected(fx.jpeg_structure(components=4), "unsupported_type")  # CMYK

    def test_png_rejects_invalid_header_palette_data_order_and_end_chunk(self):
        compressed = zlib.compress(b"\x00\x00\x00\x00")

        def image(depth, colour, chunks):
            header = struct.pack(">IIBBBBB", 1, 1, depth, colour, 0, 0, 0)
            return image_inspection.PNG_SIGNATURE + fx._chunk(b"IHDR", header) + b"".join(
                fx._chunk(kind, body) for kind, body in chunks)

        idat, end = (b"IDAT", compressed), (b"IEND", b"")
        cases = [
            image(1, 2, [idat, end]),
            image(8, 3, [idat, end]),
            image(8, 2, [idat, (b"PLTE", b"\x00\x00\x00"), end]),
            image(8, 2, [idat, (b"tEXt", b"key\x00value"), idat, end]),
            image(8, 2, [idat, (b"IEND", b"x")]),
            image(8, 0, [(b"PLTE", b"\x00\x00\x00"), idat, end]),
            image(1, 3, [(b"PLTE", b"\x00" * 9), idat, end]),
            image(8, 3, [(b"PLTE", b"\x00"), idat, end]),
            image(8, 3, [(b"PLTE", b"\x00" * 3), (b"PLTE", b"\x00" * 3), idat, end]),
            image(8, 2, [idat, (b"tRNS", b"\x00" * 6), end]),
            image(8, 2, [(b"tRNS", b"\x00"), idat, end]),
            image(8, 0, [(b"tRNS", b"\x00"), idat, end]),
            image(8, 6, [(b"tRNS", b"\x00" * 6), idat, end]),
            image(8, 3, [(b"tRNS", b"\x00"), (b"PLTE", b"\x00" * 3), idat, end]),
            image(8, 3, [(b"PLTE", b"\x00" * 3), (b"tRNS", b"\x00" * 2), idat, end]),
            image(8, 2, [(b"tRNS", b"\x00" * 6), (b"PLTE", b"\x00" * 3), idat, end]),
            image(8, 2, [(b"tRNS", b"\x00" * 6), (b"tRNS", b"\x00" * 6), idat, end]),
            image(4, 0, [(b"tRNS", b"\x00\x10"), idat, end]),
            image(8, 2, [(b"tRNS", b"\x01\x00\x00\x00\x00\x00"), idat, end]),
        ]
        for data in cases:
            with self.subTest(data=data):
                self.rejected(data, "malformed")

        indexed = zlib.compress(b"\x00\x00")
        valid = image(1, 3, [(b"PLTE", b"\x00" * 6), (b"tRNS", b"\xff\x00"), (b"IDAT", indexed[:2]),
                              (b"IDAT", indexed[2:]), end])
        self.assertEqual(image_inspection.inspect(valid).kind, "PNG")
        self.assertEqual(image_inspection.inspect(image(
            8, 2, [(b"tRNS", b"\x00\xff\x00\x00\x00\x00"), idat, end])).kind, "PNG")

    def test_decompression_and_dimension_bombs_are_rejected_from_the_header_before_any_decode(self):
        bomb = fx.png(header=(65535, 65535))
        self.assertLess(len(bomb), 2048)
        self.rejected(bomb, "dimension_limit")
        self.rejected(fx.png(header=(641, 10)), "dimension_limit")
        self.rejected(fx.png(header=(10, 481)), "dimension_limit")
        self.rejected(fx.png(header=(640, 313)), "pixel_limit")  # 200,320 pixels against a 200,000 fixture
        self.rejected(fx.jpeg_structure(641, 2), "dimension_limit")
        self.rejected(fx.webp_lossless(16000, 16000), "dimension_limit")

    def test_animation_and_second_frames_are_rejected(self):
        self.rejected(fx.png(extra=[(b"acTL", b"\x00\x00\x00\x02\x00\x00\x00\x00")]), "frame_limit")
        self.rejected(fx.png(extra=[(b"acTL", b"\x00\x00\x00\x01\x00\x00\x00\x00")]), "frame_limit")
        self.rejected(fx.webp_extended(animated=True), "frame_limit")
        self.rejected(fx.jpeg_structure(frames=2), "frame_limit")

    def test_metadata_stripping_removes_exif_gps_xmp_icc_and_comments(self):
        source = fx.jpeg_structure(24, 16)
        self.assertEqual(image_inspection.metadata_markers(source), [0xE1, 0xE1, 0xE2, 0xFE])
        clean, info = image_inspection.strip_jpeg_metadata(source)
        self.assertEqual(image_inspection.metadata_markers(clean), [])
        for needle in (b"Exif", b"GPS", b"xmpmeta", b"ICC_PROFILE", b"fixture comment"):
            self.assertNotIn(needle, clean)
        self.assertIn(b"JFIF\x00", clean)
        self.assertEqual((info.kind, info.width, info.height), ("JPEG", 24, 16))
        with self.assertRaises(Rejected) as caught:
            image_inspection.strip_jpeg_metadata(fx.png())
        self.assertEqual(caught.exception.reason, "output_invalid")


class EncodingTests(SimpleTestCase):
    def setUp(self):
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy()):
            self.policy = image_policy.load()
        self.variant = self.policy.derivative_variants[0]

    def test_render_forces_the_demuxer_and_applies_every_policy_limit(self):
        with TemporaryDirectory() as directory:
            source, output = Path(directory) / "source", Path(directory) / "out.jpg"

            def run(args, **kwargs):
                output.write_bytes(fx.jpeg_structure(metadata=False))
                return Mock(returncode=0)
            with patch("service.image_encoding.subprocess.run", side_effect=run) as call:
                image_encoding.render(source, "PNG", self.variant, output, self.policy, output_limit=1200)
        args, kwargs = call.call_args.args[0], call.call_args.kwargs
        self.assertEqual(args[args.index("-f") + 1], "png_pipe")
        self.assertEqual(args[args.index("-protocol_whitelist") + 1], "file,pipe")
        self.assertEqual(args[args.index("-max_pixels") + 1], str(self.policy.max_decoded_pixels))
        self.assertEqual(args[args.index("-max_alloc") + 1], str(self.policy.memory_limit_bytes))
        self.assertEqual(args[args.index("-map_metadata") + 1], "-1")
        self.assertEqual(args[args.index("-frames:v") + 1], "1")
        self.assertEqual(args[args.index("-fs") + 1], "1200")
        self.assertEqual(args[args.index("-c:v") + 1], "mjpeg")
        self.assertIn("min(32\\,iw)", args[args.index("-vf") + 1])
        self.assertEqual(kwargs["timeout"], self.policy.wall_timeout_seconds)
        self.assertEqual(kwargs["env"], {"PATH": __import__("os").defpath, "LANG": "C"})
        self.assertNotIn("shell", kwargs)
        with patch("service.image_encoding.resource.setrlimit") as setrlimit:
            kwargs["preexec_fn"]()
        limits = {call.args[0]: call.args[1] for call in setrlimit.call_args_list}
        resource = image_encoding.resource
        self.assertEqual(limits[resource.RLIMIT_CPU], (10, 10))
        self.assertEqual(limits[resource.RLIMIT_AS], (1073741824, 1073741824))
        self.assertEqual(limits[resource.RLIMIT_FSIZE], (1200, 1200))
        self.assertEqual(limits[resource.RLIMIT_CORE], (0, 0))

    def test_timeouts_failures_and_unappliable_limits_are_distinguished(self):
        with TemporaryDirectory() as directory:
            source, output = Path(directory) / "source", Path(directory) / "out.jpg"
            for error, expected in ((subprocess.TimeoutExpired("ffmpeg", 1), image_encoding.RenderTimeout),
                                    (subprocess.CalledProcessError(1, "ffmpeg"), InvalidMedia),
                                    (subprocess.SubprocessError("preexec"), EncoderUnavailable),
                                    (FileNotFoundError(), EncoderUnavailable)):
                with patch("service.image_encoding.subprocess.run", side_effect=error), self.assertRaises(expected):
                    image_encoding.render(source, "JPEG", self.variant, output, self.policy, output_limit=1200)
            with patch("service.image_encoding.subprocess.run"), self.assertRaises(InvalidMedia):
                image_encoding.render(source, "JPEG", self.variant, output, self.policy, output_limit=1200)
            with self.assertRaises(InvalidMedia):
                image_encoding.render(source, "GIF", self.variant, output, self.policy, output_limit=1200)


class StorageTests(SimpleTestCase):
    def credentials(self, directory):
        paths = {}
        for name in ("KOLOVIBE_R2_ACCESS_KEY_FILE", "KOLOVIBE_R2_SECRET_KEY_FILE"):
            path = Path(directory) / name
            path.touch(mode=0o600)
            path.write_text(secrets.token_hex(32))
            paths[name] = str(path)
        return paths | {"KOLOVIBE_R2_ACCOUNT_ID": "a" * 32, "KOLOVIBE_R2_MEDIA_BUCKET": "local-fixture"}

    def test_image_upload_is_create_only_and_bound_to_type_and_length(self):
        key = f"images/quarantine/{uuid4()}"
        with TemporaryDirectory() as directory, patch.dict("os.environ", self.credentials(directory)):
            url = media_storage.sign_image_upload(key, "image/png", 1234, 300)
            query = parse_qs(urlsplit(url).query)
            self.assertEqual(query["X-Amz-SignedHeaders"], ["content-length;content-type;host;if-none-match"])
            self.assertEqual(query["X-Amz-Expires"], ["300"])
            self.assertTrue(urlsplit(url).path.endswith("/" + key))
            for bad in (f"images/derivatives/{uuid4()}/{uuid4()}/thumb.jpg", f"originals/{uuid4()}.mp4",
                        "images/quarantine/../originals/x", f"images/quarantine/{uuid4()}.svg"):
                with self.assertRaises(media_storage.StorageUnavailable):
                    media_storage.sign_image_upload(bad, "image/png", 1234, 300)
            for content_type, size in (("image/svg+xml", 10), ("image/gif", 10), ("image/png", 0)):
                with self.assertRaises(media_storage.StorageUnavailable):
                    media_storage.sign_image_upload(key, content_type, size, 300)

    def test_no_image_object_can_leave_through_the_playback_signer(self):
        with TemporaryDirectory() as directory, patch.dict("os.environ", self.credentials(directory)):
            for key in (f"images/quarantine/{uuid4()}", f"images/derivatives/{uuid4()}/{uuid4()}/thumb.jpg"):
                with self.assertRaises(media_storage.StorageUnavailable):
                    media_storage.sign_playback(key, 60)
            media_storage.sign_playback(f"playback/{uuid4()}/{uuid4()}.mp4", 60)

    def test_derivatives_are_private_create_only_and_size_bounded(self):
        key = f"images/derivatives/{uuid4()}/{uuid4()}/thumb.jpg"
        with TemporaryDirectory() as directory:
            path = Path(directory) / "thumb.jpg"
            path.write_bytes(b"\xff\xd8" + b"\x00" * 100)
            with patch("service.media_storage._request") as request:
                media_storage.put_image_derivative(key, path, 1000)
            headers = request.call_args.args[2]
            self.assertEqual(headers["Cache-Control"], "private, no-store")
            self.assertEqual(headers["If-None-Match"], "*")
            for bad_key, limit in ((key, 50), (f"images/quarantine/{uuid4()}", 1000)):
                with self.assertRaises(media_storage.StorageUnavailable):
                    media_storage.put_image_derivative(bad_key, path, limit)


class AuthorityRegistryTests(SimpleTestCase):
    def test_only_identity_is_registered_so_every_other_purpose_fails_closed(self):
        # Events, Advertising and Business expose no image-authority interface yet; Identity owns avatars (D-10).
        self.assertEqual(image_authority.AUTHORITIES, {"identity": image_authority.identity_avatar})
        for purpose in fx.PURPOSES:
            if purpose == "avatar_profile":
                continue
            with self.assertRaises(image_authority.AuthorityUnavailable):
                image_authority.authorize(purpose, uuid4(), uuid4())
        with patch.dict(image_authority.AUTHORITIES, {"events": lambda *args: Decision(True, 1)}):
            with self.assertRaises(image_authority.AuthorityUnavailable):
                image_authority.authorize("event_image", str(uuid4()), uuid4())  # identifiers must be UUIDs
            with self.assertRaises(image_authority.AuthorityUnavailable):
                image_authority.authorize("cover_photo", uuid4(), uuid4())


class ImageSessionTests(SimpleTestCase):
    def test_identity_returns_the_only_accepted_actor(self):
        actor = uuid4()
        response = io.BytesIO(json.dumps({"actor_id": str(actor)}).encode())
        response.status = 200
        with patch("service.images.signed_internal_request", return_value=response) as identity:
            self.assertEqual(images._session_actor("test-token"), actor)
        self.assertEqual(identity.call_args.args, ("identity", "/internal/auth/image-session"))
        self.assertEqual(json.loads(identity.call_args.kwargs["payload"]), {"access_token": "test-token"})

    def test_invalid_session_is_unauthorized_and_identity_failures_are_unavailable(self):
        revoked = HTTPError("https://identity.invalid", 401, "unauthorized", {}, None)
        with patch("service.images.signed_internal_request", side_effect=revoked):
            with self.assertRaises(images.ImageError) as error:
                images._session_actor("test-token")
        self.assertEqual((error.exception.status, error.exception.code), (401, "invalid_session"))
        for response in (b"{}", b'{"actor_id":"bad"}', b"x" * 1025):
            peer = io.BytesIO(response)
            peer.status = 200
            with self.subTest(response=response[:20]), \
                    patch("service.images.signed_internal_request", return_value=peer), \
                    self.assertLogs("service.images", level="WARNING"):
                with self.assertRaises(images.ImageError) as error:
                    images._session_actor("test-token")
                self.assertEqual((error.exception.status, error.exception.code), (503, "identity_unavailable"))
        with patch("service.images.signed_internal_request", side_effect=URLError("unavailable")), \
                self.assertLogs("service.images", level="WARNING"):
            with self.assertRaises(images.ImageError) as error:
                images._session_actor("test-token")
        self.assertEqual((error.exception.status, error.exception.code), (503, "identity_unavailable"))


class ImageWriteGateTests(TestCase):
    def test_writes_stay_closed_without_an_approved_idempotency_expiry(self):
        actor, subject = uuid4(), uuid4()
        data = fx.png()
        asset = ImageAsset.objects.create(
            id=uuid4(), author_id=actor, purpose="event_image", subject_id=subject, subject_revision=1,
            content_type="image/png", expected_bytes=len(data), source_sha256=sha(data),
            request_digest="0" * 64, intent_policy_digest="0" * 64,
            expires_at=timezone.now() + timedelta(minutes=5),
        )
        factory = RequestFactory()
        intent = {"access_token": "fixture", "idempotency_key": "fixture-key-0001", "purpose": "event_image",
                  "subject_id": str(subject), "content_type": "image/png", "size_bytes": len(data),
                  "sha256": sha(data)}
        operations = {
            "intent": intent,
            "complete": {"access_token": "fixture", "asset_id": str(asset.id)},
            "delete": {"access_token": "fixture", "asset_id": str(asset.id), "idempotency_key": "fixture-key-0002"},
        }
        without_expiry = fx.policy(additional_fail_closed_settings={"worker_concurrency": 1})
        with override_settings(CONTENT_IMAGE_POLICY=without_expiry), \
                patch("service.images._session_actor", return_value=actor), \
                patch.dict(image_authority.AUTHORITIES, {"events": Mock(return_value=Decision(True, 1))}, clear=True), \
                patch("service.images.storage.sign_image_upload") as signer:
            for operation, payload in operations.items():
                with self.subTest(operation=operation):
                    request = factory.post("/internal/images/" + operation, json.dumps(payload),
                                           content_type="application/json")
                    request.service_caller = "gateway"
                    response = images.image_api(request, operation)
                    self.assertEqual((response.status_code, json.loads(response.content)["code"]),
                                     (503, "policy_unavailable"))
        asset.refresh_from_db()
        self.assertEqual((asset.state, asset.deleted_at), ("quarantined", None))
        self.assertEqual(ImageAsset.objects.count(), 1)
        self.assertFalse(ImageEvidence.objects.exists())
        signer.assert_not_called()


class ImageDeleteConcurrencyTests(SimpleTestCase):
    databases = {"default"}

    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_retries_record_one_effect_and_one_receipt(self):
        actor, subject = uuid4(), uuid4()
        data = fx.png()
        asset = ImageAsset.objects.create(
            id=uuid4(), author_id=actor, purpose="event_image", subject_id=subject, subject_revision=1,
            content_type="image/png", expected_bytes=len(data), source_sha256=sha(data),
            request_digest="0" * 64, intent_policy_digest="0" * 64,
            expires_at=timezone.now() + timedelta(minutes=5),
        )
        self.addCleanup(lambda: ImageAsset.objects.filter(pk=asset.id).delete())
        self.addCleanup(lambda: ImageEvidence.objects.filter(asset_id=asset.id).delete())
        self.addCleanup(lambda: ImageDeleteReceipt.objects.filter(asset_id=asset.id).delete())
        barrier = Barrier(2, timeout=10)

        def authorize(*args, **kwargs):
            barrier.wait()
            return Decision(True, 1)

        def delete():
            try:
                return images.delete(actor, asset.id, "fixture-key-0002").status_code
            finally:
                close_old_connections()

        with patch("service.images._authorize", side_effect=authorize), \
                patch("service.images._policy", return_value=Mock(digest="0" * 64)), \
                ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: delete(), range(2)))
        self.assertEqual(results, [204, 204])
        self.assertEqual(ImageDeleteReceipt.objects.count(), 1)
        self.assertEqual(ImageEvidence.objects.filter(kind="deleted", asset_id=asset.id).count(), 1)
        asset.refresh_from_db()
        self.assertEqual(asset.state, "deleted")


class ImageApiTests(TestCase):
    def setUp(self):
        # Exercise the recovered handlers independently of the closed write-readiness gate.
        self.factory = RequestFactory()
        self.actor, self.subject = uuid4(), uuid4()
        self.revision = 7
        self.decisions = {}
        self.authority = Mock(side_effect=lambda purpose, actor, subject: self.decisions.get(
            (actor, subject), Decision(False)))
        self.decisions[(self.actor, self.subject)] = Decision(True, self.revision)
        settings = override_settings(CONTENT_IMAGE_POLICY=fx.policy())
        settings.enable()
        self.addCleanup(settings.disable)
        registry = patch.dict(image_authority.AUTHORITIES, {"events": self.authority, "advertising": self.authority,
                                                            "business": self.authority}, clear=True)
        registry.start()
        self.addCleanup(registry.stop)
        signer = patch("service.images.storage.sign_image_upload", return_value="https://r2.invalid/upload")
        self.sign = signer.start()
        self.addCleanup(signer.stop)
        session = patch("service.images._session_actor", side_effect=lambda token: UUID(token))
        session.start()
        self.addCleanup(session.stop)
        self.data = fx.png()

    def call(self, operation, payload, caller="gateway"):
        payload = dict(payload)
        if "actor_id" in payload:
            payload["access_token"] = payload.pop("actor_id")
        request = self.factory.post("/internal/images/" + operation, json.dumps(payload), content_type="application/json")
        if caller is not None:
            request.service_caller = caller
        return images.image_api(request, operation)

    def intent(self, **changes):
        body = {"actor_id": str(self.actor), "idempotency_key": "fixture-key-0001", "purpose": "event_image",
                "subject_id": str(self.subject), "content_type": "image/png", "size_bytes": len(self.data),
                "sha256": sha(self.data)}
        body.update(changes)
        return body

    def owned(self, operation, asset_id, actor=None, **extra):
        return self.call(operation, {"actor_id": str(actor or self.actor), "asset_id": str(asset_id), **extra})

    def created(self):
        response = self.call("intent", self.intent())
        self.assertEqual(response.status_code, 202, response.content)
        return ImageAsset.objects.get(pk=json.loads(response.content)["asset_id"])

    # DEC-P2-27 O7: a key replays its first answer for 24 hours, then is refused rather than reused.
    def test_an_intent_key_expires_after_the_approved_window(self):
        first = self.created()
        ImageAsset.objects.filter(pk=first.pk).update(created_at=timezone.now() - timedelta(hours=23, minutes=59))
        self.assertEqual(self.call("intent", self.intent()).status_code, 202)
        ImageAsset.objects.filter(pk=first.pk).update(created_at=timezone.now() - timedelta(hours=24))
        response = self.call("intent", self.intent())
        self.assertEqual((response.status_code, json.loads(response.content)["code"]), (409, "idempotency_expired"))
        self.assertEqual(ImageAsset.objects.count(), 1)

    def test_a_delete_receipt_expires_after_the_approved_window(self):
        asset = self.created()
        self.assertEqual(self.owned("delete", asset.id, idempotency_key="fixture-key-0002").status_code, 204)
        ImageDeleteReceipt.objects.update(created_at=timezone.now() - timedelta(hours=25))
        response = self.owned("delete", asset.id, idempotency_key="fixture-key-0002")
        self.assertEqual((response.status_code, json.loads(response.content)["code"]), (409, "idempotency_expired"))

    def test_only_the_gateway_may_call(self):
        for caller in (None, "moderation", "events"):
            response = self.call("intent", self.intent(), caller=caller)
            self.assertEqual(response.status_code, 403)
        self.assertFalse(ImageAsset.objects.exists())

    def test_gateway_cannot_supply_an_actor_as_authority(self):
        body = self.intent()
        body["access_token"] = str(self.actor)
        request = self.factory.post("/internal/images/intent", json.dumps(body), content_type="application/json")
        request.service_caller = "gateway"
        self.assertEqual(images.image_api(request, "intent").status_code, 400)
        self.assertFalse(ImageAsset.objects.exists())

    def test_invalid_or_unavailable_session_never_reaches_owner_or_storage(self):
        for status, code in ((401, "invalid_session"), (503, "identity_unavailable")):
            with self.subTest(status=status), patch("service.images._session_actor",
                                                    side_effect=images.ImageError(status, code)):
                response = self.call("intent", self.intent())
                self.assertEqual((response.status_code, json.loads(response.content)["code"]), (status, code))
        self.authority.assert_not_called()
        self.sign.assert_not_called()
        self.assertFalse(ImageAsset.objects.exists())

    def test_closed_flags_missing_policy_and_unassigned_owners_fail_closed(self):
        with override_settings(CONTENT_IMAGE_POLICY=None):
            for purpose in fx.PURPOSES:
                response = self.call("intent", self.intent(purpose=purpose))
                self.assertEqual((response.status_code, json.loads(response.content)["code"]),
                                 (503, "policy_unavailable"))
        closed = fx.policy(purposes={p: {"capability_enabled": False} for p in fx.PURPOSES})
        with override_settings(CONTENT_IMAGE_POLICY=closed):
            self.assertEqual(self.call("intent", self.intent()).status_code, 503)
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(upload_expiry_seconds=None)):
            self.assertEqual(json.loads(self.call("intent", self.intent()).content)["code"], "policy_unavailable")
        # Avatar authorization has no assigned owner (DEC-P2-26, D-3): closed even with every authority registered.
        response = self.call("intent", self.intent(purpose="avatar_profile"))
        self.assertEqual((response.status_code, json.loads(response.content)["code"]),
                         (503, "owner_authorization_unavailable"))
        with patch.dict(image_authority.AUTHORITIES, {}, clear=True):
            for purpose in ("event_image", "ad_creative", "business_image"):
                response = self.call("intent", self.intent(purpose=purpose))
                self.assertEqual(json.loads(response.content)["code"], "owner_authorization_unavailable")
        self.assertFalse(ImageAsset.objects.exists())
        self.sign.assert_not_called()

    def test_an_owner_outage_or_malformed_answer_is_never_permission(self):
        for answer in (RuntimeError("outage"), TimeoutError(), True, {"allowed": True}, Decision(True, None),
                       Decision(True, -1), Decision("yes", 1)):
            self.authority.side_effect = answer if isinstance(answer, BaseException) else (lambda *a, answer=answer: answer)
            response = self.call("intent", self.intent())
            self.assertEqual((response.status_code, json.loads(response.content)["code"]),
                             (503, "owner_authorization_unavailable"), answer)
        self.assertFalse(ImageAsset.objects.exists())

    def test_a_denied_actor_gets_404_and_the_denial_is_recorded_without_an_asset(self):
        stranger = uuid4()
        response = self.call("intent", self.intent(actor_id=str(stranger)))
        self.assertEqual(response.status_code, 404)
        self.assertFalse(ImageAsset.objects.exists())
        denial = ImageEvidence.objects.get()
        self.assertEqual((denial.kind, denial.actor_id, denial.reason_code), ("intent_denied", stranger,
                                                                               "not_authorized"))
        self.authority.assert_called_with("event_image", stranger, self.subject)

    def test_requests_cannot_assert_authority_or_carry_unknown_fields(self):
        for extra in ({"author_id": str(self.actor)}, {"subject_revision": 7}, {"state": "ready"},
                      {"owner_id": str(self.actor)}, {"approved": True}):
            self.assertEqual(self.call("intent", self.intent(**extra)).status_code, 400)
        for change in ({"purpose": "cover_photo"}, {"content_type": "image/svg+xml"}, {"content_type": "image/gif"},
                       {"size_bytes": 0}, {"size_bytes": "12"}, {"size_bytes": True}, {"sha256": "A" * 64},
                       {"sha256": "0" * 63}, {"idempotency_key": ""}, {"idempotency_key": "k" * 201},
                       {"subject_id": "not-a-uuid"},
                       {"actor_id": "not-a-uuid"}):
            self.assertEqual(self.call("intent", self.intent(**change)).status_code, 400, change)
        self.assertEqual(self.call("intent", self.intent(size_bytes=262145)).status_code, 400)
        narrowed = fx.policy(decoder_allowlist=["JPEG"])
        with override_settings(CONTENT_IMAGE_POLICY=narrowed):
            response = self.call("intent", self.intent())
            self.assertEqual(json.loads(response.content)["code"], "decoder_not_allowed")
        self.assertFalse(ImageAsset.objects.exists())

    def test_an_intent_binds_purpose_subject_author_revision_type_size_and_digest(self):
        response = self.call("intent", self.intent())
        body = json.loads(response.content)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(set(body), {"asset_id", "upload_url", "expires_at", "upload_headers"})
        asset = ImageAsset.objects.get(pk=body["asset_id"])
        self.assertEqual(asset.id, uuid5(self.actor, "fixture-key-0001"))
        self.assertEqual((asset.author_id, asset.purpose, asset.subject_id, asset.subject_revision, asset.state),
                         (self.actor, "event_image", self.subject, 7, "quarantined"))
        self.assertEqual((asset.content_type, asset.expected_bytes, asset.source_sha256),
                         ("image/png", len(self.data), sha(self.data)))
        self.assertAlmostEqual((asset.expires_at - timezone.now()).total_seconds(), 300, delta=5)
        self.sign.assert_called_once()
        key, content_type, size, seconds = self.sign.call_args.args
        self.assertEqual((key, content_type, size), (f"images/quarantine/{asset.id}", "image/png", len(self.data)))
        self.assertTrue(0 < seconds <= 300)
        self.assertEqual(body["upload_headers"], {"Content-Type": "image/png", "Content-Length": str(len(self.data)),
                                                  "If-None-Match": "*"})
        recorded = json.dumps(list(ImageEvidence.objects.values()), default=str)
        for leaked in ("https://", "images/quarantine", sha(self.data)):
            self.assertNotIn(leaked, recorded)
        self.assertEqual(ImageEvidence.objects.get().kind, "intent_created")

    def test_idempotent_replay_returns_the_same_asset_and_a_changed_body_conflicts(self):
        first = self.created()
        again = self.call("intent", self.intent())
        self.assertEqual((again.status_code, json.loads(again.content)["asset_id"]), (202, str(first.id)))
        for change in ({"size_bytes": len(self.data) + 1}, {"sha256": "0" * 64}, {"purpose": "ad_creative"},
                       {"content_type": "image/jpeg"}):
            response = self.call("intent", self.intent(**change))
            self.assertEqual((response.status_code, json.loads(response.content)["code"]),
                             (409, "idempotency_conflict"))
        ImageAsset.objects.filter(pk=first.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(json.loads(self.call("intent", self.intent()).content)["code"], "intent_closed")
        self.assertEqual(ImageAsset.objects.count(), 1)

    def test_another_account_cannot_read_complete_or_delete_an_asset(self):
        asset = self.created()
        other = uuid4()
        self.decisions[(other, self.subject)] = Decision(True, self.revision)  # even a co-editor of the subject
        for operation, extra in (("detail", {}), ("complete", {}), ("delete", {"idempotency_key": "fixture-key-0002"})):
            response = self.owned(operation, asset.id, actor=other, **extra)
            self.assertEqual(response.status_code, 404, operation)
            self.assertEqual(self.owned(operation, uuid4(), **extra).status_code, 404)
        asset.refresh_from_db()
        self.assertEqual(asset.state, "quarantined")

    def test_authority_is_rechecked_on_every_operation_and_revocation_closes_access(self):
        asset = self.created()
        self.decisions[(self.actor, self.subject)] = Decision(False)
        with patch("service.images.storage.inspect_upload") as inspect:
            for operation, extra in (("detail", {}), ("complete", {}),
                                     ("delete", {"idempotency_key": "fixture-key-0002"})):
                self.assertEqual(self.owned(operation, asset.id, **extra).status_code, 404, operation)
        inspect.assert_not_called()
        asset.refresh_from_db()
        self.assertEqual(asset.state, "quarantined")
        self.assertEqual(ImageEvidence.objects.filter(kind="access_denied", asset_id=asset.id).count(), 3)
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(purposes={p: {"capability_enabled": False}
                                                                        for p in fx.PURPOSES})):
            self.assertEqual(self.owned("detail", asset.id).status_code, 503)

    def test_a_changed_subject_revision_is_stale_at_completion(self):
        asset = self.created()
        self.decisions[(self.actor, self.subject)] = Decision(True, self.revision + 1)
        with patch("service.images.storage.inspect_upload") as inspect:
            response = self.owned("complete", asset.id)
        self.assertEqual((response.status_code, json.loads(response.content)["code"]), (409, "stale_subject"))
        inspect.assert_not_called()

    def test_completion_checks_the_stored_object_itself(self):
        asset = self.created()
        with patch("service.images.storage.inspect_upload", side_effect=media_storage.ObjectMissing):
            self.assertEqual(json.loads(self.owned("complete", asset.id).content)["code"], "upload_missing")
        asset.refresh_from_db()
        self.assertEqual(asset.state, "quarantined")
        with patch("service.images._enqueue") as enqueue, \
                patch("service.images.storage.inspect_upload", return_value=(len(self.data), "image/png", '"abc123"')):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.owned("complete", asset.id)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(json.loads(response.content), {"id": str(asset.id), "state": "processing",
                                                        "purpose": "event_image", "subject_id": str(self.subject)})
        enqueue.assert_called_once_with(asset.id)
        asset.refresh_from_db()
        self.assertEqual((asset.state, asset.source_etag), ("processing", '"abc123"'))

    def test_a_stored_object_that_differs_from_the_intent_is_rejected(self):
        for stored in ((len(self.data) + 1, "image/png", '"abc"'), (len(self.data), "image/svg+xml", '"abc"'),
                       (len(self.data), "image/png", "unquoted"), (len(self.data), "image/png", None)):
            ImageAsset.objects.all().delete()
            ImageEvidence.objects.all().delete()
            asset = self.created()
            with patch("service.images._enqueue") as enqueue, \
                    patch("service.images.storage.inspect_upload", return_value=stored):
                response = self.owned("complete", asset.id)
            self.assertEqual(json.loads(response.content)["reason_code"], "storage_mismatch", stored)
            enqueue.assert_not_called()
            self.assertTrue(ImageEvidence.objects.filter(kind="upload_rejected").exists())

    def test_a_broker_outage_leaves_processing_and_completion_requeues(self):
        asset = self.created()
        with patch("service.images._enqueue", side_effect=OSError) as enqueue, \
                patch("service.images.storage.inspect_upload", return_value=(len(self.data), "image/png", '"a1"')):
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.owned("complete", asset.id).status_code, 202)
            self.assertEqual(self.owned("complete", asset.id).status_code, 202)
        self.assertEqual(enqueue.call_count, 2)

    def test_the_dispatch_uses_the_scoped_media_exchange(self):
        task = Mock()
        module = ModuleType("service.media_tasks")
        module.process_image = task
        with patch.dict(sys.modules, {"service.media_tasks": module}):
            images._enqueue(uuid4())
        self.assertEqual(task.apply_async.call_args.kwargs | {"args": None},
                         {"args": None, "queue": "kolovibe.content.media", "exchange": "kolovibe.content.media",
                          "routing_key": "kolovibe.content.media", "retry": False})

    def test_deletion_hides_the_asset_at_once_and_is_idempotent(self):
        asset = self.created()
        ImageAsset.objects.filter(pk=asset.pk).update(state="ready", derivative_id=uuid4(), source_etag='"a"')
        self.assertIsNotNone(images.attachable(asset.id, "event_image", self.subject, self.revision))
        with patch("service.media_storage.delete_object") as purge:
            response = self.owned("delete", asset.id, idempotency_key="fixture-key-0002")
            again = self.owned("delete", asset.id, idempotency_key="fixture-key-0002")
        self.assertEqual((response.status_code, again.status_code, response.content), (204, 204, b""))
        purge.assert_not_called()  # no destructive storage operation (DEC-P2-04 retention decides)
        asset.refresh_from_db()
        self.assertEqual((asset.state, asset.derivative_id), ("deleted", None))
        self.assertIsNotNone(asset.deleted_at)
        self.assertEqual(self.owned("detail", asset.id).status_code, 404)
        self.assertIsNone(images.attachable(asset.id, "event_image", self.subject, self.revision))
        self.assertEqual(ImageEvidence.objects.filter(kind="deleted").count(), 1)
        receipt = ImageDeleteReceipt.objects.get()
        self.assertEqual((receipt.actor_id, receipt.asset_id, receipt.status, receipt.body),
                         (self.actor, asset.id, 204, None))
        self.assertNotEqual(receipt.key_digest, "fixture-key-0002")

    def test_delete_keys_are_scoped_to_the_resource(self):
        first = self.created()
        second_response = self.call("intent", self.intent(idempotency_key="fixture-key-0003"))
        second = ImageAsset.objects.get(pk=json.loads(second_response.content)["asset_id"])
        key = "fixture-key-0002"
        self.assertEqual(self.owned("delete", first.id, idempotency_key=key).status_code, 204)
        self.assertEqual(self.owned("delete", second.id, idempotency_key=key).status_code, 204)
        self.assertEqual(self.owned("delete", first.id, idempotency_key="fixture-key-0004").status_code, 204)
        self.assertEqual(ImageDeleteReceipt.objects.count(), 3)
        self.assertEqual(ImageEvidence.objects.filter(kind="deleted").count(), 2)

    def test_intent_and_delete_accept_contract_key_bounds_and_punctuation(self):
        response = self.call("intent", self.intent(idempotency_key="x"))
        self.assertEqual(response.status_code, 202)
        asset_id = json.loads(response.content)["asset_id"]
        response = self.owned("delete", asset_id, idempotency_key="a" * 199 + ".")
        self.assertEqual(response.status_code, 204)

    def test_delete_rolls_back_if_its_receipt_cannot_be_recorded(self):
        asset = self.created()
        with patch("service.images.ImageDeleteReceipt.objects.create", side_effect=DatabaseError):
            response = self.owned("delete", asset.id, idempotency_key="fixture-key-0002")
        self.assertEqual(response.status_code, 503)
        asset.refresh_from_db()
        self.assertEqual((asset.state, asset.deleted_at), ("quarantined", None))
        self.assertFalse(ImageDeleteReceipt.objects.exists())
        self.assertFalse(ImageEvidence.objects.filter(kind="deleted").exists())

    def test_repeated_delete_rechecks_current_owner_authorization(self):
        asset = self.created()
        self.assertEqual(self.owned("delete", asset.id, idempotency_key="fixture-key-0002").status_code, 204)

        self.decisions[(self.actor, self.subject)] = Decision(False)
        denied = self.owned("delete", asset.id, idempotency_key="fixture-key-0002")
        self.assertEqual((denied.status_code, json.loads(denied.content)["code"]), (404, "not_found"))
        self.assertEqual(ImageEvidence.objects.filter(kind="access_denied", asset_id=asset.id).count(), 1)
        self.assertEqual(ImageEvidence.objects.filter(kind="deleted", asset_id=asset.id).count(), 1)

        self.decisions[(self.actor, self.subject)] = Decision(True, self.revision)
        replay = self.owned("delete", asset.id, idempotency_key="fixture-key-0002")
        self.assertEqual((replay.status_code, replay.content), (204, b""))
        self.assertEqual(ImageEvidence.objects.filter(kind="deleted", asset_id=asset.id).count(), 1)

    def test_attachment_needs_a_ready_asset_of_the_exact_purpose_subject_and_revision(self):
        asset = self.created()
        self.assertIsNone(images.attachable(asset.id, "event_image", self.subject, self.revision))  # not ready
        derivative = uuid4()
        ImageAsset.objects.filter(pk=asset.pk).update(state="ready", derivative_id=derivative)
        self.assertEqual(images.attachable(asset.id, "event_image", self.subject, self.revision),
                         {"asset_id": str(asset.id), "derivative_id": str(derivative), "author_id": str(self.actor),
                          "subject_revision": self.revision})
        for purpose, subject, revision in (("ad_creative", self.subject, self.revision),
                                           ("event_image", uuid4(), self.revision),
                                           ("event_image", self.subject, self.revision + 1)):
            self.assertIsNone(images.attachable(asset.id, purpose, subject, revision))

    def test_views_follow_the_p2_image_view_shape(self):
        asset = self.created()
        self.assertEqual(set(json.loads(self.owned("detail", asset.id).content)), {"id", "state", "purpose",
                                                                                    "subject_id"})
        ImageAsset.objects.filter(pk=asset.pk).update(state="rejected", reason_code="pixel_limit")
        self.assertEqual(json.loads(self.owned("detail", asset.id).content)["reason_code"], "pixel_limit")
        ImageAsset.objects.filter(pk=asset.pk).update(state="ready", reason_code=None, derivative_id=uuid4())
        body = json.loads(self.owned("detail", asset.id).content)
        self.assertEqual(set(body), {"id", "state", "purpose", "subject_id", "derivative_id"})
        self.assertNotIn("quarantine", json.dumps(body))


class AttachmentApiTests(TestCase):
    """D-10: the owning domain alone asks whether one ready image may be attached."""

    def setUp(self):
        self.subject, self.derivative = uuid4(), uuid4()
        self.asset = ImageAsset.objects.create(
            id=uuid4(), author_id=self.subject, purpose="avatar_profile", subject_id=self.subject,
            subject_revision=2, content_type="image/png", expected_bytes=10, source_sha256="0" * 64,
            request_digest="0" * 64, intent_policy_digest="0" * 64, state="ready", derivative_id=self.derivative,
            expires_at=timezone.now())

    def ask(self, caller="identity", **changes):
        body = {"purpose": "avatar_profile", "asset_id": str(self.asset.id), "subject_id": str(self.subject),
                "subject_revision": 2, **changes}
        request = RequestFactory().post("/internal/image-attachments", json.dumps(body),
                                        content_type="application/json")
        request.service_caller = caller
        response = images.attachment_api(request)
        return response.status_code, json.loads(response.content)

    def test_identity_gets_the_binding_of_a_ready_avatar(self):
        self.assertEqual(self.ask(), (200, {"asset_id": str(self.asset.id), "derivative_id": str(self.derivative),
                                            "author_id": str(self.subject), "subject_revision": 2}))

    def test_only_the_purposes_owner_may_ask(self):
        for caller in ("gateway", "events", "business", None):
            self.assertEqual(self.ask(caller=caller)[0], 403, caller)
        self.assertEqual(self.ask(caller="identity", purpose="event_image")[0], 403)
        self.assertIn("/internal/image-attachments", CONTENT_CALLER_PATHS["identity"])

    def test_a_wrong_subject_revision_or_unready_asset_is_not_found(self):
        self.assertEqual(self.ask(subject_id=str(uuid4()))[0], 404)
        self.assertEqual(self.ask(subject_revision=3)[0], 404)
        ImageAsset.objects.filter(pk=self.asset.pk).update(state="processing", derivative_id=None)
        self.assertEqual(self.ask()[0], 404)

    def test_malformed_requests_are_refused(self):
        for changes in ({"subject_revision": -1}, {"subject_revision": "2"}, {"subject_revision": True},
                        {"asset_id": "nope"}, {"purpose": "cover"}, {"extra": 1}):
            self.assertEqual(self.ask(**changes)[0], 400, changes)


class ImageReadApiTests(TestCase):
    """D-10: the owning domain alone gets one short signed read of a ready derivative; never the original."""

    def setUp(self):
        self.subject, self.derivative = uuid4(), uuid4()
        self.asset = ImageAsset.objects.create(
            id=uuid4(), author_id=self.subject, purpose="avatar_profile", subject_id=self.subject,
            subject_revision=0, content_type="image/png", expected_bytes=10, source_sha256="0" * 64,
            request_digest="0" * 64, intent_policy_digest="0" * 64, state="ready", derivative_id=self.derivative,
            expires_at=timezone.now())
        self.key = f"images/derivatives/{self.asset.id}/{uuid4()}/medium.jpg"
        ImageDerivative.objects.create(asset=self.asset, variant="medium", storage_key=self.key, sha256="1" * 64,
                                       width=640, height=640, size_bytes=1000)

    def ask(self, caller="identity", **changes):
        body = {"purpose": "avatar_profile", "asset_id": str(self.asset.id), "derivative_id": str(self.derivative),
                "variant": "medium", **changes}
        request = RequestFactory().post("/internal/image-reads", json.dumps(body), content_type="application/json")
        request.service_caller = caller
        signer = patch.object(media_storage, "_signed_url",
                              lambda method, key, seconds, headers: f"{method} {key} {seconds}")
        with signer:
            response = images.read_api(request)
        return response.status_code, json.loads(response.content)

    def test_the_owner_gets_a_short_signed_get_of_the_named_variant(self):
        self.assertEqual(self.ask(), (200, {"url": f"GET {self.key} 120", "expires_in": 120}))

    def test_only_the_owner_and_only_a_ready_current_derivative(self):
        self.assertEqual(self.ask(caller="gateway")[0], 403)
        self.assertEqual(self.ask(purpose="event_image")[0], 403)
        self.assertEqual(self.ask(derivative_id=str(uuid4()))[0], 404)
        self.assertEqual(self.ask(variant="large")[0], 404)
        ImageAsset.objects.filter(pk=self.asset.pk).update(state="deleted", deleted_at=timezone.now(),
                                                           derivative_id=None)
        self.assertEqual(self.ask()[0], 404)
        self.assertIn("/internal/image-reads", CONTENT_CALLER_PATHS["identity"])

    def test_malformed_reads_are_refused(self):
        for changes in ({"variant": "../x"}, {"variant": ""}, {"asset_id": "x"}, {"extra": 1}):
            self.assertEqual(self.ask(**changes)[0], 400, changes)

    def test_the_signer_refuses_anything_but_a_derivative_and_long_lives(self):
        with self.assertRaises(media_storage.StorageUnavailable):
            media_storage.sign_image_read("images/quarantine/" + str(uuid4()), 60)
        for seconds in (0, 301, True, 60.0):
            with self.assertRaises(media_storage.StorageUnavailable):
                media_storage.sign_image_read(self.key, seconds)


class ImageProcessingTests(TestCase):
    """The media worker path. Storage and FFmpeg are replaced; inspection, stripping and state are real."""

    def setUp(self):
        settings = override_settings(CONTENT_IMAGE_POLICY=fx.policy())
        settings.enable()
        self.addCleanup(settings.disable)
        self.stored = {}
        version = patch("service.image_processing.image_encoding.decoder_version", return_value="ffmpeg fixture")
        version.start()
        self.addCleanup(version.stop)
        put = patch("service.image_processing.media_storage.put_image_derivative", side_effect=self.put)
        self.put_mock = put.start()
        self.addCleanup(put.stop)

    def put(self, key, path, max_bytes):
        self.stored[key] = path.read_bytes()

    def asset(self, data, content_type="image/png", **fields):
        values = dict(id=uuid4(), author_id=uuid4(), purpose="event_image", subject_id=uuid4(), subject_revision=1,
                      content_type=content_type, expected_bytes=len(data), source_sha256=sha(data),
                      request_digest="0" * 64, intent_policy_digest="0" * 64, state="processing",
                      expires_at=timezone.now(), source_etag='"e1"')
        values.update(fields)
        return ImageAsset.objects.create(**values)

    def run_worker(self, asset, data, render_output=None):
        def download(key, etag, expected, path):
            self.assertEqual((key, etag), (asset.quarantine_key, asset.source_etag))
            path.write_bytes(data)

        def render(source, kind, variant, destination, policy, *, output_limit):
            output = render_output(variant) if callable(render_output) else render_output
            destination.write_bytes(output if output is not None else fx.jpeg_structure(variant.max_edge,
                                                                                       variant.max_edge // 2))
        with patch("service.image_processing.media_storage.download_image", side_effect=download), \
                patch("service.image_processing.image_encoding.render", side_effect=render) as renderer:
            result = image_processing.process(asset.id)
        asset.refresh_from_db()
        return result, renderer

    def assertRejected(self, data, reason, content_type="image/png", rendered=False, **fields):
        asset = self.asset(data, content_type, **fields)
        result, renderer = self.run_worker(asset, data)
        self.assertEqual((result, asset.state, asset.reason_code), ("rejected", "rejected", reason))
        self.assertIsNone(asset.derivative_id)
        self.assertEqual(renderer.called, rendered, "the decoder must not see a file the header refused")
        self.assertEqual(self.stored, {})
        self.assertIsNone(asset.lease_id)
        evidence = ImageEvidence.objects.get(asset_id=asset.id)
        self.assertEqual((evidence.kind, evidence.reason_code), ("processing_rejected", reason))

    def test_malformed_policy_is_rejected_before_claiming_a_processing_asset(self):
        asset = self.asset(fx.png(90, 70))
        variants = [dict(fx.POLICY["derivative_variants"][0], format=[])]
        malformed = fx.policy(derivative_variants=variants)
        with override_settings(CONTENT_IMAGE_POLICY=malformed), patch("service.image_processing._claim") as claim:
            self.assertIsNone(image_processing.process(asset.id))
        asset.refresh_from_db()
        self.assertEqual(asset.state, "processing")
        self.assertIsNone(asset.lease_id)
        claim.assert_not_called()

    def test_a_valid_upload_becomes_ready_with_sanitized_derivatives_only(self):
        data = fx.png(90, 70)
        asset = self.asset(data)
        result, renderer = self.run_worker(asset, data)
        self.assertEqual((result, asset.state, asset.reason_code), ("ready", "ready", None))
        self.assertIsNotNone(asset.derivative_id)
        self.assertEqual((asset.source_kind, asset.source_width, asset.source_height), ("PNG", 90, 70))
        self.assertEqual(asset.decoder_version, "ffmpeg fixture")
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy()):
            self.assertEqual(asset.processed_policy_digest, image_policy.load().digest)
        self.assertEqual(renderer.call_count, 2)
        derivatives = {d.variant: d for d in ImageDerivative.objects.filter(asset=asset)}
        self.assertEqual(set(derivatives), {"thumb", "display"})
        for name, derivative in derivatives.items():
            stored = self.stored[derivative.storage_key]
            self.assertRegex(derivative.storage_key, rf"^images/derivatives/{asset.id}/[0-9a-f-]{{36}}/{name}\.jpg$")
            self.assertEqual(image_inspection.metadata_markers(stored), [])
            for needle in (b"Exif", b"GPS", b"xmpmeta", b"ICC_PROFILE", b"fixture comment"):
                self.assertNotIn(needle, stored)
            self.assertEqual((derivative.sha256, derivative.size_bytes), (sha(stored), len(stored)))
            self.assertLessEqual(max(derivative.width, derivative.height), {"thumb": 32, "display": 64}[name])
        self.assertEqual(ImageEvidence.objects.get(asset_id=asset.id).kind, "processing_ready")

    def test_the_uploaded_bytes_must_match_the_intent_digest(self):
        data = fx.png()
        self.assertRejected(data, "checksum_mismatch", source_sha256=sha(data + b"x"))

    def test_derivative_output_is_limited_by_remaining_scratch_space(self):
        data = fx.png()
        raw = fx.jpeg_structure(32, 16)
        clean, _ = image_inspection.strip_jpeg_metadata(raw)
        scratch = len(data) + len(raw) * 3
        limits = []
        asset = self.asset(data)

        def render(source, kind, variant, destination, policy, *, output_limit):
            limits.append(output_limit)
            destination.write_bytes(raw)

        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(scratch_limit_bytes=scratch)), \
                patch("service.image_processing.media_storage.download_image",
                      side_effect=lambda key, etag, size, path: path.write_bytes(data)), \
                patch("service.image_processing.image_encoding.render", side_effect=render):
            self.assertEqual(image_processing.process(asset.id), "ready")
        self.assertEqual(limits, [scratch - len(data), scratch - len(data) - len(clean)])

    def test_no_decoder_starts_when_the_source_fills_scratch(self):
        data = fx.png()
        asset = self.asset(data)
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(scratch_limit_bytes=len(data))):
            result, renderer = self.run_worker(asset, data)
        self.assertEqual((result, asset.reason_code), ("rejected", "scratch_limit"))
        renderer.assert_not_called()
        self.assertEqual(self.stored, {})

    def test_wrong_magic_for_the_claimed_type_is_rejected(self):
        self.assertRejected(fx.jpeg_structure(), "type_mismatch", content_type="image/png")
        self.assertRejected(fx.png(), "type_mismatch", content_type="image/webp")
        self.assertRejected(fx.SVG_WITH_SCRIPT, "unsupported_type", content_type="image/png")
        self.assertRejected(fx.ANIMATED_GIF, "unsupported_type", content_type="image/png")

    def test_polyglots_bombs_oversized_and_animated_files_never_reach_the_decoder(self):
        self.assertRejected(fx.png(trailing=fx.ZIP_TAIL), "trailing_data")
        self.assertRejected(b"\xff\xd8\xff" + fx.png()[3:], "malformed", content_type="image/jpeg")
        self.assertRejected(fx.png(header=(65535, 65535)), "dimension_limit")
        self.assertRejected(fx.png(header=(641, 4)), "dimension_limit")
        self.assertRejected(fx.png(header=(640, 313)), "pixel_limit")
        self.assertRejected(fx.png(extra=[(b"acTL", b"\x00\x00\x00\x03\x00\x00\x00\x00")]), "frame_limit")
        self.assertRejected(fx.webp_extended(animated=True), "frame_limit", content_type="image/webp")
        self.assertRejected(fx.png(extra=[(b"tEXt", b"Comment\x00<script>x</script>")]), "scanner_rejected")

    def test_the_current_policy_limits_apply_at_processing_time(self):
        narrowed = fx.policy(max_input_bytes=dict(fx.POLICY["max_input_bytes"], event_image=10),
                             decoder_allowlist=["JPEG"])
        with override_settings(CONTENT_IMAGE_POLICY=narrowed):
            self.assertRejected(fx.png(), "input_too_large")
        ImageEvidence.objects.all().delete()
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(decoder_allowlist=["JPEG"])):
            self.assertRejected(fx.png(), "decoder_not_allowed")

    def test_decoder_failures_timeouts_and_unsafe_output_are_rejected(self):
        for error, reason in ((InvalidMedia, "decode_failed"), (image_encoding.RenderTimeout, "decode_timeout")):
            data = fx.png()
            asset = self.asset(data)
            with patch("service.image_processing.media_storage.download_image",
                       side_effect=lambda k, e, n, p, data=data: p.write_bytes(data)), \
                    patch("service.image_processing.image_encoding.render", side_effect=error):
                self.assertEqual(image_processing.process(asset.id), "rejected")
            asset.refresh_from_db()
            self.assertEqual(asset.reason_code, reason)
        for output, reason in ((fx.png(), "output_invalid"), (fx.jpeg_structure(65, 10), "output_invalid"),
                               (b"\xff\xd8\xff\xd9", "output_invalid")):
            data = fx.png(40, 30)
            asset = self.asset(data)
            self.run_worker(asset, data, render_output=output)
            self.assertEqual((asset.state, asset.reason_code), ("rejected", reason))
        self.assertEqual(self.stored, {})

    def test_a_missing_policy_leaves_the_upload_untouched(self):
        data = fx.png()
        asset = self.asset(data)
        for value in (None, fx.policy(scanner_policy=None), fx.policy(purposes={p: {"capability_enabled": False}
                                                                                for p in fx.PURPOSES})):
            with override_settings(CONTENT_IMAGE_POLICY=value):
                result, renderer = self.run_worker(asset, data)
            self.assertIsNone(result)
            self.assertEqual((asset.state, asset.reason_code, asset.lease_id), ("processing", None, None))
            renderer.assert_not_called()
        self.assertFalse(ImageEvidence.objects.exists())

    def test_duplicate_claims_and_retries_cannot_publish_a_second_result(self):
        data = fx.png()
        asset = self.asset(data, lease_id=uuid4(), lease_until=timezone.now() + timedelta(minutes=5))
        with self.assertRaises(image_processing.LeaseBusy):
            self.run_worker(asset, data)
        ImageAsset.objects.filter(pk=asset.pk).update(lease_id=None, lease_until=None)
        self.assertEqual(self.run_worker(asset, data)[0], "ready")
        first = asset.derivative_id
        self.assertEqual(self.run_worker(asset, data)[0], None)
        asset.refresh_from_db()
        self.assertEqual(asset.derivative_id, first)
        self.assertEqual(ImageDerivative.objects.filter(asset=asset).count(), 2)

    def test_a_lost_lease_or_a_deletion_during_processing_publishes_nothing(self):
        data = fx.png()
        asset = self.asset(data)

        def delete_meanwhile(variant):
            ImageAsset.objects.filter(pk=asset.pk).update(state="deleted", deleted_at=timezone.now(),
                                                          lease_id=None, lease_until=None)
            return fx.jpeg_structure(variant.max_edge, 8)
        result, _ = self.run_worker(asset, data, render_output=delete_meanwhile)
        self.assertIsNone(result)
        self.assertEqual((asset.state, asset.derivative_id), ("deleted", None))
        self.assertFalse(ImageDerivative.objects.filter(asset=asset).exists())

    def test_worker_concurrency_from_the_policy_is_respected(self):
        busy = self.asset(fx.png(), lease_id=uuid4(), lease_until=timezone.now() + timedelta(minutes=5))
        data = fx.png(90, 90)
        waiting = self.asset(data)
        with self.assertRaises(image_processing.LeaseBusy):
            self.run_worker(waiting, data)
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(additional_fail_closed_settings={"worker_concurrency": 2,
                                                                                         "idempotency_expiry_hours": 24})):
            self.assertEqual(self.run_worker(waiting, data)[0], "ready")
        busy.refresh_from_db()
        self.assertEqual(busy.state, "processing")

    def test_storage_and_encoder_outages_release_the_lease_for_retry(self):
        data = fx.png()
        asset = self.asset(data)
        for error in (media_storage.StorageUnavailable, EncoderUnavailable, OSError):
            with patch("service.image_processing.media_storage.download_image", side_effect=error):
                with self.assertRaises(error):
                    image_processing.process(asset.id)
            asset.refresh_from_db()
            self.assertEqual((asset.state, asset.lease_id, asset.reason_code), ("processing", None, None))
        for error, reason in ((media_storage.ObjectMissing, "upload_missing"),
                              (media_storage.ObjectChanged, "upload_changed")):
            other = self.asset(data)
            with patch("service.image_processing.media_storage.download_image", side_effect=error):
                self.assertEqual(image_processing.process(other.id), "rejected")
            other.refresh_from_db()
            self.assertEqual(other.reason_code, reason)

    def test_only_verified_processing_assets_are_worked_on(self):
        data = fx.png()
        for fields in ({"state": "quarantined", "source_etag": ""}, {"source_etag": ""},
                       {"state": "rejected", "reason_code": "malformed"}):
            asset = self.asset(data, **fields)
            result, renderer = self.run_worker(asset, data)
            self.assertIsNone(result)
            renderer.assert_not_called()


def _ffmpeg_can_process_images():
    # The worker runs FFmpeg with a fixed, minimal PATH (media_encoding.SAFE_ENV), as the poster test does.
    if not shutil.which("ffmpeg", path=SAFE_ENV["PATH"]):
        return False
    try:
        listing = subprocess.run(["ffmpeg", "-hide_banner", "-demuxers"], capture_output=True, timeout=15,
                                 env=SAFE_ENV).stdout
        decoders = subprocess.run(["ffmpeg", "-hide_banner", "-decoders"], capture_output=True, timeout=15,
                                  env=SAFE_ENV).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return all(name in listing for name in (b"jpeg_pipe", b"png_pipe")) and b" png " in decoders


@skipUnless(_ffmpeg_can_process_images(), "FFmpeg with the jpeg_pipe/png_pipe demuxers and png decoder is required")
class RealFfmpegImageTests(TestCase):
    """The real decode and re-encode with the media worker's FFmpeg arguments and the policy's limits.

    Where the platform refuses an address-space limit (macOS refuses RLIMIT_AS and RLIMIT_DATA), the test applies
    the CPU, file-size and core limits only and says so; the worker itself would stop with EncoderUnavailable.
    """

    def setUp(self):
        settings = override_settings(CONTENT_IMAGE_POLICY=fx.policy())
        settings.enable()
        self.addCleanup(settings.disable)
        self.policy = image_policy.load()
        if sys.platform == "darwin":
            original = image_encoding._limits

            def without_address_space(policy, output_limit):
                def limited():
                    resource = image_encoding.resource
                    resource.setrlimit(resource.RLIMIT_CPU, (policy.cpu_budget_seconds,) * 2)
                    resource.setrlimit(resource.RLIMIT_FSIZE, (output_limit,) * 2)
                    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
                return limited
            limits = patch("service.image_encoding._limits", side_effect=without_address_space)
            limits.start()
            self.addCleanup(limits.stop)

    def jpeg_with_metadata(self, directory):
        source = Path(directory) / "fixture.png"
        source.write_bytes(fx.png(120, 90))
        output = Path(directory) / "fixture.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "png_pipe", "-i", str(source), "-c:v", "mjpeg",
                        "-q:v", "3", "-f", "image2", str(output)], check=True, timeout=30, env=SAFE_ENV,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return fx.insert_jpeg_metadata(output.read_bytes())

    def test_ffmpeg_cannot_write_past_the_remaining_output_budget(self):
        with TemporaryDirectory() as directory:
            source, output = Path(directory) / "fixture.png", Path(directory) / "out.jpg"
            source.write_bytes(fx.png(120, 90))
            try:
                image_encoding.render(source, "PNG", self.policy.derivative_variants[0], output, self.policy,
                                      output_limit=64)
            except image_encoding.RenderTimeout:
                self.fail("FFmpeg timed out before the output limit could be verified")
            except InvalidMedia:
                pass
            if output.exists():
                self.assertLessEqual(output.stat().st_size, 64)
                with self.assertRaises(Rejected):
                    image_inspection.strip_jpeg_metadata(output.read_bytes())

    def webp(self, directory):
        """A real WebP, when this FFmpeg can encode one (the media image decodes WebP but cannot encode it)."""
        encoders = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, timeout=15,
                                  env=SAFE_ENV).stdout
        if b" libwebp " not in encoders or b" webp " not in subprocess.run(
                ["ffmpeg", "-hide_banner", "-decoders"], capture_output=True, timeout=15, env=SAFE_ENV).stdout:
            return None
        source, output = Path(directory) / "fixture.png", Path(directory) / "fixture.webp"
        source.write_bytes(fx.png(120, 90))
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "png_pipe", "-i", str(source), "-c:v", "libwebp",
                        "-f", "webp", str(output)], check=True, timeout=30, env=SAFE_ENV,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return output.read_bytes()

    def test_real_jpeg_with_exif_and_gps_and_real_png_produce_clean_bounded_derivatives(self):
        stored = {}
        with TemporaryDirectory() as directory:
            jpeg = self.jpeg_with_metadata(directory)
            webp = self.webp(directory)
        self.assertEqual(image_inspection.metadata_markers(jpeg)[:4], [0xE1, 0xE1, 0xE2, 0xFE])
        cases = [(jpeg, "image/jpeg", "JPEG"), (fx.png(120, 90), "image/png", "PNG")]
        if webp is not None:
            cases.append((webp, "image/webp", "WebP"))
        for data, content_type, kind in cases:
            asset = ImageAsset.objects.create(
                id=uuid4(), author_id=uuid4(), purpose="business_image", subject_id=uuid4(), subject_revision=1,
                content_type=content_type, expected_bytes=len(data), source_sha256=sha(data), request_digest="0" * 64,
                intent_policy_digest="0" * 64, state="processing", expires_at=timezone.now(), source_etag='"e1"')
            with patch("service.image_processing.media_storage.download_image",
                       side_effect=lambda k, e, n, p, data=data: p.write_bytes(data)), \
                    patch("service.image_processing.media_storage.put_image_derivative",
                          side_effect=lambda key, path, limit: stored.__setitem__(key, path.read_bytes())):
                self.assertEqual(image_processing.process(asset.id), "ready")
            asset.refresh_from_db()
            self.assertEqual(asset.source_kind, kind)
            self.assertTrue(asset.decoder_version.startswith("ffmpeg "))
            for derivative in ImageDerivative.objects.filter(asset=asset):
                output = stored[derivative.storage_key]
                info = image_inspection.inspect(output)
                self.assertEqual(info.kind, "JPEG")
                self.assertEqual(max(info.width, info.height), {"thumb": 32, "display": 64}[derivative.variant])
                self.assertEqual(image_inspection.metadata_markers(output), [])
                for needle in (b"Exif", b"GPS", b"xmpmeta", b"ICC_PROFILE", b"fixture comment"):
                    self.assertNotIn(needle, output)

    def test_a_header_lying_about_its_size_cannot_reach_the_decoder(self):
        # Header within the limits, body for a different size: FFmpeg must fail, which the worker rejects.
        data = fx.png(header=(200, 200), idat=zlib_rows(4, 4))
        asset = ImageAsset.objects.create(
            id=uuid4(), author_id=uuid4(), purpose="event_image", subject_id=uuid4(), subject_revision=1,
            content_type="image/png", expected_bytes=len(data), source_sha256=sha(data), request_digest="0" * 64,
            intent_policy_digest="0" * 64, state="processing", expires_at=timezone.now(), source_etag='"e1"')
        with patch("service.image_processing.media_storage.download_image",
                   side_effect=lambda k, e, n, p: p.write_bytes(data)), \
                patch("service.image_processing.media_storage.put_image_derivative") as put:
            self.assertEqual(image_processing.process(asset.id), "rejected")
        put.assert_not_called()
        asset.refresh_from_db()
        self.assertIn(asset.reason_code, {"decode_failed", "output_invalid"})


def zlib_rows(width, height):
    import zlib

    return zlib.compress(b"".join(b"\x00" + b"\x10" * (width * 3) for _ in range(height)))


class FakeClamd:
    """A clamd stand-in on a private Unix socket: records the INSTREAM bytes and answers one fixed verdict."""

    def __init__(self, directory, answer):
        import socket
        import threading
        self.path = str(Path(directory) / "clamd.sock")
        self.answer, self.received = answer, b""
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.server.bind(self.path)
        self.server.listen(1)
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        conn, _ = self.server.accept()
        with conn:
            buffer = b""
            while not buffer.endswith(b"\0\0\0\0") or len(buffer) < 14:
                part = conn.recv(65536)
                if not part:
                    break
                buffer += part
            assert buffer.startswith(b"zINSTREAM\0")
            body, rest = b"", buffer[len(b"zINSTREAM\0"):]
            while rest:
                size = struct.unpack(">I", rest[:4])[0]
                if size == 0:
                    break
                body, rest = body + rest[4:4 + size], rest[4 + size:]
            self.received = body
            conn.sendall(self.answer)
        self.server.close()


class ClamavScannerTests(SimpleTestCase):
    """DEC-P2-27 O7: ClamAV in the worker, in addition to the structural screen; anything but clean fails closed."""

    def scan_with(self, answer, data):
        with TemporaryDirectory() as directory:
            clamd = FakeClamd(directory, answer)
            with override_settings(CONTENT_CLAMD_SOCKET=clamd.path, CONTENT_CLAMD_TIMEOUT_SECONDS=5):
                try:
                    image_inspection.scan(data, ("content_structural_v1", "clamav"))
                    outcome = None
                except Rejected as error:
                    outcome = error.reason
            clamd.thread.join(5)
            return outcome, clamd.received

    def test_a_clean_verdict_passes_and_the_exact_bytes_are_streamed(self):
        data = fx.png(200, 150)
        outcome, received = self.scan_with(b"stream: OK\0", data)
        self.assertIsNone(outcome)
        self.assertEqual(received, data)

    def test_a_match_is_rejected_and_errors_are_unavailable(self):
        data = fx.png()
        self.assertEqual(self.scan_with(b"stream: Eicar-Signature FOUND\0", data)[0], "scanner_rejected")
        for answer in (b"INSTREAM size limit exceeded. ERROR\0", b"stream: OK but odd\0", b"\0", b""):
            self.assertEqual(self.scan_with(answer, data)[0], "scanner_unavailable", answer)

    def test_no_socket_or_a_relative_path_is_unavailable_never_clean(self):
        for path in ("", "relative.sock", "/nonexistent/clamd.sock"):
            with override_settings(CONTENT_CLAMD_SOCKET=path), self.assertRaises(Rejected) as caught:
                image_inspection.scan(fx.png(), ("content_structural_v1", "clamav"))
            self.assertEqual(caught.exception.reason, "scanner_unavailable", path)

    def test_the_structural_screen_runs_first_so_clamav_never_sees_active_content(self):
        hostile = fx.png(extra=[(b"tEXt", b"Comment\x00<script>x</script>")])
        with patch("service.clamav.scan_bytes") as clam, self.assertRaises(Rejected) as caught:
            image_inspection.scan(hostile, ("content_structural_v1", "clamav"))
        self.assertEqual(caught.exception.reason, "scanner_rejected")
        clam.assert_not_called()


class O7PolicyTests(SimpleTestCase):
    def test_clamav_is_never_the_only_scanner_and_runs_after_the_structural_screen(self):
        with override_settings(CONTENT_IMAGE_POLICY=fx.policy(scanner_policy={"scanners": ["clamav"]})):
            with self.assertRaises(image_policy.PolicyUnavailable):
                image_policy.load()
        both = fx.policy(scanner_policy={"scanners": ["clamav", "content_structural_v1"]})
        with override_settings(CONTENT_IMAGE_POLICY=both):
            self.assertEqual(image_policy.load().scanners, ("content_structural_v1", "clamav"))

    def test_an_absent_or_invalid_idempotency_expiry_closes_the_pipeline(self):
        for extra in ({"worker_concurrency": 1}, {"worker_concurrency": 1, "idempotency_expiry_hours": 0},
                      {"worker_concurrency": 1, "idempotency_expiry_hours": "24"}):
            with override_settings(CONTENT_IMAGE_POLICY=fx.policy(additional_fail_closed_settings=extra)):
                with self.assertRaises(image_policy.PolicyUnavailable):
                    image_policy.load()

    def test_the_avatar_belongs_to_identity_and_stays_closed_until_it_registers(self):
        self.assertEqual(image_policy.PURPOSE_OWNERS["avatar_profile"], "identity")
        actor, subject = uuid4(), uuid4()
        with patch.dict(image_authority.AUTHORITIES, {}, clear=True):
            with self.assertRaises(image_authority.AuthorityUnavailable):
                image_authority.authorize("avatar_profile", actor, subject)
        with patch.dict(image_authority.AUTHORITIES, {"identity": Mock(return_value=Decision(True, 3))}, clear=True):
            self.assertEqual(image_authority.authorize("avatar_profile", actor, subject), Decision(True, 3))

    def identity_answers(self, status=200, body=b'{"allowed":true,"subject_revision":2}', error=None):
        calls = []

        class Peer:
            def __init__(self):
                self.status = status

            def read(self, limit):
                return body[:limit]

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake(audience, path, *, method="GET", payload=b"", timeout=5):
            calls.append((audience, path, method, json.loads(payload)))
            if error is not None:
                raise error
            return Peer()

        return calls, patch.object(image_authority, "signed_internal_request", fake)

    def test_identity_is_asked_over_the_signed_client_and_its_revision_is_bound(self):
        actor = uuid4()
        calls, client = self.identity_answers()
        with client:
            self.assertEqual(image_authority.authorize("avatar_profile", actor, actor), Decision(True, 2))
        self.assertEqual(calls, [("identity", "/internal/avatar/authority", "POST",
                                  {"purpose": "avatar_profile", "actor_id": str(actor), "subject_id": str(actor)})])
        calls, client = self.identity_answers(body=b'{"allowed":false}')
        with client:
            self.assertEqual(image_authority.authorize("avatar_profile", actor, uuid4()), Decision(False))

    def test_any_identity_failure_or_odd_answer_closes(self):
        actor = uuid4()
        for kwargs in (
                {"error": OSError("down")}, {"status": 500}, {"body": b"not json"}, {"body": b"[]"},
                {"body": b'{"allowed":"yes"}'}, {"body": b'{"allowed":true}'},
                {"body": b'{"allowed":true,"subject_revision":-1}'},
                {"body": b'{"allowed":true,"subject_revision":true}'},
                {"body": b'{"allowed":false,"subject_revision":1}'},
                {"body": b'{"allowed":true,"subject_revision":1,"role":"admin"}'},
                {"body": b'{"allowed":true,"subject_revision":1}' + b" " * 300}):
            calls, client = self.identity_answers(**kwargs)
            with self.subTest(kwargs=kwargs), client, self.assertRaises(image_authority.AuthorityUnavailable):
                image_authority.authorize("avatar_profile", actor, actor)

    def test_the_approved_values_are_the_live_keys(self):
        import yaml
        root = Path(__file__).resolve().parents[3]
        policy = yaml.safe_load((root / "docs/architecture/PHASE-02_Provisional_Policy.yaml").read_text())
        live = {key: value for key, value in policy["shared_images"].items()}
        with override_settings(CONTENT_IMAGE_POLICY=dict(live, purposes={
                p: {"capability_enabled": True} for p in image_policy.PURPOSES})):
            loaded = image_policy.load()
        approved = policy["dec_p2_27"]["shared_images"]
        self.assertEqual((loaded.max_output_bytes, loaded.memory_limit_bytes, loaded.cpu_budget_seconds,
                          loaded.scratch_limit_bytes, loaded.upload_expiry_seconds, loaded.quarantine_retention_hours,
                          loaded.worker_concurrency, loaded.idempotency_expiry_hours),
                         (approved["max_output_bytes"], approved["memory_limit_bytes"], approved["cpu_budget_seconds"],
                          approved["scratch_limit_bytes"], approved["upload_expiry_seconds"],
                          approved["quarantine_retention_hours"], approved["worker_concurrency"],
                          approved["idempotency_expiry_hours"]))
        self.assertEqual([(v.name, v.max_edge, v.format) for v in loaded.derivative_variants],
                         [(v["name"], v["max_edge"], v["format"]) for v in approved["derivative_variants"]])
        self.assertEqual(set(loaded.scanners), set(approved["scanners"]))
        # Every purpose stays closed in the committed file.
        self.assertFalse(any(p["capability_enabled"] for p in policy["shared_images"]["purposes"].values()))

