"""Focused Finance privacy erasure/export and signed worker coverage."""
import base64
import json
import os
from datetime import timedelta
from unittest.mock import Mock, patch
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from service import event_signing, privacy
from service.models import Payment, PaymentProviderSubmission


def keypair():
    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                 serialization.NoEncryption())
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return (
        {"key_id": "identity-test-1", "private_key": base64.b64encode(seed).decode()},
        {"identity": {"identity-test-1": base64.b64encode(public).decode()},
         "finance": {"identity-test-1": base64.b64encode(public).decode()}},
    )


class FinancePrivacyTests(TestCase):
    def setUp(self):
        self.signing, self.trust = keypair()
        self.environment = patch.dict(os.environ, {
            "KOLOVIBE_ENV": "local",
            "KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(self.signing),
            "KOLOVIBE_EVENT_TRUST": json.dumps(self.trust),
            "KOLOVIBE_RABBITMQ_URL": "amqps://finance:p@localhost:5671/kv",
            "KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS": "2",
            "KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS": "3",
            "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS": "4",
            "KOLOVIBE_DEAD_LETTER_MODE": "log",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.account = uuid4()
        self.payment = Payment.objects.create(
            order_id=uuid4(), buyer_id=self.account, event_id=uuid4(), organizer_id=uuid4(),
            currency="USD", amount_minor=1000, organizer_payable_minor=950, platform_fee_minor=50,
            fee_policy_id=uuid4(), pricing_snapshot_hash="a" * 64,
            expires_at=timezone.now() + timedelta(hours=1),
        )
        self.other_payment = Payment.objects.create(
            order_id=uuid4(), buyer_id=uuid4(), event_id=uuid4(), organizer_id=uuid4(),
            currency="USD", amount_minor=2000, organizer_payable_minor=1900, platform_fee_minor=100,
            fee_policy_id=uuid4(), pricing_snapshot_hash="c" * 64,
            expires_at=timezone.now() + timedelta(hours=1),
        )
        PaymentProviderSubmission.objects.create(
            payment=self.payment, provider="sandbox", provider_reference="PRIVATE-PROVIDER-REFERENCE",
            idempotency_key="PRIVATE-IDEMPOTENCY-KEY", request_hash="b" * 64, submitted_at=timezone.now(),
        )

    def payload(self):
        return {"request_id": str(uuid4()), "account_id": str(self.account), "service": "finance"}

    def outbox(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT event_type,payload FROM event_outbox ORDER BY created_at")
            return cursor.fetchall()

    def request_args(self, kind, *, audience="finance", service="finance"):
        payload = self.payload()
        payload["service"] = service
        envelope = event_signing.domain_envelope(
            uuid4(), kind, producer="identity", aggregate_id=payload["request_id"],
            aggregate_version=1, data=payload,
        )
        return event_signing.domain_wire_args(envelope, audience=audience)

    def test_erasure_is_idempotent_and_never_mutates_financial_records(self):
        event_id, payload = str(uuid4()), self.payload()
        self.assertTrue(privacy.erase(event_id, payload))
        self.assertFalse(privacy.erase(event_id, payload))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.amount_minor, 1000)
        self.assertEqual(len(self.outbox()), 1)
        body = self.outbox()[0][1]
        envelope = json.loads(body) if isinstance(body, str) else body
        self.assertIn("payment_ledger_evidence", envelope["data"]["retained"])
        self.assertEqual(envelope["data"]["counts"], {})

    def test_export_is_bounded_and_omits_provider_secrets(self):
        self.assertTrue(privacy.export(str(uuid4()), self.payload()))
        body = self.outbox()[0][1]
        envelope = json.loads(body) if isinstance(body, str) else body
        rendered = json.dumps(envelope)
        self.assertNotIn("PRIVATE-PROVIDER-REFERENCE", rendered)
        self.assertNotIn("PRIVATE-IDEMPOTENCY-KEY", rendered)
        self.assertNotIn(str(self.other_payment.id), rendered)
        self.assertIn("provider_submissions", envelope["data"]["withheld"])
        self.assertLessEqual(len(envelope["data"]["data"]["payments"]), privacy.EXPORT_ROW_LIMIT)

    def test_confirmation_dispatches_as_a_signed_domain_reply_to_identity(self):
        from service.events import ERASURE_CONFIRMED, dispatch_one

        self.assertTrue(privacy.erase(str(uuid4()), self.payload()))
        app = Mock()
        self.assertTrue(dispatch_one(app))
        task, args = app.send_task.call_args.args[0], app.send_task.call_args.kwargs["args"]
        self.assertEqual(task, "kolovibe.identity.domain_event.v1")
        self.assertEqual(event_signing.verify_domain(
            *args, audience="identity",
            producers={ERASURE_CONFIRMED: frozenset({"finance"})}), "finance")

    def test_export_payload_is_scrubbed_after_publish_commit(self):
        from service.events import dispatch_one

        self.assertTrue(privacy.export(str(uuid4()), self.payload()))
        app = Mock()
        self.assertTrue(dispatch_one(app))
        stored = self.outbox()[0][1]
        stored = json.loads(stored) if isinstance(stored, str) else stored
        self.assertNotIn("data", stored)
        self.assertIn("payload_hash", stored)

    def test_worker_refuses_unsigned_cross_service_and_forged_messages(self):
        from service.domain_worker import receive_event

        good = self.request_args("kolovibe.identity.privacy.erasure_requested.v1")
        with self.assertRaises(event_signing.UnverifiedEvent):
            receive_event.run(*good[:3])
        with self.assertRaises(event_signing.UnverifiedEvent):
            receive_event.run(*self.request_args(
                "kolovibe.identity.privacy.erasure_requested.v1", audience="events"))
        forged_signature = [*good[:3], {**good[3], "signature": good[3]["signature"][:-4] + "AAAA"}]
        with self.assertRaises(event_signing.UnverifiedEvent):
            receive_event.run(*forged_signature)
        forged = self.request_args("kolovibe.identity.privacy.erasure_requested.v1", service="events")
        with self.assertRaises(ValueError):
            receive_event.run(*forged)
        self.assertEqual(len(self.outbox()), 0)

    def test_malformed_requests_are_rejected_without_an_inbox_or_reply(self):
        with self.assertRaises(ValueError):
            privacy.erase(str(uuid4()), {"request_id": "not-a-uuid"})
        with connection.cursor() as cursor:
            cursor.execute("SELECT count(*) FROM event_inbox")
            self.assertEqual(cursor.fetchone()[0], 0)
        self.assertEqual(self.outbox(), [])
