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

    def test_publish_mode_stores_the_record_and_acknowledges(self):
        with patch.object(policy, "publish_dead_letter") as publish:
            (kind, result), _ = self.apply(ValueError(), 0, mode="publish")
        self.assertEqual(kind, "handled")
        publish.assert_called_once()
        self.assertEqual(publish.call_args.args[1], "kolovibe.points")

    def test_publish_mode_never_acknowledges_when_the_record_cannot_be_stored(self):
        from celery.exceptions import Reject

        with patch.object(policy, "publish_dead_letter", side_effect=ConnectionError("NO_ROUTE")) as publish, \
                patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "publish"}), patch("sys.stderr"):
            with self.assertRaises(Reject) as raised:
                self.task.apply_delivery_policy(ValueError(), ("e", "x.y", {}), {}, Request(0))
        self.assertTrue(raised.exception.requeue)
        self.assertEqual(publish.call_count, policy.UNAVAILABLE_PUBLISH_ATTEMPTS)

    def test_an_unknown_mode_refuses_to_start(self):
        with patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "drop"}):
            with self.assertRaises(RuntimeError):
                task_class()

    def test_a_direct_call_is_not_wrapped(self):
        # Tests and the in-process pipeline harness call the task body directly; its exception must propagate.
        with self.assertRaises(AssertionError):
            self.task("8d0c1b4e-58f1-4d2c-9f2e-0d8f4c0b9a11", "x.y", {})

    def test_the_publish_is_confirmed_mandatory_and_on_the_services_own_exchange(self):
        producer = MagicMock()
        app = MagicMock()
        app.producer_or_acquire.return_value.__enter__.return_value = producer
        policy.publish_dead_letter(app, "kolovibe.points", {"event_id": None})
        options = producer.publish.call_args.kwargs
        self.assertEqual((options["exchange"].name, options["routing_key"], options["mandatory"],
                          options["delivery_mode"], options["declare"]),
                         ("kolovibe.points", "kolovibe.points.deadletter", True, 2, []))
        self.assertTrue(options["exchange"].no_declare)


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

    def test_the_length_bound_has_no_default(self):
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            self.render.main([])
        for bad in (0, -1, 2_000_000, "10"):
            with self.assertRaises(ValueError):
                self.render.topology(bad)

    def test_dead_letter_queues_stay_outside_every_service_read_grant(self):
        import re
        import generate_r1_secrets as gen

        grants = {**gen.BROKER_PERMISSIONS, **gen.PROPOSED_BROKER_PERMISSIONS,
                  **gen.PROPOSED_FINANCE_EVENTS_BROKER_PERMISSIONS}
        for queue in self.render.topology(10)["queues"]:
            for service, (_configure, _write, read) in grants.items():
                self.assertIsNone(re.search(read, queue["name"]), f"{service} could read {queue['name']}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
