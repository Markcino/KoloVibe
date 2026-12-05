import json
import uuid
from datetime import timedelta

from django.db import connection
from django.test import RequestFactory, TestCase
from django.utils import timezone

from service import event_replay_evidence


class EventReplayEvidenceTests(TestCase):
    def setUp(self):
        self.record = {
            "record_version": 2, "service": "events", "route": "kolovibe.events.domain_event.v1",
            "event_id": str(uuid.uuid4()), "event_type": "kolovibe.finance.payment.succeeded.v1",
            "producer": "finance", "event_version": 1, "envelope_digest": "a" * 64,
            "attempts": 10, "failure_class": "transient-exhausted", "error_type": "TransientError",
            "dead_lettered_at": timezone.now().isoformat(),
        }
        self.digest = event_replay_evidence.validate(self.record)

    def test_confirmed_exact_record_is_idempotently_available(self):
        self.assertEqual(event_replay_evidence.confirm(self.record), self.digest)
        self.assertEqual(event_replay_evidence.confirm(self.record), self.digest)
        receipt = event_replay_evidence.lookup(self.record)
        self.assertEqual(receipt["record_digest"], self.digest)
        self.assertEqual(receipt["reference"], "event_dead_letter_evidence:" + self.digest)
        self.assertEqual(receipt["consumer"], "events")
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM event_dead_letter_evidence WHERE record_digest = %s",
                [self.digest],
            )
            self.assertEqual(cursor.fetchone()[0], 1)

    def test_changed_expired_or_unconfirmed_record_fails_closed(self):
        self.assertIsNone(event_replay_evidence.lookup(self.record))
        event_replay_evidence.confirm(self.record)
        changed = dict(self.record, envelope_digest="b" * 64)
        self.assertIsNone(event_replay_evidence.lookup(changed))
        expired = dict(
            self.record,
            dead_lettered_at=(timezone.now() - event_replay_evidence.RETENTION - timedelta(seconds=1)).isoformat(),
        )
        event_replay_evidence.confirm(expired)
        self.assertIsNone(event_replay_evidence.lookup(expired))

    def request(self, record=None, *, caller="gateway"):
        request = RequestFactory().post(
            "/internal/events/event-replay/evidence",
            json.dumps({"dead_letter_record": self.record if record is None else record}),
            content_type="application/json",
        )
        request.service_caller = caller
        return request

    def test_authenticated_lookup_requires_gateway_and_exact_confirmed_evidence(self):
        self.assertEqual(event_replay_evidence.evidence(self.request(caller="finance")).status_code, 403)
        self.assertEqual(event_replay_evidence.evidence(self.request()).status_code, 409)
        event_replay_evidence.confirm(self.record)
        response = event_replay_evidence.evidence(self.request())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), {
            "status": "confirmed", "consumer": "events", "record_digest": self.digest,
            "reference": "event_dead_letter_evidence:" + self.digest,
            "confirmed_at": json.loads(response.content)["confirmed_at"],
        })
