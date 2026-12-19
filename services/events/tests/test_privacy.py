"""Focused Events privacy participation and signed worker tests."""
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
from service.models import EventsGrant, Organizer, OrganizerInvitation, OrganizerMembership


def keypair():
    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                 serialization.NoEncryption())
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return (
        {"key_id": "identity-test-1", "private_key": base64.b64encode(seed).decode()},
        {"identity": {"identity-test-1": base64.b64encode(public).decode()},
         "events": {"identity-test-1": base64.b64encode(public).decode()},
         "finance": {"finance-test": base64.b64encode(public).decode()}},
    )


class EventsPrivacyTests(TestCase):
    def setUp(self):
        signing, trust = keypair()
        self.environment = patch.dict(os.environ, {
            "KOLOVIBE_ENV": "local",
            "KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(signing),
            "KOLOVIBE_EVENT_TRUST": json.dumps(trust),
            "KOLOVIBE_RABBITMQ_URL": "amqps://events:p@localhost:5671/kv",
            "KOLOVIBE_DEAD_LETTER_MODE": "publish",
            "KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS": "2",
            "KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS": "3",
            "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS": "4",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.account = uuid4()
        self.organizer = Organizer.objects.create(
            created_by_account_id=self.account, display_name="PRIVATE ORGANIZER NAME")
        self.membership = OrganizerMembership.objects.create(
            organizer=self.organizer, account_id=self.account, role="owner",
            granted_by_account_id=uuid4())
        second = Organizer.objects.create(created_by_account_id=uuid4(), display_name="Second")
        self.other_account = uuid4()
        self.other_membership = OrganizerMembership.objects.create(
            organizer=second, account_id=self.other_account, role="owner",
            granted_by_account_id=uuid4())
        self.manager_membership = OrganizerMembership.objects.create(
            organizer=second, account_id=self.account, role="manager", granted_by_account_id=uuid4())
        OrganizerInvitation.objects.create(
            organizer=self.organizer, role="manager", code_digest="PRIVATE-INVITATION-DIGEST",
            created_by_account_id=self.account, expires_at=timezone.now() + timedelta(hours=1))
        EventsGrant.objects.create(
            account_id=self.account, grant="event_review", reason_code="test",
            requested_by_account_id=uuid4(), approved_by_account_id=uuid4())

    def payload(self, service="events"):
        return {"request_id": str(uuid4()), "account_id": str(self.account), "service": service}

    def outbox(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT event_type,payload FROM event_outbox ORDER BY created_at")
            return cursor.fetchall()

    def request_args(self, *, audience="events", service="events"):
        payload = self.payload(service)
        envelope = event_signing.domain_envelope(
            uuid4(), "kolovibe.identity.privacy.erasure_requested.v1", producer="identity",
            aggregate_id=payload["request_id"], aggregate_version=1, data=payload,
        )
        return event_signing.domain_wire_args(envelope, audience=audience)

    def test_erasure_revokes_only_mutable_authority_once(self):
        event_id, payload = str(uuid4()), self.payload()
        self.assertTrue(privacy.erase(event_id, payload))
        self.assertFalse(privacy.erase(event_id, payload))
        self.membership.refresh_from_db()
        self.manager_membership.refresh_from_db()
        self.other_membership.refresh_from_db()
        self.organizer.refresh_from_db()
        self.assertEqual(self.membership.state, "active")
        self.assertEqual(self.manager_membership.state, "removed")
        self.assertEqual(self.organizer.state, "pending_verification")
        self.assertEqual(self.other_membership.state, "active")
        envelope = json.loads(self.outbox()[0][1])
        self.assertIn("organizer_ownership", envelope["data"]["retained"])
        self.assertIn("owner_memberships", envelope["data"]["retained"])

    def test_erasure_clears_every_member_chosen_display_name_and_nobody_elses(self):
        OrganizerMembership.objects.filter(pk__in=[self.membership.pk, self.manager_membership.pk]).update(
            display_name="Chosen name")
        OrganizerMembership.objects.filter(pk=self.other_membership.pk).update(display_name="Someone else")
        self.assertTrue(privacy.erase(str(uuid4()), self.payload()))
        names = dict(OrganizerMembership.objects.values_list("pk", "display_name"))
        self.assertEqual((names[self.membership.pk], names[self.manager_membership.pk],
                          names[self.other_membership.pk]), (None, None, "Someone else"))
        self.assertEqual(json.loads(self.outbox()[0][1])["data"]["counts"]["member_display_names_cleared"], 2)

    def test_export_omits_invitation_digest_and_private_organizer_content(self):
        self.assertTrue(privacy.export(str(uuid4()), self.payload()))
        envelope = json.loads(self.outbox()[0][1])
        rendered = json.dumps(envelope)
        self.assertNotIn("PRIVATE-INVITATION-DIGEST", rendered)
        self.assertNotIn("PRIVATE ORGANIZER NAME", rendered)
        self.assertNotIn(str(self.other_membership.id), rendered)
        self.assertLessEqual(len(envelope["data"]["data"]["memberships"]), privacy.EXPORT_ROW_LIMIT)

    def test_confirmation_dispatches_as_a_signed_domain_reply_to_identity(self):
        from service.events import ERASURE_CONFIRMED, dispatch_one

        self.assertTrue(privacy.erase(str(uuid4()), self.payload()))
        app = Mock()
        self.assertTrue(dispatch_one(app))
        args = app.send_task.call_args.kwargs["args"]
        self.assertEqual(app.send_task.call_args.args[0], "kolovibe.identity.domain_event.v1")
        self.assertEqual(event_signing.verify_domain(
            *args, audience="identity",
            producers={ERASURE_CONFIRMED: frozenset({"events"})}), "events")

    def test_export_payload_is_scrubbed_after_publish_commit(self):
        from service.events import dispatch_one

        self.assertTrue(privacy.export(str(uuid4()), self.payload()))
        app = Mock()
        self.assertTrue(dispatch_one(app))
        stored = self.outbox()[0][1]
        stored = json.loads(stored) if isinstance(stored, str) else stored
        self.assertNotIn("data", stored)
        self.assertIn("payload_hash", stored)

    def test_worker_refuses_unsigned_wrong_audience_and_cross_service_payload(self):
        from service.domain_worker import receive_event

        good = self.request_args()
        with self.assertRaises(event_signing.UnverifiedEvent):
            receive_event.run(*good[:3])
        with self.assertRaises(event_signing.UnverifiedEvent):
            receive_event.run(*self.request_args(audience="finance"))
        forged_signature = [*good[:3], {**good[3], "signature": good[3]["signature"][:-4] + "AAAA"}]
        with self.assertRaises(event_signing.UnverifiedEvent):
            receive_event.run(*forged_signature)
        with self.assertRaises(ValueError):
            receive_event.run(*self.request_args(service="finance"))
        self.assertEqual(self.outbox(), [])

    def test_malformed_and_duplicate_requests_have_no_duplicate_reply(self):
        with self.assertRaises(ValueError):
            privacy.export(str(uuid4()), {"request_id": "bad"})
        event_id, payload = str(uuid4()), self.payload()
        self.assertTrue(privacy.export(event_id, payload))
        self.assertFalse(privacy.export(event_id, payload))
        self.assertEqual(len(self.outbox()), 1)
