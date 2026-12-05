"""The shared consumer retry and dead-letter policy (#311, DEC-P2-08 as clarified by DEC-P2-21).

Unit level: the copies are identical, every consumer uses it, the attempt bound and the backoff schedule match the
owner's numbers, and a dead-letter record carries no payload. scripts/verify_dead_letter_broker.py proves the same
policy on a real RabbitMQ with the least-privilege accounts.
"""
import ast
import importlib.util
import json
import os
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import MagicMock, patch

import yaml
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
CONSUMERS = {  # service -> (module that declares the consumer task, task name)
    "points": ("celery_app.py", "kolovibe.points.event"),
    "engagement": ("celery_app.py", "kolovibe.engagement.event"),
    "identity": ("celery_app.py", "kolovibe.identity.event"),
    "creators": ("celery_app.py", "kolovibe.creators.event"),
    "moderation": ("celery_app.py", "kolovibe.moderation.event"),
    "business": ("celery_app.py", "kolovibe.business.event"),
    "content": ("media_tasks.py", "kolovibe.content.event"),
    "events": ("domain_worker.py", "kolovibe.events.domain_event.v1"),  # issue 383: Finance facts
}
QUEUES = {"content": "kolovibe.content.media", "events": "kolovibe.events"}  # where the task name does not say it
# Load one copy by path under its own name: other script tests import different services' `service` packages.
_spec = importlib.util.spec_from_file_location(
    "kolovibe_delivery_policy_under_test", ROOT / "services" / "points" / "service" / "delivery_policy.py")
policy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(policy)


class Request:
    def __init__(self, retries=0, called_directly=False):
        self.retries, self.called_directly = retries, called_directly


def task_class(**kwargs):
    from celery import Celery

    app = Celery("policy-test", broker="memory://")
    base = policy.consumer_task_base("points", "kolovibe.points", **kwargs)

    @app.task(name="kolovibe.points.event", base=base, bind=False)
    def receive(event_id, event_type, payload):
        raise AssertionError("not called in these tests")

    return receive


class DriftAndWiringTests(unittest.TestCase):
    def test_every_consumer_service_carries_the_same_copy(self):
        copies = {service: (ROOT / "services" / service / "service" / "delivery_policy.py").read_text()
                  for service in CONSUMERS}
        self.assertEqual(len(set(copies.values())), 1, "delivery_policy.py drifted between services")

    def test_every_consumer_task_uses_the_policy_and_no_private_retry(self):
        for service, (module, name) in CONSUMERS.items():
            tree = ast.parse((ROOT / "services" / service / "service" / module).read_text())
            found = False
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "task"):
                    continue
                keywords = {k.arg: k.value for k in node.keywords}
                if not (isinstance(keywords.get("name"), ast.Constant) and keywords["name"].value == name):
                    continue
                found = True
                base = keywords.get("base")
                self.assertTrue(isinstance(base, ast.Call) and getattr(base.func, "id", "") == "consumer_task_base",
                                f"{service}: {name} does not use the shared delivery policy")
                for private in ("autoretry_for", "retry_backoff", "max_retries", "bind"):
                    self.assertNotIn(private, keywords, f"{service}: {name} keeps a private retry option ({private})")
            self.assertTrue(found, f"{service}: {name} not found")

    def test_notification_worker_uses_the_shared_policy(self):
        tree = ast.parse((ROOT / "services" / "identity" / "service" / "notify_worker.py").read_text())
        tasks = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and getattr(node.func, "attr", "") == "task"]
        self.assertEqual(len(tasks), 1)
        keywords = {keyword.arg: keyword.value for keyword in tasks[0].keywords}
        base = keywords.get("base")
        self.assertTrue(isinstance(base, ast.Call) and getattr(base.func, "id", "") == "consumer_task_base")


