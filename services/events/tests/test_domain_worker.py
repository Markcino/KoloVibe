"""Issue 383: the Events worker on `kolovibe.events` verifies before anything else, applies a Finance fact once, and
classifies failures for the shared bounded-retry and dead-letter policy.

The Finance keys are generated per test run (test_finance_facts.py); the policies are test data (tests/support.py).
"""
import ast
import json
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.test import SimpleTestCase, override_settings

from service import event_signing
from service.models import FinanceFact, Order, Ticket

from .support import POLICY
from .test_finance_facts import FAILED, ROGUE_KEY, SUCCEEDED, TRUST, FactTestCase

SERVICE = Path(__file__).resolve().parents[1] / "service"
BROKER_URL = "amqps://events:p@localhost:5671/kv"
TIMEOUTS = {"KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS": "2",
            "KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS": "3",
            "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS": "4"}


def worker():
    with patch.dict(os.environ, {"KOLOVIBE_ENV": "local", "KOLOVIBE_RABBITMQ_URL": BROKER_URL,
                                 "KOLOVIBE_DEAD_LETTER_MODE": "publish",
                                 "KOLOVIBE_EVENT_TRUST": json.dumps({**TRUST, "identity": TRUST["finance"]}),
                                 **TIMEOUTS}):
        from service import domain_worker
    return domain_worker


class Request:
    def __init__(self, retries=0):
        self.retries, self.called_directly = retries, False


class WorkerTests(FactTestCase):
    def setUp(self):
        super().setUp()
        self.worker = worker()

    def run_task(self, args):
        return self.worker.receive_event.run(*args)

    def test_a_signed_fact_is_applied_once_and_every_redelivery_is_a_no_op(self):
        order = self.ordered()
        args = self.fact(order)
        self.assertEqual(self.run_task(args), "applied")
        for _ in range(3):
            self.assertEqual(self.run_task(args), "duplicate")
        self.assertEqual((Ticket.objects.count(), FinanceFact.objects.count()), (3, 1))
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "paid")
        # A redelivery re-signed later (the Finance publisher re-sends after a lost confirm) is still the same fact.
        resigned = event_signing.domain_wire_args(args[2], audience="events")
        self.assertEqual(resigned[:3], args[:3])
        self.assertEqual(self.run_task(resigned), "duplicate")
        self.assertEqual((Ticket.objects.count(), FinanceFact.objects.count()), (3, 1))

    def test_a_failure_fact_is_recorded(self):
        order = self.ordered()
        self.assertEqual(self.run_task(self.fact(order, FAILED)), "recorded")
        self.assertFalse(Ticket.objects.exists())

    def test_unsigned_tampered_or_wrong_producer_messages_are_refused_before_anything_runs(self):
        order = self.ordered()
        good = self.fact(order)
        cases = {
            "unsigned": good[:3] + [None],
            "tampered body": [good[0], good[1], dict(good[2], data={**good[2]["data"], "order_id": str(uuid4())}),
                              good[3]],
            "tampered signature": good[:3] + [{**good[3], "signature": good[3]["signature"][:-4] + "AAAA"}],
            "wrong producer": self.fact(order, producer="business", key=ROGUE_KEY),
            "finance claimed with another key": self.fact(order, key=ROGUE_KEY),
            "another audience": self.fact(order, audience="identity"),
            "a type Events does not take": [good[0], "kolovibe.finance.refund.settled.v1", good[2], good[3]],
        }
        with patch("service.finance_facts.receive") as receive:
            for name, args in cases.items():
                with self.subTest(name), self.assertRaises(event_signing.UnverifiedEvent):
                    self.run_task(args)
        receive.assert_not_called()  # refused before Django work or any database access
        self.assertFalse(FinanceFact.objects.exists() or Ticket.objects.exists())
        self.assertEqual(Order.objects.get(pk=order["id"]).state, "pending_payment")

    def test_the_same_event_id_with_another_body_is_quarantined_not_applied(self):
        order = self.ordered()
        args = self.fact(order)
        self.assertEqual(self.run_task(args), "applied")
        changed = self.fact(order, event_id=args[0], money={"amount": "1.00", "currency": "USD"})
        with self.assertRaises(self.worker.IntegrityConflict):
            self.run_task(changed)
        self.assertEqual((Ticket.objects.count(), FinanceFact.objects.count()), (3, 1))

    def test_a_missing_policy_is_transient_and_rolls_back(self):
        order = self.ordered()
        args = self.fact(order)
        with override_settings(EVENTS_POLICY={k: v for k, v in POLICY.items() if k != "ticket_currencies"}):
            with self.assertRaises(self.worker.TransientError):
                self.run_task(args)
        self.assertFalse(FinanceFact.objects.exists())
        self.assertEqual(self.run_task(args), "applied")


