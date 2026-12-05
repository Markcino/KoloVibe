import hashlib
import json
import os
import uuid
from unittest.mock import patch

from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from service import events, producer_replay
from service.models import Comment


@override_settings(ENVIRONMENT="local")
class ProducerReplayTests(TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {"KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED": "1"})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        if connection.vendor == "sqlite":
            with connection.cursor() as cursor:
                cursor.execute(
                    "CREATE TABLE IF NOT EXISTS event_outbox (id char(36) PRIMARY KEY, event_type text NOT NULL, "
                    "payload text NOT NULL, published_at text NULL, attempts integer NOT NULL DEFAULT 0)"
                )
            connection.ensure_connection()
            connection.connection.create_function("now", 0, lambda: timezone.now().isoformat())
        self.comment = Comment.objects.create(
            video_id=uuid.uuid4(), video_creator_id=uuid.uuid4(), author_account_id=uuid.uuid4(), text="private",
        )
        self.event_id = str(uuid.uuid4())
        self.envelope = events.domain_envelope(
            self.event_id, events.COMMENT_CREATED, producer="engagement",
            aggregate_id=str(self.comment.id), aggregate_version=self.comment.version,
            data={
                "comment_id": str(self.comment.id), "video_id": str(self.comment.video_id), "parent_id": None,
            },
        )
        with connection.cursor() as cursor:
            payload = json.dumps(self.envelope, separators=(",", ":"))
            if connection.vendor == "postgresql":
                cursor.execute(
                    "INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s::jsonb)",
                    [self.event_id, events.COMMENT_CREATED, payload],
                )
            else:
                cursor.execute(
                    "INSERT INTO event_outbox (id,event_type,payload) VALUES (%s,%s,%s)",
                    [self.event_id, events.COMMENT_CREATED, payload],
                )
        self.envelope = events.published_fact(self.event_id, events.COMMENT_CREATED)
        self.command = {
            "record_version": 2, "producer": "engagement", "consumer": "identity",
            "route": "kolovibe.identity.domain_event.v1", "event_id": self.event_id,
            "event_type": events.COMMENT_CREATED, "event_version": 1,
            "envelope_digest": self.digest(self.envelope), "reason_code": "incident_recovery",
            "change_ticket": "INC-311",
        }
        self.command["dead_letter_record"] = {
            "record_version": 2, "service": "identity", "route": self.command["route"],
            "event_id": self.event_id, "event_type": self.command["event_type"],
            "producer": "engagement", "event_version": 1,
            "envelope_digest": self.command["envelope_digest"], "attempts": 10,
            "failure_class": "transient-exhausted", "error_type": "TransientError",
            "dead_lettered_at": "2026-12-05T00:00:00+00:00",
        }
        self.replay_id = str(uuid.uuid4())
        self.body = {
            "replay_id": self.replay_id, "actor_id": str(uuid.uuid4()), "role": "administrator",
            "mfa_verified": True,
            "step_up": {
                "account_id": None, "purpose": "engagement.event_replay",
                "resource_id": self.event_id, "action_digest": "",
            },
            "command": self.command, "action_digest": "",
        }
        self.body["step_up"]["account_id"] = self.body["actor_id"]
        self.body["action_digest"] = producer_replay.action_digest(self.command)
        self.body["step_up"]["action_digest"] = self.body["action_digest"]

    @staticmethod
    def digest(value):
        canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
        return hashlib.sha256(canonical.encode("ascii")).hexdigest()

    def request(self, *, caller="gateway", body=None):
        request = RequestFactory().post(
            "/internal/event-replay", json.dumps(self.body if body is None else body),
            content_type="application/json",
        )
        request.service_caller = caller
        return request

    def test_exact_authoritative_event_is_revalidated_and_republished(self):
        stored = producer_replay._load_envelope(
            self.event_id, self.command["event_type"], 1, self.command["envelope_digest"],
        )
        self.assertEqual(stored, self.envelope)
        self.assertTrue(producer_replay._revalidate_domain_state(stored))
        with patch("service.producer_replay._publish") as publish:
            response = producer_replay.replay(self.request())
        self.assertEqual(response.status_code, 202, (response.content, publish.call_count, publish.call_args))
        answer = json.loads(response.content)
        self.assertEqual(answer, {
            "status": "queued", "replay_id": self.replay_id, "producer": "engagement",
            "consumer": "identity", "route": "kolovibe.identity.domain_event.v1",
            "event_id": self.event_id, "event_type": events.COMMENT_CREATED, "event_version": 1,
            "envelope_digest": self.command["envelope_digest"],
        })
        publish.assert_called_once()
        self.assertEqual(publish.call_args.args[0], self.envelope)

    def test_repeated_replay_keeps_event_id_and_envelope_stable_for_consumer_deduplication(self):
        with patch("service.producer_replay._publish") as publish:
            first = producer_replay.replay(self.request())
            second = producer_replay.replay(self.request())
        self.assertEqual((first.status_code, second.status_code), (202, 202))
        self.assertEqual([call.args[0] for call in publish.call_args_list],
                         [self.envelope, self.envelope])
        with connection.cursor() as cursor:
            cursor.execute("SELECT attempts FROM event_outbox WHERE id = %s", [self.event_id])
            self.assertEqual(cursor.fetchone()[0], 2)

    def test_changed_digest_or_stale_comment_state_refuses_without_publication(self):
        for mutate in ("digest", "state"):
            with self.subTest(mutate=mutate), patch("service.producer_replay._publish") as publish:
                body = json.loads(json.dumps(self.body))
                if mutate == "digest":
                    body["command"]["envelope_digest"] = "0" * 64
                    body["command"]["dead_letter_record"]["envelope_digest"] = "0" * 64
                    body["action_digest"] = producer_replay.action_digest(body["command"])
                    body["step_up"]["action_digest"] = body["action_digest"]
                else:
                    self.comment.state = Comment.State.REMOVED
                    self.comment.text = None
                    self.comment.save(update_fields=("state", "text"))
                response = producer_replay.replay(self.request(body=body))
                self.assertEqual(response.status_code, 409)
                publish.assert_not_called()
                if mutate == "state":
                    self.comment.state = Comment.State.PUBLISHED
                    self.comment.text = "private"
                    self.comment.save(update_fields=("state", "text"))

    def test_missing_authoritative_outbox_evidence_refuses_without_publication(self):
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM event_outbox WHERE id = %s", [self.event_id])
        with patch("service.producer_replay._publish") as publish:
            response = producer_replay.replay(self.request())
        self.assertEqual(response.status_code, 409)
        publish.assert_not_called()

    def test_incomplete_cross_service_and_raw_payload_locators_are_rejected(self):
        cases = {
            "missing_event_id": lambda command: command.pop("event_id"),
            "cross_producer": lambda command: command.update(producer="finance"),
            "cross_consumer": lambda command: command.update(consumer="events"),
            "raw_payload": lambda command: command.update(payload={"comment": "must not be accepted"}),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name), patch("service.producer_replay._publish") as publish:
                body = json.loads(json.dumps(self.body))
                mutate(body["command"])
                response = producer_replay.replay(self.request(body=body))
                self.assertEqual(response.status_code, 400)
                publish.assert_not_called()

    def test_v1_wrong_proof_and_invalid_reason_are_rejected(self):
        cases = []
        v1 = json.loads(json.dumps(self.body))
        v1["command"]["record_version"] = 1
        cases.append(v1)
        wrong_proof = json.loads(json.dumps(self.body))
        wrong_proof["step_up"]["action_digest"] = "0" * 64
        cases.append(wrong_proof)
        bad_reason = json.loads(json.dumps(self.body))
        bad_reason["command"]["reason_code"] = "contains spaces"
        cases.append(bad_reason)
        for body in cases:
            with self.subTest(body=body), patch("service.producer_replay._publish") as publish:
                self.assertEqual(producer_replay.replay(self.request(body=body)).status_code, 400)
                publish.assert_not_called()

    def test_non_gateway_and_disabled_capability_fail_closed(self):
        self.assertEqual(producer_replay.replay(self.request(caller="identity")).status_code, 403)
        with patch.dict(os.environ, {"KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED": ""}):
            self.assertEqual(producer_replay.replay(self.request()).status_code, 403)