class ScheduleTests(unittest.TestCase):
    def test_owner_numbers(self):
        self.assertEqual((policy.MAX_DELIVERY_ATTEMPTS, policy.BACKOFF_BASE_SECONDS, policy.BACKOFF_CAP_SECONDS,
                          policy.DEAD_LETTER_RETENTION_DAYS), (10, 2, 900, 14))

    def test_bounds_and_worst_case_match_dec_p2_21(self):
        bounds = [policy.backoff_bound(n) for n in range(1, 10)]
        self.assertEqual(bounds, [2, 4, 8, 16, 32, 64, 128, 256, 512])
        self.assertEqual(sum(bounds), 1022)
        for bad in (0, 10, -1, 1.0, "1"):
            with self.assertRaises(ValueError):
                policy.backoff_bound(bad)

    def test_full_jitter_stays_inside_the_bound(self):
        rng = random.Random(7)
        for n in range(1, 10):
            delays = [policy.backoff_delay(n, rng) for _ in range(500)]
            self.assertTrue(all(0 <= d <= policy.backoff_bound(n) for d in delays))
            self.assertLess(min(delays), policy.backoff_bound(n) * 0.1)  # jitter, not a fixed delay
            self.assertGreater(max(delays), policy.backoff_bound(n) * 0.9)

    def test_the_cap_applies_if_the_base_ever_grows(self):
        with patch.object(policy, "BACKOFF_BASE_SECONDS", 10):
            self.assertEqual(policy.backoff_bound(9), 900)


class ClassificationTests(unittest.TestCase):
    def test_only_dependency_failures_are_transient(self):
        from django.db import DataError, IntegrityError, InterfaceError, OperationalError, ProgrammingError

        transient = policy.transient_errors()
        for error in (OperationalError(), InterfaceError(), IntegrityError(), ConnectionError(), TimeoutError(),
                      policy.TransientError()):
            self.assertIsInstance(error, transient)
        for error in (ValueError(), KeyError(), TypeError(), RuntimeError(), DataError(), ProgrammingError(),
                      PermissionError()):
            self.assertNotIsInstance(error, transient)

    def test_a_service_can_add_its_own_outage_types(self):
        class StorageUnavailable(Exception):
            pass

        self.assertIsInstance(StorageUnavailable(), policy.transient_errors((StorageUnavailable,)))


