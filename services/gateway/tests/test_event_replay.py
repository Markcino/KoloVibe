import json
import uuid
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError

from django.test import RequestFactory, SimpleTestCase, override_settings

from service import capabilities, event_replay


class EventReplayTests(SimpleTestCase):
    def setUp(self):
        self.actor_id = str(uuid.uuid4())
        self.command = {
            "record_version": 2, "producer": "engagement", "consumer": "identity",
            "route": "kolovibe.identity.domain_event.v1", "event_id": str(uuid.uuid4()),
            "event_type": "kolovibe.engagement.comment.created.v1", "event_version": 1,
            "envelope_digest": "a" * 64, "reason_code": "incident_recovery", "change_ticket": "INC-311",
        }
        self.command["dead_letter_record"] = {
            "record_version": 2, "service": "identity", "route": self.command["route"],
            "event_id": self.command["event_id"], "event_type": self.command["event_type"],
            "producer": self.command["producer"], "event_version": 1,
            "envelope_digest": self.command["envelope_digest"], "attempts": 1,
            "failure_class": "terminal", "error_type": "IntegrityError",
            "dead_lettered_at": "2026-12-05T00:00:00+00:00",
        }
        self.step_token = "s" * 48
        self.action_digest = event_replay.action_digest(self.command)
        self.confirmed_at = "2026-12-05T00:00:00+00:00"
        self.attestation = {
            "replay_id": str(uuid.uuid4()), "account_id": self.actor_id,
            "purpose": "engagement.event_replay", "resource_id": self.command["event_id"],
            "action_digest": self.action_digest,
            "evidence_digest": event_replay._dead_letter_digest(self.command["dead_letter_record"]),
            "evidence_reference": (
                "event_dead_letter_evidence:"
                + event_replay._dead_letter_digest(self.command["dead_letter_record"])
            ),
            "evidence_confirmed_at": self.confirmed_at,
        }

    def test_replay_capability_is_closed_unless_explicitly_enabled(self):
        with override_settings(ENVIRONMENT="local", LOCAL_EVENT_REPLAY_ENABLED=False):
            self.assertFalse(capabilities.enabled("event_replay"))
        with override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=()):
            self.assertFalse(capabilities.enabled("event_replay"))
        with override_settings(ENVIRONMENT="production"):
            self.assertFalse(capabilities.enabled("event_replay"))

    def request(self, command=None, *, include_token=True):
        request = RequestFactory().post(
            "/api/v1/admin/event-replay",
            json.dumps(self.command if command is None else command),
            content_type="application/json",
            HTTP_AUTHORIZATION="Bearer access-token",
            **({"HTTP_X_STEP_UP_TOKEN": self.step_token} if include_token else {}),
        )
        return request

    @staticmethod
    def answer(status, body):
        return SimpleNamespace(status_code=status, content=json.dumps(body).encode("utf-8"))

    def test_exact_v2_locator_uses_current_identity_attestation_and_owner_route(self):
        calls = []
        internal_calls = []

        def identity(path, payload, expected, **kwargs):
            calls.append((path, payload, expected))
            if path.endswith("/start"):
                return self.answer(201, {**self.attestation, "attempt_id": payload["attempt_id"]})
            return self.answer(200, {"ok": True})

        producer_result = {
            "status": "queued", "replay_id": self.attestation["replay_id"], "producer": "engagement",
            "consumer": "identity", "route": "kolovibe.identity.domain_event.v1",
            "event_id": self.command["event_id"], "event_type": self.command["event_type"],
            "event_version": 1, "envelope_digest": self.command["envelope_digest"],
        }

        @contextmanager
        def internal(audience, path, **kwargs):
            internal_calls.append((audience, path, json.loads(kwargs["payload"])))
            if path == "/internal/auth/event-replay/evidence":
                answer = {
                    "status": "confirmed", "consumer": "identity",
                    "record_digest": event_replay._dead_letter_digest(self.command["dead_letter_record"]),
                }
                yield SimpleNamespace(status=200, read=lambda maximum: json.dumps(answer).encode("utf-8"))
                return
            self.assertEqual((audience, path, kwargs["method"]), ("engagement", "/internal/event-replay", "POST"))
            request_body = json.loads(kwargs["payload"])
            self.assertEqual(request_body["step_up"]["action_digest"], self.action_digest)
            self.assertEqual(request_body["command"], self.command)
            yield SimpleNamespace(status=202, read=lambda maximum: json.dumps(producer_result).encode("utf-8"))

        with patch("service.event_replay.enabled", return_value=True), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")), \
                patch("service.event_replay.accounts._bearer", return_value="access-token"), \
                patch("service.event_replay.accounts._invoke", side_effect=identity), \
                patch("service.event_replay.signed_internal_request", side_effect=internal):
            response = event_replay.replay(self.request())
        self.assertEqual(response.status_code, 202)
        self.assertEqual(json.loads(response.content), producer_result)
        self.assertEqual([call[0] for call in calls], [
            "/internal/auth/event-replay/start", "/internal/auth/event-replay/complete",
        ])
        self.assertEqual(calls[0][1]["step_up_token"], self.step_token)
        self.assertEqual(calls[0][1]["action_digest"], self.action_digest)
        self.assertIsNone(calls[0][1]["consumer_evidence"])
        self.assertEqual([(audience, path) for audience, path, _ in internal_calls], [
            ("engagement", "/internal/event-replay"),
        ])

    def test_events_consumer_receipt_is_forwarded_into_identity_commit(self):
        command = dict(
            self.command, producer="finance", consumer="events",
            route="kolovibe.events.domain_event.v1",
            event_type="kolovibe.finance.payment.failed.v1",
        )
        command["dead_letter_record"] = dict(
            command["dead_letter_record"], producer="finance", service="events",
            route=command["route"], event_type=command["event_type"],
        )
        digest = event_replay.action_digest(command)
        evidence_digest = event_replay._dead_letter_digest(command["dead_letter_record"])
        receipt = {
            "consumer": "events", "record_digest": evidence_digest,
            "reference": "event_dead_letter_evidence:" + evidence_digest,
            "confirmed_at": self.confirmed_at,
        }
        calls = []

        def identity(path, payload, expected, **kwargs):
            calls.append((path, payload))
            if path.endswith("/start"):
                self.assertEqual(payload["consumer_evidence"], receipt)
                return self.answer(201, {
                    "replay_id": str(uuid.uuid4()), "attempt_id": payload["attempt_id"],
                    "account_id": self.actor_id, "purpose": "finance.event_replay",
                    "resource_id": command["event_id"], "action_digest": digest,
                    "evidence_digest": evidence_digest,
                    "evidence_reference": receipt["reference"],
                    "evidence_confirmed_at": receipt["confirmed_at"],
                })
            return self.answer(200, {"status": "recorded"})

        replay_id_holder = []

        @contextmanager
        def internal(audience, path, **kwargs):
            if path.endswith("/evidence"):
                yield SimpleNamespace(
                    status=200,
                    read=lambda maximum: json.dumps({"status": "confirmed", **receipt}).encode(),
                )
                return
            body = json.loads(kwargs["payload"])
            replay_id_holder.append(body["replay_id"])
            yield SimpleNamespace(
                status=202,
                read=lambda maximum: json.dumps({
                    "status": "queued", "replay_id": body["replay_id"],
                    "producer": "finance", "consumer": "events",
                    "route": command["route"], "event_id": command["event_id"],
                    "event_type": command["event_type"], "event_version": 1,
                    "envelope_digest": command["envelope_digest"],
                }).encode(),
            )

        with patch("service.event_replay.enabled", return_value=True), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")), \
                patch("service.event_replay.accounts._bearer", return_value="access-token"), \
                patch("service.event_replay.accounts._invoke", side_effect=identity), \
                patch("service.event_replay.signed_internal_request", side_effect=internal):
            response = event_replay.replay(self.request(command))
        self.assertEqual(response.status_code, 202)
        self.assertEqual([path for path, _ in calls], [
            "/internal/auth/event-replay/start",
            "/internal/auth/event-replay/complete",
        ])
        self.assertEqual(calls[1][1]["replay_id"], replay_id_holder[0])

    def test_v1_non_admin_missing_step_up_and_disabled_capability_fail_closed(self):
        legacy = dict(self.command, record_version=1)
        with patch("service.event_replay.enabled", return_value=True), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")), \
                patch("service.event_replay.accounts._bearer", return_value="access-token"), \
                patch("service.event_replay.accounts._invoke") as identity:
            self.assertEqual(event_replay.replay(self.request(legacy)).status_code, 400)
            identity.assert_not_called()
        with patch("service.event_replay.enabled", return_value=True), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "moderator")):
            self.assertEqual(event_replay.replay(self.request()).status_code, 403)
        with patch("service.event_replay.enabled", return_value=True), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")), \
                patch("service.event_replay.accounts._bearer", return_value="access-token"):
            self.assertEqual(event_replay.replay(self.request(include_token=False)).status_code, 403)
        with patch("service.event_replay.enabled", return_value=False), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")) as principal:
            self.assertEqual(event_replay.replay(self.request()).status_code, 404)
            principal.assert_called_once()
        with patch("service.event_replay.enabled", return_value=False), \
                patch("service.event_replay.principal", return_value=event_replay._error("Unauthenticated", 401)):
            self.assertEqual(event_replay.replay(self.request()).status_code, 401)

    def test_incomplete_cross_service_and_raw_payload_locators_are_refused_before_identity(self):
        cases = {
            "missing_record_version": {key: value for key, value in self.command.items()
                                       if key != "record_version"},
            "missing_envelope_digest": {key: value for key, value in self.command.items()
                                        if key != "envelope_digest"},
            "missing_dead_letter_evidence": {key: value for key, value in self.command.items()
                                             if key != "dead_letter_record"},
            "cross_service": dict(self.command, consumer="events"),
            "raw_payload": dict(self.command, payload={"private": "must not be accepted"}),
        }
        for name, command in cases.items():
            with self.subTest(case=name), \
                    patch("service.event_replay.enabled", return_value=True), \
                    patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")), \
                    patch("service.event_replay.accounts._bearer", return_value="access-token"), \
                    patch("service.event_replay.accounts._invoke") as identity:
                response = event_replay.replay(self.request(command))
                self.assertEqual(response.status_code, 400)
                identity.assert_not_called()

    def test_identity_refusal_stops_before_producer_publication(self):
        with patch("service.event_replay.enabled", return_value=True), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")), \
                patch("service.event_replay.accounts._bearer", return_value="access-token"), \
                patch("service.event_replay.accounts._invoke", return_value=event_replay._error("Refused", 403)), \
                patch("service.event_replay.signed_internal_request") as producer:
            response = event_replay.replay(self.request())
        self.assertEqual(response.status_code, 403)
        producer.assert_not_called()

    def test_invalid_identity_attestation_is_recovered_before_producer_publication(self):
        calls = []

        def identity(path, payload, expected, **kwargs):
            calls.append((path, payload))
            if path.endswith("/start"):
                return self.answer(201, {"replay_id": str(uuid.uuid4())})
            if path.endswith("/recover"):
                return self.answer(200, {
                    "status": "recovered", "replay_id": str(uuid.uuid4()),
                })
            return self.answer(503, {"detail": "unexpected"})

        with patch("service.event_replay.enabled", return_value=True), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")), \
                patch("service.event_replay.accounts._bearer", return_value="access-token"), \
                patch("service.event_replay.accounts._invoke", side_effect=identity), \
                patch("service.event_replay.signed_internal_request") as producer:
            response = event_replay.replay(self.request())
        self.assertEqual(response.status_code, 503)
        self.assertEqual([path for path, _ in calls], [
            "/internal/auth/event-replay/start",
            "/internal/auth/event-replay/recover",
        ])
        self.assertEqual(calls[1][1]["attempt_id"], calls[0][1]["attempt_id"])
        self.assertEqual(calls[1][1]["step_up_token"], self.step_token)
        producer.assert_not_called()

    def test_ambiguous_identity_start_recovers_step_up_before_returning_unavailable(self):
        calls = []

        def identity(path, payload, expected, **kwargs):
            calls.append((path, payload))
            if path.endswith("/start"):
                return event_replay._error("Identity unavailable", 503)
            return self.answer(200, {"status": "recovered", "replay_id": str(uuid.uuid4())})

        with patch("service.event_replay.enabled", return_value=True), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")), \
                patch("service.event_replay.accounts._bearer", return_value="access-token"), \
                patch("service.event_replay.accounts._invoke", side_effect=identity), \
                patch("service.event_replay.signed_internal_request") as producer:
            response = event_replay.replay(self.request())
        self.assertEqual(response.status_code, 503)
        self.assertEqual([path for path, _ in calls], [
            "/internal/auth/event-replay/start",
            "/internal/auth/event-replay/recover",
        ])
        producer.assert_not_called()

    def test_missing_consumer_owned_evidence_stops_before_identity_and_producer(self):
        command = dict(self.command, producer="finance", consumer="events",
                       route="kolovibe.events.domain_event.v1",
                       event_type="kolovibe.finance.payment.succeeded.v1")
        command["dead_letter_record"] = dict(
            self.command["dead_letter_record"], producer="finance", service="events",
            route="kolovibe.events.domain_event.v1",
            event_type="kolovibe.finance.payment.succeeded.v1",
        )
        missing = HTTPError("https://identity.test", 409, "missing", {}, None)
        with patch("service.event_replay.enabled", return_value=True), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")), \
                patch("service.event_replay.accounts._bearer", return_value="access-token"), \
                patch("service.event_replay.accounts._invoke") as identity, \
                patch("service.event_replay.signed_internal_request", side_effect=missing) as producer:
            response = event_replay.replay(self.request(command))
        self.assertEqual(response.status_code, 409)
        identity.assert_not_called()
        producer.assert_called_once()

    def test_unverified_consumer_evidence_response_is_unavailable_before_step_up(self):
        command = dict(self.command, producer="finance", consumer="events",
                       route="kolovibe.events.domain_event.v1",
                       event_type="kolovibe.finance.payment.succeeded.v1")
        command["dead_letter_record"] = dict(
            self.command["dead_letter_record"], producer="finance", service="events",
            route="kolovibe.events.domain_event.v1",
            event_type="kolovibe.finance.payment.succeeded.v1",
        )

        @contextmanager
        def wrong(audience, path, **kwargs):
            yield SimpleNamespace(
                status=200,
                read=lambda maximum: json.dumps({
                    "status": "confirmed", "consumer": audience, "record_digest": "0" * 64,
                    "reference": "event_dead_letter_evidence:" + "0" * 64,
                    "confirmed_at": self.confirmed_at,
                }).encode("utf-8"),
            )

        with patch("service.event_replay.enabled", return_value=True), \
                patch("service.event_replay.principal", return_value=(self.actor_id, "administrator")), \
                patch("service.event_replay.accounts._bearer", return_value="access-token"), \
                patch("service.event_replay.accounts._invoke") as identity, \
                patch("service.event_replay.signed_internal_request", side_effect=wrong):
            response = event_replay.replay(self.request(command))
        self.assertEqual(response.status_code, 503)
        identity.assert_not_called()
