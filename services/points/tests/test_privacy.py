"""Focused Points append-only privacy participation and signed worker tests."""
import base64
import json
import os
from unittest.mock import Mock, patch
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.db import connection
from django.test import TestCase

from service import event_signing, privacy
from service.models import AuditEvent, DailyAwardCount, PointsEntry, QualificationReceipt


def keypair():
    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                 serialization.NoEncryption())
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return (
        {"key_id": "identity-test-1", "private_key": base64.b64encode(seed).decode()},
        {"identity": {"identity-test-1": base64.b64encode(public).decode()},
         "points": {"identity-test-1": base64.b64encode(public).decode()}},
    )


class PointsPrivacyTests(TestCase):
    def setUp(self):
        signing, trust = keypair()
        self.environment = patch.dict(os.environ, {
            "KOLOVIBE_ENV": "local",
            "KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(signing),
            "KOLOVIBE_EVENT_TRUST": json.dumps(trust),
            "KOLOVIBE_RABBITMQ_URL": "amqps://points:p@localhost:5671/kv",
            "KOLOVIBE_DEAD_LETTER_MODE": "log",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.account = uuid4()
        self.entry = PointsEntry.objects.create(
            creator_user_id=self.account, source_decision_id=uuid4(), delta=1,
            entry_type="AWARD", rule_version="pilot_v1", reason_code="qualified_view", video_id=uuid4())
        self.receipt = QualificationReceipt.objects.create(
            id=uuid4(), creator_user_id=self.account, qualified_at=self.entry.created_at,
            status="posted", reason_code="PRIVATE-REASON")
        DailyAwardCount.objects.create(creator_user_id=self.account, day=self.entry.created_at.date(), awards=1)
        AuditEvent.objects.create(
            kind="PRIVATE-AUDIT", actor_id=self.account, subject_type="account", subject_id=self.account)
        self.other_entry = PointsEntry.objects.create(
            creator_user_id=uuid4(), source_decision_id=uuid4(), delta=1,
            entry_type="AWARD", rule_version="pilot_v1", reason_code="other", video_id=uuid4())

    def payload(self, service="points"):
        return {"request_id": str(uuid4()), "account_id": str(self.account), "service": service}

    def outbox(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT event_type,payload FROM event_outbox ORDER BY created_at")
            return cursor.fetchall()

    def request_args(self, *, audience="points", service="points"):
        payload = self.payload(service)
        envelope = event_signing.domain_envelope(
            uuid4(), "kolovibe.identity.privacy.erasure_requested.v1", producer="identity",
            aggregate_id=payload["request_id"], aggregate_version=1, data=payload,
        )
        return event_signing.domain_wire_args(envelope, audience=audience)

    def test_erasure_is_idempotent_and_preserves_the_non_cash_ledger(self):
        event_id, payload = str(uuid4()), self.payload()
        self.assertTrue(privacy.erase(event_id, payload))
        self.assertFalse(privacy.erase(event_id, payload))
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.delta, 1)
        envelope = json.loads(self.outbox()[0][1])
        self.assertIn("points_ledger", envelope["data"]["retained"])
        self.assertEqual(envelope["data"]["counts"], {})

    def test_export_withholds_private_audit_and_stays_bounded(self):
        self.assertTrue(privacy.export(str(uuid4()), self.payload()))
        envelope = json.loads(self.outbox()[0][1])
        rendered = json.dumps(envelope)
        self.assertNotIn("PRIVATE-AUDIT", rendered)
        self.assertNotIn(str(self.other_entry.entry_id), rendered)
        self.assertIn("audit_events", envelope["data"]["withheld"])
        self.assertLessEqual(len(envelope["data"]["data"]["points_entries"]), privacy.EXPORT_ROW_LIMIT)

    def test_confirmation_dispatches_as_a_signed_domain_reply_to_identity(self):
        from service.events import ERASURE_CONFIRMED, dispatch_one

        self.assertTrue(privacy.erase(str(uuid4()), self.payload()))
        app = Mock()
        self.assertTrue(dispatch_one(app))
        args = app.send_task.call_args.kwargs["args"]
        self.assertEqual(app.send_task.call_args.args[0], "kolovibe.identity.domain_event.v1")
        self.assertEqual(event_signing.verify_domain(
            *args, audience="identity",
            producers={ERASURE_CONFIRMED: frozenset({"points"})}), "points")

    def test_reply_dispatcher_sends_only_privacy_replies(self):
        """E-09c: the production reply dispatcher sends the replies to Identity and leaves every other event."""
        from io import StringIO

        from django.core.management import call_command
        other = str(uuid4())
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s)",
                           [other, "dec003.points_test", "{}"])
        self.assertTrue(privacy.erase(str(uuid4()), self.payload()))
        app = Mock()
        out = StringIO()
        with patch("service.celery_app.app", app):
            call_command("dispatch_privacy_replies", "--limit", "10", stdout=out)
        self.assertEqual(out.getvalue().strip(), "Dispatched 1 points privacy replies")
        self.assertEqual([c.args[0] for c in app.send_task.call_args_list], ["kolovibe.identity.domain_event.v1"])
        with connection.cursor() as cursor:
            cursor.execute("SELECT published_at FROM event_outbox WHERE id = %s", [other])
            self.assertIsNone(cursor.fetchone()[0], "a non-reply event stays in the outbox")

    def test_export_payload_is_scrubbed_after_publish_commit(self):
        from service.events import dispatch_one

        self.assertTrue(privacy.export(str(uuid4()), self.payload()))
        app = Mock()
        self.assertTrue(dispatch_one(app))
        stored = json.loads(self.outbox()[0][1])
        self.assertNotIn("data", stored)
        self.assertIn("payload_hash", stored)

    def test_domain_worker_refuses_unsigned_wrong_audience_and_cross_service_payload(self):
        from service.celery_app import receive_domain_event

        good = self.request_args()
        with self.assertRaises(event_signing.UnverifiedEvent):
            receive_domain_event.run(*good[:3])
        with self.assertRaises(event_signing.UnverifiedEvent):
            receive_domain_event.run(*self.request_args(audience="finance"))
        forged_signature = [*good[:3], {**good[3], "signature": good[3]["signature"][:-4] + "AAAA"}]
        with self.assertRaises(event_signing.UnverifiedEvent):
            receive_domain_event.run(*forged_signature)
        with self.assertRaises(ValueError):
            receive_domain_event.run(*self.request_args(service="finance"))
        self.assertEqual(self.outbox(), [])

    def test_malformed_and_duplicate_requests_are_safe(self):
        with self.assertRaises(ValueError):
            privacy.export(str(uuid4()), {"request_id": str(uuid4())})
        event_id, payload = str(uuid4()), self.payload()
        self.assertTrue(privacy.export(event_id, payload))
        self.assertFalse(privacy.export(event_id, payload))
        self.assertEqual(len(self.outbox()), 1)