class RecordTests(unittest.TestCase):
    EVENT = "8d0c1b4e-58f1-4d2c-9f2e-0d8f4c0b9a11"

    def domain_args(self, *, producer="engagement", audience="identity",
                    event_type="kolovibe.engagement.comment.created.v1"):
        import hashlib

        payload = {"comment_id": "c0b8d804-220b-48fc-9dae-419c2e0d64ee",
                   "video_id": "fb188e76-d6cc-4bc4-a48b-90b146f8854b", "parent_id": None}
        digest = lambda value: hashlib.sha256(json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False,
        ).encode("ascii")).hexdigest()
        envelope = {
            "schema_version": 1, "event_id": self.EVENT, "producer": producer, "type": event_type,
            "occurred_at": "2025-01-01T00:00:00+00:00", "aggregate_id": payload["comment_id"],
            "aggregate_version": 1, "correlation_id": self.EVENT, "payload_hash": digest(payload), "data": payload,
        }
        signature = {"v": 1, "producer": producer, "audience": audience, "key_id": "fixture",
                     "issued_at": "2025-01-01T00:00:00+00:00", "signature": "a" * 64}
        return (self.EVENT, event_type, envelope, signature), envelope

    def test_identifiers_and_integrity_metadata_only(self):
        payload = {"email": "person@example.test", "export": {"name": "Ama"}, "token": "secret-token"}
        record = policy.dead_letter_record(
            service="identity", route="kolovibe.identity.event", args=(self.EVENT, "privacy.export_delivered", payload),
            kwargs={}, attempts=10, failure_class="transient-exhausted",
            error=ValueError("person@example.test could not be exported"))
        self.assertEqual(set(record), {"record_version", "service", "route", "event_id", "event_type", "body_digest",
                                       "attempts", "failure_class", "error_type", "dead_lettered_at"})
        text = json.dumps(record)
        for secret in ("person@example.test", "Ama", "secret-token", "could not be exported"):
            self.assertNotIn(secret, text)
        self.assertEqual((record["event_id"], record["event_type"], record["error_type"], record["attempts"]),
                         (self.EVENT, "privacy.export_delivered", "ValueError", 10))
        self.assertEqual(record["body_digest"],
                         policy.body_digest((self.EVENT, "privacy.export_delivered", payload), {}))

    def test_supported_domain_event_gets_v2_stable_locator_only(self):
        args, envelope = self.domain_args()
        record = policy.dead_letter_record(
            service="identity", route="kolovibe.identity.domain_event.v1", args=args, kwargs={}, attempts=1,
            failure_class="terminal", error=ValueError("private event data"))
        self.assertEqual(set(record), {
            "record_version", "service", "route", "event_id", "event_type", "producer", "event_version",
            "envelope_digest", "attempts", "failure_class", "error_type", "dead_lettered_at",
        })
        self.assertEqual((record["record_version"], record["event_version"]), (2, 1))
        digest = policy._canonical_digest(envelope)
        self.assertEqual(record["envelope_digest"], digest)
        changed_signature = dict(args[3], signature="b" * 64, issued_at="2025-01-02T00:00:00+00:00")
        repeated = policy.dead_letter_record(
            service="identity", route="kolovibe.identity.domain_event.v1",
            args=args[:3] + (changed_signature,), kwargs={}, attempts=2,
            failure_class="terminal", error=ValueError())
        self.assertEqual(repeated["envelope_digest"], record["envelope_digest"])
        self.assertNotIn("body_digest", record)
        self.assertNotIn("private event data", json.dumps(record))

    def test_only_catalogued_producer_consumer_pairs_get_v2(self):
        cases = (
            ("identity", "identity", "privacy.export_delivered"),
            ("engagement", "events", "kolovibe.engagement.comment.created.v1"),
            ("finance", "identity", "kolovibe.finance.payment.succeeded.v1"),
        )
        for service, producer, event_type in cases:
            with self.subTest(service=service, producer=producer, event_type=event_type):
                args, _ = self.domain_args(producer=producer, event_type=event_type)
                record = policy.dead_letter_record(
                    service=service, route="untrusted.route", args=args, kwargs={}, attempts=1,
                    failure_class="terminal", error=ValueError())
                self.assertEqual(record["record_version"], 1)

    def test_v2_record_matches_the_catalogue_schema(self):
        catalogue = yaml.safe_load((ROOT / "packages/contracts/events/catalogue.yaml").read_text())
        validator = Draft202012Validator(
            catalogue["schemas"]["dead_letter_record_v2"], format_checker=FormatChecker(),
        )
        cases = (
            ("engagement", "identity", "kolovibe.identity.domain_event.v1",
             "kolovibe.engagement.comment.created.v1"),
            ("finance", "events", "kolovibe.events.domain_event.v1",
             "kolovibe.finance.payment.succeeded.v1"),
        )
        for producer, service, route, event_type in cases:
            with self.subTest(producer=producer, service=service):
                args, _ = self.domain_args(producer=producer, audience=service, event_type=event_type)
                record = policy.dead_letter_record(
                    service=service, route=route, args=args, kwargs={}, attempts=1,
                    failure_class="terminal", error=ValueError())
                validator.validate(record)

    def test_free_text_in_identifier_positions_is_dropped(self):
        weird = type("Weird Error!", (Exception,), {})
        record = policy.dead_letter_record(
            service="points", route="kolovibe.points.event", args=("person@example.test", "Hello World <b>", {}),
            kwargs=None, attempts=1, failure_class="terminal", error=weird())
        self.assertEqual((record["event_id"], record["event_type"], record["error_type"]), (None, None, "Exception"))

    def test_the_digest_changes_with_the_payload(self):
        a = policy.body_digest((self.EVENT, "t", {"n": 1}), {})
        self.assertEqual(a, policy.body_digest((self.EVENT, "t", {"n": 1}), {}))
        self.assertNotEqual(a, policy.body_digest((self.EVENT, "t", {"n": 2}), {}))