class DeliveryPolicyTests(SimpleTestCase):
    def setUp(self):
        self.worker = worker()
        self.task = self.worker.receive_event

    def test_refusals_and_conflicts_are_terminal_and_outages_are_transient(self):
        from service.delivery_policy import transient_errors

        transient = transient_errors((self.worker.TransientError,))
        for error in (event_signing.UnverifiedEvent("x"), self.worker.IntegrityConflict("x")):
            self.assertNotIsInstance(error, transient)
        self.assertIsInstance(self.worker.TransientError("x"), transient)

    def test_a_refused_message_is_dead_lettered_at_once_with_ids_only(self):
        event_id = str(uuid4())
        payload = {"data": {"order_id": str(uuid4()), "money": {"amount": "56.25", "currency": "USD"}}}
        with patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": "publish"}), \
                patch("service.delivery_policy.publish_dead_letter") as publish:
            self.assertIsNone(self.task.apply_delivery_policy(
                event_signing.UnverifiedEvent("Unsigned domain event"), (event_id, SUCCEEDED, payload, None), {},
                Request()))
        self.assertEqual(publish.call_args.kwargs, {"timeout": 3.0, "confirm_timeout": 4.0})
        record = publish.call_args.args[2]
        self.assertEqual((record["service"], record["route"], record["event_id"], record["event_type"],
                          record["attempts"], record["failure_class"], record["error_type"]),
                         ("events", "kolovibe.events.domain_event.v1", event_id, SUCCEEDED, 1, "terminal",
                          "UnverifiedEvent"))
        for leaked in (payload["data"]["order_id"], "56.25", "Unsigned"):
            self.assertNotIn(leaked, json.dumps(record))

    def test_delivery_stays_in_publish_mode_if_environment_changes_after_startup(self):
        for mode in ("", "log", "invalid"):
            with self.subTest(mode=mode), patch.dict(os.environ, {"KOLOVIBE_DEAD_LETTER_MODE": mode}), \
                    patch("service.delivery_policy.publish_dead_letter") as publish:
                self.assertIsNone(self.task.apply_delivery_policy(
                    event_signing.UnverifiedEvent("bad"), (str(uuid4()), SUCCEEDED, {}, None), {}, Request()))
                publish.assert_called_once()

    def test_the_worker_refuses_to_start_without_a_usable_trusted_key_for_finance(self):
        import importlib.util

        base = {"KOLOVIBE_ENV": "local", "KOLOVIBE_RABBITMQ_URL": BROKER_URL, "KOLOVIBE_DEAD_LETTER_MODE": "publish",
                **TIMEOUTS}
        with patch.dict(os.environ, {**base, "KOLOVIBE_EVENT_TRUST": json.dumps(TRUST)}, clear=True):
            self.worker.require_trust(self.worker.PRODUCERS)
        cases = {
            "missing": ({}, "no trusted key for finance"),
            "empty": ({"KOLOVIBE_EVENT_TRUST": "{}"}, "no trusted key for finance"),
            "no finance keys": ({"KOLOVIBE_EVENT_TRUST": json.dumps({"finance": {}})}, "no trusted key for finance"),
            "other producer only": ({"KOLOVIBE_EVENT_TRUST": json.dumps({"business": TRUST["business"]})},
                                    "no trusted key for finance"),
            "short key": ({"KOLOVIBE_EVENT_TRUST": json.dumps({"finance": {"f-1": "AAAA"}})}, "invalid trusted key"),
            "non-string key": ({"KOLOVIBE_EVENT_TRUST": json.dumps({"finance": {"f-1": 7}})}, "invalid trusted key"),
            "malformed JSON": ({"KOLOVIBE_EVENT_TRUST": "{"}, "cannot read"),
            "unreadable file": ({"KOLOVIBE_EVENT_TRUST_FILE": "/nonexistent/kolovibe-trust.json"}, "cannot read"),
        }
        for name, (environment, message) in cases.items():
            with self.subTest(name), patch.dict(os.environ, {**base, **environment}, clear=True):
                with self.assertRaisesRegex(RuntimeError, message):
                    self.worker.require_trust(self.worker.PRODUCERS)
        # Starting the worker module itself fails closed, not only the helper.
        spec = importlib.util.spec_from_file_location("service._domain_worker_startup_probe",
                                                      SERVICE / "domain_worker.py")
        probe = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, base, clear=True), \
                self.assertRaisesRegex(RuntimeError, "no trusted key for finance"):
            spec.loader.exec_module(probe)

    def test_the_task_uses_the_shared_policy_and_its_own_queue(self):
        self.assertEqual((self.task.name, self.worker.QUEUE), ("kolovibe.events.domain_event.v1", "kolovibe.events"))
        self.assertTrue(hasattr(self.task, "apply_delivery_policy"))
        app = self.worker.app
        self.assertEqual((app.conf.task_default_queue, app.conf.task_acks_late, app.conf.worker_prefetch_multiplier),
                         ("kolovibe.events", True, 1))
        self.assertEqual(app.conf.accept_content, ["json"])

    def test_the_allow_list_matches_the_consumer_body(self):
        from service import finance_facts

        self.assertEqual(self.worker.PRODUCERS, finance_facts.PRODUCERS)

    def test_verification_is_the_first_call_in_the_task(self):
        tree = ast.parse((SERVICE / "domain_worker.py").read_text())
        task = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                    and node.name == "receive_event")
        calls = [node.func.id for node in ast.walk(task) if isinstance(node, ast.Call) and hasattr(node.func, "id")]
        self.assertEqual(calls[0], "verify_domain")
        self.assertNotIn("verify", calls)  # never the legacy path that may accept unsigned messages

    def test_the_shared_policy_copy_is_identical(self):
        services = SERVICE.parents[1]
        self.assertEqual((services / "events/service/delivery_policy.py").read_text(),
                         (services / "identity/service/delivery_policy.py").read_text())

    def test_the_worker_runs_only_locally_over_authenticated_tls(self):
        from service import broker

        for url in ("amqp://u:p@h:5672/kv", "amqps://h:5671/kv", "amqps://u:p@h:5672/kv", ""):
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                broker.validate_broker_url(url)
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "staging", "KOLOVIBE_RABBITMQ_URL": BROKER_URL}):
            with self.assertRaises(RuntimeError):
                broker.build_app("kolovibe.events", "kolovibe-events")
        for mode in ("", "log", "invalid"):
            with self.subTest(mode=mode), patch.dict(os.environ, {
                    "KOLOVIBE_ENV": "local", "KOLOVIBE_RABBITMQ_URL": BROKER_URL,
                    "KOLOVIBE_DEAD_LETTER_MODE": mode}):
                with self.assertRaisesRegex(RuntimeError, "DEAD_LETTER_MODE=publish"):
                    broker.build_app("kolovibe.events", "kolovibe-events")

    def test_worker_requires_explicit_finite_positive_broker_timeouts(self):
        from service import broker

        base = {"KOLOVIBE_ENV": "local", "KOLOVIBE_RABBITMQ_URL": BROKER_URL,
                "KOLOVIBE_DEAD_LETTER_MODE": "publish", **TIMEOUTS}
        with patch.dict(os.environ, base, clear=True):
            app = broker.build_app("kolovibe.events", "kolovibe-events")
        self.assertEqual((app.conf.broker_connection_timeout, app.conf.kolovibe_publish_timeout,
                          app.conf.kolovibe_confirm_timeout), (2.0, 3.0, 4.0))
        for name in TIMEOUTS:
            for value in ("", "0", "-1", "0.5", "nan", "inf", "not-a-number"):
                with self.subTest(name=name, value=value), patch.dict(os.environ, {**base, name: value}, clear=True):
                    with self.assertRaisesRegex(RuntimeError, name):
                        broker.build_app("kolovibe.events", "kolovibe-events")
            with self.subTest(name=name, value="missing"), patch.dict(
                    os.environ, {key: value for key, value in base.items() if key != name}, clear=True):
                with self.assertRaisesRegex(RuntimeError, name):
                    broker.build_app("kolovibe.events", "kolovibe-events")
