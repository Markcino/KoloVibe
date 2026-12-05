import json
import secrets
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone

from service import accounts, event_replay, event_replay_evidence, step_up
from service.event_replay import validate_command
from service.models import Account, EventReplayRecord, LoginSession, SecurityEvent, StepUpProof


class EventReplayEvidenceTests(SimpleTestCase):
    def setUp(self):
        self.command = {
            "record_version": 2,
            "producer": "engagement",
            "consumer": "identity",
            "route": "kolovibe.identity.domain_event.v1",
            "event_id": str(uuid.uuid4()),
            "event_type": "kolovibe.engagement.comment.created.v1",
            "event_version": 1,
            "envelope_digest": "a" * 64,
            "reason_code": "incident_recovery",
            "change_ticket": "INC-311",
        }
        self.command["dead_letter_record"] = {
            "record_version": 2,
            "service": "identity",
            "route": self.command["route"],
            "event_id": self.command["event_id"],
            "event_type": self.command["event_type"],
            "producer": self.command["producer"],
            "event_version": 1,
            "envelope_digest": self.command["envelope_digest"],
            "attempts": 10,
            "failure_class": "transient-exhausted",
            "error_type": "TransientError",
            "dead_lettered_at": "2026-12-05T00:00:00+00:00",
        }

    def test_complete_v2_dead_letter_metadata_is_accepted(self):
        self.assertEqual(validate_command(self.command), self.command["event_id"])

    def test_missing_or_mismatched_dead_letter_metadata_is_rejected(self):
        cases = {
            "missing_record": lambda command: command.pop("dead_letter_record"),
            "mismatched_digest": lambda command: command["dead_letter_record"].update(envelope_digest="b" * 64),
            "wrong_service": lambda command: command["dead_letter_record"].update(service="events"),
            "invalid_attempt_count": lambda command: command["dead_letter_record"].update(
                attempts=9, failure_class="transient-exhausted",
            ),
            "raw_payload": lambda command: command["dead_letter_record"].update(payload={"private": "forbidden"}),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                command = {
                    **self.command,
                    "dead_letter_record": dict(self.command["dead_letter_record"]),
                }
                mutate(command)
                with self.assertRaises((ValueError, TypeError)):
                    validate_command(command)

    def test_consumer_evidence_validation_accepts_only_the_exact_supported_v2_record(self):
        record = self.command["dead_letter_record"]
        self.assertEqual(event_replay_evidence.validate(record),
                         event_replay_evidence.digest(record))
        for changed in (
            dict(record, producer="finance"),
            dict(record, route="kolovibe.events.domain_event.v1"),
            dict(record, event_version=2),
        ):
            with self.subTest(record=changed), self.assertRaises(ValueError):
                event_replay_evidence.validate(changed)


class EventReplayAuthorizationTests(TestCase):
    def setUp(self):
        self.password = secrets.token_urlsafe(32)
        self.account = Account.objects.create_user("admin@example.test", self.password, "Administrator")
        self.account.role = Account.Role.ADMINISTRATOR
        self.account.save(update_fields=["role"])
        now = timezone.now()
        self.session = LoginSession.objects.create(
            account=self.account, refresh_digest=secrets.token_hex(32),
            expires_at=now + timedelta(days=1), authenticated_role=Account.Role.ADMINISTRATOR,
            mfa_verified_at=now,
        )
        self.access_token = accounts._issue(self.session)["access_token"]
        self.step_up_token = secrets.token_urlsafe(48)
        self.command = {
            "record_version": 2, "producer": "engagement", "consumer": "identity",
            "route": "kolovibe.identity.domain_event.v1", "event_id": str(uuid.uuid4()),
            "event_type": "kolovibe.engagement.follow.created.v1", "event_version": 1,
            "envelope_digest": "a" * 64, "reason_code": "incident_recovery",
            "change_ticket": "INC-311",
        }
        self.command["dead_letter_record"] = {
            "record_version": 2, "service": "identity", "route": self.command["route"],
            "event_id": self.command["event_id"], "event_type": self.command["event_type"],
            "producer": "engagement", "event_version": 1,
            "envelope_digest": self.command["envelope_digest"], "attempts": 1,
            "failure_class": "terminal", "error_type": "IntegrityError",
            "dead_lettered_at": now.isoformat(),
        }
        self.action_digest = event_replay.action_digest(self.command)
        self.attempt_id = str(uuid.uuid4())
        self.consumer_evidence = None
        evidence_digest = event_replay_evidence.digest(self.command["dead_letter_record"])
        self.identity_receipt = {
            "consumer": "identity",
            "record_digest": evidence_digest,
            "reference": "event_dead_letter_evidence:" + evidence_digest,
            "confirmed_at": now.isoformat(),
        }
        StepUpProof.objects.create(
            digest=step_up._proof_digest(self.step_up_token), account=self.account, session=self.session,
            purpose="engagement.event_replay", audience="engagement",
            resource_id=self.command["event_id"], action_digest=self.action_digest,
            expires_at=now + timedelta(minutes=5),
        )

    def request(self):
        request = RequestFactory().post(
            "/internal/auth/event-replay/start",
            json.dumps({
                "access_token": self.access_token, "step_up_token": self.step_up_token,
                "command": self.command, "action_digest": self.action_digest,
                "attempt_id": self.attempt_id, "consumer_evidence": self.consumer_evidence,
            }),
            content_type="application/json",
        )
        request.service_caller = "gateway"
        return request

    def test_missing_consumer_evidence_does_not_consume_step_up_or_create_replay_audit(self):
        with patch("service.event_replay.event_replay_evidence.lookup", return_value=None), \
                patch("service.event_replay._session_for_access", return_value=self.session):
            response = event_replay.start(self.request())
        self.assertEqual(response.status_code, 409)
        self.assertIsNone(StepUpProof.objects.get().used_at)
        self.assertFalse(EventReplayRecord.objects.exists())

    def test_confirmed_exact_evidence_consumes_action_proof_once_and_audits_one_replay(self):
        with patch(
            "service.event_replay.event_replay_evidence.lookup",
            return_value=self.identity_receipt,
        ), patch("service.event_replay._session_for_access", return_value=self.session):
            first = event_replay.start(self.request())
            second = event_replay.start(self.request())
        self.assertEqual((first.status_code, second.status_code), (201, 201))
        self.assertEqual(json.loads(first.content), json.loads(second.content))
        self.assertIsNotNone(StepUpProof.objects.get().used_at)
        self.assertEqual(EventReplayRecord.objects.count(), 1)
        self.assertTrue(SecurityEvent.objects.filter(kind="account.event_replay_started").exists())
        replay = EventReplayRecord.objects.get()
        self.assertEqual(replay.evidence_digest, self.identity_receipt["record_digest"])
        self.assertEqual(replay.evidence_reference, self.identity_receipt["reference"])
        self.assertEqual(replay.evidence_confirmed_at.isoformat(), self.identity_receipt["confirmed_at"])

    def test_finance_replay_reuses_events_authenticated_lookup_without_identity_table_query(self):
        StepUpProof.objects.all().delete()
        self.command.update(
            producer="finance", consumer="events", route="kolovibe.events.domain_event.v1",
            event_type="kolovibe.finance.payment.failed.v1",
        )
        self.command["dead_letter_record"].update(
            producer="finance", service="events", route="kolovibe.events.domain_event.v1",
            event_type="kolovibe.finance.payment.failed.v1",
        )
        self.action_digest = event_replay.action_digest(self.command)
        evidence_digest = event_replay_evidence.digest(self.command["dead_letter_record"])
        self.consumer_evidence = {
            "consumer": "events", "record_digest": evidence_digest,
            "reference": "event_dead_letter_evidence:" + evidence_digest,
            "confirmed_at": timezone.now().isoformat(),
        }
        StepUpProof.objects.create(
            digest=step_up._proof_digest(self.step_up_token), account=self.account, session=self.session,
            purpose="finance.event_replay", audience="finance",
            resource_id=self.command["event_id"], action_digest=self.action_digest,
            expires_at=timezone.now() + timedelta(minutes=5),
        )
        with patch("service.event_replay.event_replay_evidence.lookup") as lookup, \
                patch("service.event_replay._session_for_access", return_value=self.session):
            response = event_replay.start(self.request())
        self.assertEqual(response.status_code, 201)
        lookup.assert_not_called()

    def test_replay_completion_is_audited_once_for_retried_identical_result(self):
        with patch(
            "service.event_replay.event_replay_evidence.lookup",
            return_value=self.identity_receipt,
        ), patch("service.event_replay._session_for_access", return_value=self.session):
            started = event_replay.start(self.request())
        replay_id = json.loads(started.content)["replay_id"]

        def complete():
            request = RequestFactory().post(
                "/internal/auth/event-replay/complete",
                json.dumps({
                    "replay_id": replay_id, "result": "queued",
                    "event_type": self.command["event_type"],
                }),
                content_type="application/json",
            )
            request.service_caller = "gateway"
            return event_replay.complete(request)

        self.assertEqual((complete().status_code, complete().status_code), (200, 200))
        replay = EventReplayRecord.objects.get(pk=replay_id)
        self.assertEqual(replay.result, EventReplayRecord.Result.QUEUED)
        self.assertEqual(
            SecurityEvent.objects.filter(kind="account.event_replay_completed").count(), 1,
        )

    def recover_request(self):
        request = RequestFactory().post(
            "/internal/auth/event-replay/recover",
            json.dumps({
                "access_token": self.access_token, "step_up_token": self.step_up_token,
                "attempt_id": self.attempt_id, "action_digest": self.action_digest,
            }),
            content_type="application/json",
        )
        request.service_caller = "gateway"
        return request

    def test_invalid_start_attestation_can_recover_proof_once_without_duplicate_audit(self):
        with patch(
            "service.event_replay.event_replay_evidence.lookup",
            return_value=self.identity_receipt,
        ), patch("service.event_replay._session_for_access", return_value=self.session):
            response = event_replay.start(self.request())
        self.assertEqual(response.status_code, 201)
        self.assertIsNotNone(StepUpProof.objects.get().used_at)

        with patch("service.event_replay._session_for_access", return_value=self.session):
            first = event_replay.recover(self.recover_request())
            second = event_replay.recover(self.recover_request())
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(json.loads(first.content), json.loads(second.content))
        self.assertIsNone(StepUpProof.objects.get().used_at)
        replay = EventReplayRecord.objects.get()
        self.assertEqual(replay.result, EventReplayRecord.Result.RECOVERED)
        self.assertEqual(
            SecurityEvent.objects.filter(kind="account.event_replay_refused").count(), 1,
        )

        with patch(
            "service.event_replay.event_replay_evidence.lookup",
            return_value=self.identity_receipt,
        ), patch("service.event_replay._session_for_access", return_value=self.session):
            reused = event_replay.start(self.request())
        self.assertEqual(reused.status_code, 409)

    def test_recovery_does_not_restore_a_proof_for_another_attempt_or_action(self):
        with patch(
            "service.event_replay.event_replay_evidence.lookup",
            return_value=self.identity_receipt,
        ), patch("service.event_replay._session_for_access", return_value=self.session):
            self.assertEqual(event_replay.start(self.request()).status_code, 201)
        request = self.recover_request()
        body = json.loads(request.body)
        body["action_digest"] = "0" * 64
        request = RequestFactory().post(
            "/internal/auth/event-replay/recover", json.dumps(body), content_type="application/json",
        )
        request.service_caller = "gateway"
        with patch("service.event_replay._session_for_access", return_value=self.session):
            response = event_replay.recover(request)
        self.assertEqual(response.status_code, 409)
        self.assertIsNotNone(StepUpProof.objects.get().used_at)
        self.assertEqual(EventReplayRecord.objects.get().result, EventReplayRecord.Result.PENDING)

    def test_replay_audit_retains_verified_evidence_after_consumer_receipt_expires(self):
        with patch(
            "service.event_replay.event_replay_evidence.lookup",
            return_value=self.identity_receipt,
        ), patch("service.event_replay._session_for_access", return_value=self.session):
            self.assertEqual(event_replay.start(self.request()).status_code, 201)
        replay = EventReplayRecord.objects.get()
        retained = (
            replay.evidence_digest, replay.evidence_reference, replay.evidence_confirmed_at,
        )
        with patch("service.event_replay.event_replay_evidence.lookup", return_value=None):
            self.assertIsNone(
                event_replay_evidence.lookup(self.command["dead_letter_record"])
            )
        replay.refresh_from_db()
        self.assertEqual(
            (replay.evidence_digest, replay.evidence_reference, replay.evidence_confirmed_at),
            retained,
        )