class TaskPolicyTests(unittest.TestCase):
    def setUp(self):
        self.task = task_class(sleep=lambda seconds: None)

    def apply(self, error, retries, mode="log"):
        from celery.exceptions import Retry

        with patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": mode}), \
                patch.object(self.task, "retry", side_effect=Retry()) as retry, \
                patch("sys.stderr") as stderr:
            try:
                result = self.task.apply_delivery_policy(error, ("8d0c1b4e-58f1-4d2c-9f2e-0d8f4c0b9a11", "x.y", {"a": 1}),
                                                         {}, Request(retries))
                outcome = ("handled", result)
            except Retry:
                outcome = ("retry", retry.call_args.kwargs)
            lines = "".join(call.args[0] for call in stderr.write.call_args_list if call.args)
        return outcome, lines

    def test_transient_failures_retry_until_attempt_ten_then_dead_letter(self):
        from django.db import OperationalError

        for retries in range(0, 9):  # attempts 1..9
            (kind, detail), _ = self.apply(OperationalError("db down"), retries)
            self.assertEqual(kind, "retry", f"attempt {retries + 1}")
            self.assertEqual(detail["max_retries"], 9)
            self.assertLessEqual(detail["countdown"], policy.backoff_bound(retries + 1))
        (kind, result), lines = self.apply(OperationalError("db down"), 9)  # attempt 10
        self.assertEqual((kind, result), ("handled", None))
        record = json.loads(lines)["kolovibe_dead_letter"]
        self.assertEqual((record["attempts"], record["failure_class"]), (10, "transient-exhausted"))
        self.assertNotIn("db down", lines)

    def test_a_terminal_failure_is_dead_lettered_on_the_first_attempt(self):
        (kind, result), lines = self.apply(ValueError("bad payload with person@example.test"), 0)
        self.assertEqual(kind, "handled")
        record = json.loads(lines)["kolovibe_dead_letter"]
        self.assertEqual((record["attempts"], record["failure_class"]), (1, "terminal"))
        self.assertNotIn("person@example.test", lines)

    def test_retry_publish_failure_requeues_original_after_pause_without_leaking_error(self):
        from celery.exceptions import Reject

        sleep = MagicMock()
        task = task_class(sleep=sleep)
        task.push_request(called_directly=False, is_eager=False, retries=0, id="test-retry")
        try:
            with patch.object(task, "signature_from_request") as signature, \
                    patch("kombu.Producer") as producer, patch("sys.stderr") as stderr:
                signature.return_value.apply_async.side_effect = ConnectionError("secret broker error")
                with self.assertRaises(Reject) as raised:
                    task.apply_delivery_policy(policy.TransientError(), ("e", "x.y", {}), {}, Request(0))
        finally:
            task.pop_request()
        self.assertTrue(raised.exception.requeue)
        sleep.assert_called_once_with(policy.UNAVAILABLE_PAUSE_SECONDS)
        self.assertNotIn("secret broker error", str(stderr.write.call_args_list))
        self.assertTrue(signature.call_args.kwargs["mandatory"])
        self.assertIs(signature.call_args.kwargs["producer"], producer.return_value)
        self.assertIs(producer.call_args.kwargs["on_return"], policy._reject_returned_message)

    def test_retry_with_dedicated_producer_republishes_through_celery(self):
        from celery.exceptions import Retry
        from kombu import Producer

        task = task_class(sleep=lambda seconds: None, publish_timeout=3, confirm_timeout=4)
        task.push_request(called_directly=False, is_eager=False, retries=0, id="test-retry",
                          args=("e", "x.y", {}), kwargs={},
                          delivery_info={"exchange": "", "routing_key": "kolovibe.points"})
        try:
            original_publish = Producer.publish
            with patch.object(Producer, "publish", autospec=True, side_effect=original_publish) as publish:
                with self.assertRaises(Retry):
                    task.apply_delivery_policy(policy.TransientError(), ("e", "x.y", {}), {}, Request(0))
            self.assertTrue(publish.call_args.kwargs["mandatory"])
            self.assertEqual((publish.call_args.kwargs["timeout"], publish.call_args.kwargs["confirm_timeout"]), (3, 4))
        finally:
            task.pop_request()
        with task.app.connection_for_read() as connection:
            queue = connection.SimpleQueue("kolovibe.points")
            try:
                message = queue.get(block=False)
                self.assertEqual(message.headers["retries"], 1)
                self.assertEqual(message.payload[0], ["e", "x.y", {}])
                message.ack()
            finally:
                queue.close()

    def test_outage_logging_or_pause_failure_still_requeues_original(self):
        from celery.exceptions import Reject

        for failed in ("log", "sleep"):
            sleep = MagicMock(side_effect=OSError("private failure") if failed == "sleep" else None)
            task = task_class(sleep=sleep)
            with self.subTest(failed=failed), patch.object(task, "retry", side_effect=Reject("retry", requeue=False)), \
                    patch.object(policy, "_log", side_effect=OSError("private failure") if failed == "log" else None):
                with self.assertRaises(Reject) as raised:
                    task.apply_delivery_policy(policy.TransientError(), ("e", "x.y", {}), {}, Request(0))
            self.assertTrue(raised.exception.requeue)
            self.assertNotIn("private failure", str(raised.exception))
            sleep.assert_called_once_with(policy.UNAVAILABLE_PAUSE_SECONDS)

    def test_publish_mode_stores_the_record_and_acknowledges(self):
        with patch.object(policy, "publish_dead_letter") as publish:
            (kind, result), _ = self.apply(ValueError(), 0, mode="publish")
        self.assertEqual(kind, "handled")
        publish.assert_called_once()
        self.assertEqual(publish.call_args.args[1], "kolovibe.points")

    def test_v2_evidence_is_recorded_only_after_broker_confirmation(self):
        record = {
            "record_version": 2, "service": "identity",
            "route": "kolovibe.identity.domain_event.v1",
            "event_id": "8d0c1b4e-58f1-4d2c-9f2e-0d8f4c0b9a11",
            "event_type": "kolovibe.engagement.follow.created.v1", "producer": "engagement",
            "event_version": 1, "envelope_digest": "a" * 64, "attempts": 1,
            "failure_class": "terminal", "error_type": "IntegrityError",
            "dead_lettered_at": "2026-12-05T00:00:00+00:00",
        }
        order = []
        with patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "publish"}), \
                patch.object(policy, "dead_letter_record", return_value=record), \
                patch.object(policy, "publish_dead_letter", side_effect=lambda *args, **kwargs: order.append("broker")), \
                patch.object(policy, "confirm_dead_letter_evidence",
                             side_effect=lambda received: order.append(("evidence", received))):
            self.task.apply_delivery_policy(ValueError(), ("event", "type", {}), {}, Request(0))
        self.assertEqual(order, ["broker", ("evidence", record)])

    def test_v2_publish_without_consumer_evidence_is_never_acknowledged(self):
        from celery.exceptions import Reject

        record = {
            "record_version": 2, "service": "identity",
            "route": "kolovibe.identity.domain_event.v1",
            "event_id": "8d0c1b4e-58f1-4d2c-9f2e-0d8f4c0b9a11",
            "event_type": "kolovibe.engagement.follow.created.v1", "producer": "engagement",
            "event_version": 1, "envelope_digest": "a" * 64, "attempts": 1,
            "failure_class": "terminal", "error_type": "IntegrityError",
            "dead_lettered_at": "2026-12-05T00:00:00+00:00",
        }
        with patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "publish"}), \
                patch.object(policy, "dead_letter_record", return_value=record), \
                patch.object(policy, "publish_dead_letter") as publish, \
                patch.object(policy, "confirm_dead_letter_evidence", side_effect=RuntimeError()), \
                patch("sys.stderr"):
            with self.assertRaises(Reject) as raised:
                self.task.apply_delivery_policy(ValueError(), ("event", "type", {}), {}, Request(0))
        self.assertTrue(raised.exception.requeue)
        self.assertEqual(publish.call_count, policy.UNAVAILABLE_PUBLISH_ATTEMPTS)

    def test_configured_timeouts_reach_retry_and_dead_letter_publishers(self):
        from celery.exceptions import Retry

        task = task_class(sleep=lambda seconds: None, publish_timeout=3, confirm_timeout=4)
        with patch.object(task, "retry", side_effect=Retry()) as retry:
            with self.assertRaises(Retry):
                task.apply_delivery_policy(policy.TransientError(), ("e", "x.y", {}), {}, Request(0))
        self.assertEqual((retry.call_args.kwargs["timeout"], retry.call_args.kwargs["confirm_timeout"]), (3, 4))
        with patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "publish"}), \
                patch.object(policy, "publish_dead_letter") as publish:
            task.apply_delivery_policy(ValueError(), ("e", "x.y", {}), {}, Request(0))
        self.assertEqual(publish.call_args.kwargs, {"timeout": 3, "confirm_timeout": 4})

    def test_publish_mode_never_acknowledges_when_the_record_cannot_be_stored(self):
        from celery.exceptions import Reject

        with patch.object(policy, "publish_dead_letter", side_effect=ConnectionError("NO_ROUTE")) as publish, \
                patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "publish"}), patch("sys.stderr"):
            with self.assertRaises(Reject) as raised:
                self.task.apply_delivery_policy(ValueError(), ("e", "x.y", {}), {}, Request(0))
        self.assertTrue(raised.exception.requeue)
        self.assertEqual(publish.call_count, policy.UNAVAILABLE_PUBLISH_ATTEMPTS)

    def test_dead_letter_outage_logging_or_pause_failure_still_requeues_original(self):
        from celery.exceptions import Reject

        for failed in ("log", "sleep"):
            sleep = MagicMock(side_effect=OSError("private failure") if failed == "sleep" else None)
            task = task_class(sleep=sleep)
            with self.subTest(failed=failed), patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "publish"}), \
                    patch.object(policy, "publish_dead_letter", side_effect=ConnectionError()), \
                    patch.object(policy, "_log", side_effect=OSError("private failure") if failed == "log" else None):
                with self.assertRaises(Reject) as raised:
                    task.apply_delivery_policy(ValueError(), ("e", "x.y", {}), {}, Request(0))
            self.assertTrue(raised.exception.requeue)
            self.assertNotIn("private failure", str(raised.exception))
            sleep.assert_called_once_with(policy.UNAVAILABLE_PAUSE_SECONDS)

    def test_an_unknown_mode_refuses_to_start(self):
        with patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "drop"}):
            with self.assertRaises(RuntimeError):
                task_class()

    def test_a_required_mode_must_match_at_startup(self):
        with patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "log"}):
            with self.assertRaises(RuntimeError):
                task_class(required_dead_letter_mode="publish")

    def test_a_direct_call_is_not_wrapped(self):
        # Tests and the in-process pipeline harness call the task body directly; its exception must propagate.
        with self.assertRaises(AssertionError):
            self.task("8d0c1b4e-58f1-4d2c-9f2e-0d8f4c0b9a11", "x.y", {})

    def test_the_publish_is_confirmed_mandatory_and_on_the_services_own_exchange(self):
        app = MagicMock()
        with patch("kombu.Producer") as producer:
            policy.publish_dead_letter(
                app, "kolovibe.points", {"record_version": policy.LEGACY_RECORD_VERSION, "event_id": None},
                timeout=3, confirm_timeout=4,
            )
        self.assertIs(producer.call_args.kwargs["on_return"], policy._reject_returned_message)
        self.assertFalse(producer.call_args.kwargs["auto_declare"])
        producer = producer.return_value
        options = producer.publish.call_args.kwargs
        self.assertEqual((options["exchange"].name, options["routing_key"], options["mandatory"],
                          options["delivery_mode"], options["declare"]),
                         ("kolovibe.points", "kolovibe.points.deadletter", True, 2, []))
        self.assertTrue(options["exchange"].no_declare)
        self.assertEqual((options["timeout"], options["confirm_timeout"]), (3, 4))

    def test_a_broker_return_keeps_the_delivery_unacknowledged(self):
        from celery.exceptions import Reject

        def returned(*args, **kwargs):
            policy._reject_returned_message(RuntimeError("NO_ROUTE"), "exchange", "route", None)

        with patch("kombu.Producer") as producer, patch.dict(
                os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "publish"}), patch("sys.stderr"):
            producer.return_value.publish.side_effect = returned
            with self.assertRaises(Reject) as raised:
                self.task.apply_delivery_policy(ValueError(), ("e", "x.y", {}), {}, Request(0))
        self.assertTrue(raised.exception.requeue)
        self.assertEqual(producer.return_value.publish.call_count, policy.UNAVAILABLE_PUBLISH_ATTEMPTS)


class TopologyTests(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT / "scripts" / "ops"))
        import render_dead_letter_topology as render
        self.render = render

    def test_every_consumer_queue_gets_a_bounded_14_day_queue_on_its_own_exchange(self):
        fragment = self.render.topology(5000)
        self.assertEqual(set(fragment), {"queues", "bindings"})  # never users or permissions
        queues = {q["name"]: q for q in fragment["queues"]}
        for service, (module, task) in CONSUMERS.items():
            queue = QUEUES.get(service, task.rsplit(".", 1)[0])
            dead = queues[queue + ".deadletter"]
            self.assertEqual(dead["arguments"]["x-message-ttl"], 14 * 86400 * 1000)
            self.assertEqual((dead["arguments"]["x-max-length"], dead["arguments"]["x-overflow"]),
                             (5000, "reject-publish"))
            self.assertIn({"source": queue, "vhost": "/kolovibe", "destination": queue + ".deadletter",
                           "destination_type": "queue", "routing_key": queue + ".deadletter", "arguments": {}},
                          fragment["bindings"])
    def test_notification_topology_is_explicit_until_its_exchange_is_provisioned(self):
        notify = "kolovibe.identity.notify"
        self.assertNotIn(notify + ".deadletter", {q["name"] for q in self.render.topology(5000)["queues"]})
        fragment = self.render.topology(5000, queues=(notify,))
        self.assertEqual(fragment["queues"][0]["name"], notify + ".deadletter")
        self.assertEqual(fragment["bindings"], [
            {"source": notify, "vhost": "/kolovibe", "destination": notify + ".deadletter",
             "destination_type": "queue", "routing_key": notify + ".deadletter", "arguments": {}}])

    def test_the_length_bound_has_no_default(self):
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            self.render.main([])
        for bad in (0, -1, 2_000_000, "10"):
            with self.assertRaises(ValueError):
                self.render.topology(bad)

    def test_dead_letter_queues_stay_outside_every_service_read_grant(self):
        import re
        import generate_r1_secrets as gen

        grants = (gen.BROKER_PERMISSIONS, gen.PROPOSED_BROKER_PERMISSIONS,
                  gen.PROPOSED_FINANCE_EVENTS_BROKER_PERMISSIONS, gen.PROPOSED_NOTIFY_BROKER_PERMISSIONS)
        queues = self.render.topology(10)["queues"] + self.render.topology(
            10, queues=("kolovibe.identity.notify",))["queues"]
        for queue in queues:
            for grant_set in grants:
                for service, (_configure, _write, read) in grant_set.items():
                    self.assertIsNone(re.search(read, queue["name"]), f"{service} could read {queue['name']}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
