"""E-09 (owner decision of 21 December 2026, "Add erasure-only workers"): Events' deployed worker mode.

Outside local development the domain worker starts only with the `privacy_erasure` capability, and then accepts only
Identity's privacy erasure and export requests. Finance payment and refund facts are refused at verification, which is
terminal (dead-lettered at once, never retried or applied), so no ticket or order changes.
"""
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.test import SimpleTestCase

from service import broker, event_signing, events
from service.models import FinanceFact, Order, Ticket

from .test_finance_facts import FAILED, FINANCE_KEY, TRUST, FactTestCase

SERVICES = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SERVICES))  # staging_runtime, as in the deployed image
URL = "amqps://kolovibe_events:p@kolovibe-rabbitmq:5671/%2Fkolovibe"
TIMEOUTS = {"KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS": "2", "KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS": "3",
            "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS": "4"}
ERASURE = "kolovibe.identity.privacy.erasure_requested.v1"
EXPORT = "kolovibe.identity.privacy.export_requested.v1"
# Identity signs with the test Finance key pair here; the trust file names it for Identity only in this worker.
IDENTITY_TRUST = {"identity": TRUST["finance"]}


def deployed(environment="production", capabilities="privacy_erasure", **extra):
    return patch.dict(os.environ, {"KOLOVIBE_ENV": environment, "KOLOVIBE_STAGING_CAPABILITIES": capabilities,
                                   "KOLOVIBE_RABBITMQ_URL": "", **TIMEOUTS, **extra})


def secret_files():
    return (patch("staging_runtime.broker_url", return_value=URL),
            patch("staging_runtime.broker_ca", return_value="/run/secrets/rabbitmq_ca"))


def load_deployed_worker(trust=IDENTITY_TRUST):
    path = SERVICES / "events/service/domain_worker.py"
    url, ca = secret_files()
    with tempfile.TemporaryDirectory() as directory:
        trust_file = Path(directory) / "event_trust"
        trust_file.write_text(json.dumps(trust))
        with deployed(KOLOVIBE_EVENT_TRUST_FILE=str(trust_file)), url, ca:
            return _execute(path)


def _execute(path):
    """A fresh copy of service/domain_worker.py built as production builds it (the local copy stays untouched)."""
    spec = importlib.util.spec_from_file_location("service._deployed_domain_worker", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DeployedStartTests(SimpleTestCase):
    def test_the_worker_starts_outside_local_only_with_the_privacy_capability(self):
        for environment in ("staging", "production"):
            for caps in ("", "business"):
                with self.subTest(environment, caps=caps), deployed(environment, caps), \
                        self.assertRaisesRegex(RuntimeError, "privacy_erasure"):
                    broker.build_app("kolovibe.events", "kolovibe-events")
        url, ca = secret_files()
        # The publish dead-letter mode is required only by the full local worker (payment fact replay receipts).
        with deployed(KOLOVIBE_DEAD_LETTER_MODE="log"), url, ca:
            app = broker.build_app("kolovibe.events", "kolovibe-events")
        self.assertTrue(app.conf.kolovibe_privacy_only)
        self.assertEqual((app.conf.broker_url, app.conf.broker_use_ssl["ca_certs"]), (URL, "/run/secrets/rabbitmq_ca"))
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "local", "KOLOVIBE_RABBITMQ_URL": URL,
                                     "KOLOVIBE_DEAD_LETTER_MODE": "log", **TIMEOUTS}), \
                self.assertRaisesRegex(RuntimeError, "DEAD_LETTER_MODE=publish"):
            broker.build_app("kolovibe.events", "kolovibe-events")

    def test_the_deployed_worker_needs_a_trusted_identity_key_but_no_finance_key(self):
        with self.assertRaisesRegex(RuntimeError, "identity"):
            load_deployed_worker(trust={"finance": TRUST["finance"]})
        self.assertEqual(set(load_deployed_worker().ACCEPTED), {ERASURE, EXPORT})


class DeployedWorkerTests(FactTestCase):
    def setUp(self):
        super().setUp()
        patcher = patch.dict(os.environ, {"KOLOVIBE_EVENT_TRUST": json.dumps({**TRUST, **IDENTITY_TRUST})})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.worker = load_deployed_worker()

    def outbox(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT event_type FROM event_outbox")
            return [row[0] for row in cursor.fetchall()]

    def request(self, kind=ERASURE, producer="identity"):
        data = {"request_id": str(uuid4()), "account_id": str(uuid4()), "service": "events"}
        envelope = event_signing.domain_envelope(uuid4(), kind, producer=producer, aggregate_id=data["request_id"],
                                                 aggregate_version=1, data=data)
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(FINANCE_KEY)}):
            return event_signing.domain_wire_args(envelope, audience="events")

    def test_only_identity_privacy_requests_are_accepted(self):
        self.assertTrue(self.worker.PRIVACY_ONLY)
        self.assertTrue(self.worker.receive_event.run(*self.request()))
        self.assertEqual(self.outbox(), [events.ERASURE_CONFIRMED])

    def test_payment_and_refund_facts_are_refused_as_terminal_and_never_applied(self):
        from service.delivery_policy import transient_errors

        order = self.ordered()
        state = Order.objects.get(pk=order["id"]).state
        for args in (self.fact(order), self.fact(order, FAILED)):
            with self.subTest(args[1]), self.assertRaises(event_signing.UnverifiedEvent) as refused:
                self.worker.receive_event.run(*args)
            self.assertNotIsInstance(refused.exception, transient_errors())
        self.assertEqual((Ticket.objects.count(), FinanceFact.objects.count()), (0, 0))
        self.assertEqual(Order.objects.get(pk=order["id"]).state, state)
        self.assertEqual(self.outbox(), [])

    def test_a_privacy_request_from_another_producer_is_refused(self):
        with self.assertRaises(event_signing.UnverifiedEvent):
            self.worker.receive_event.run(*self.request(producer="finance"))
        self.assertEqual(self.outbox(), [])


class PrivacyReplyDispatchCommandTests(SimpleTestCase):
    def test_the_dispatcher_sends_only_through_the_privacy_reply_path_within_its_limit(self):
        from io import StringIO
        from unittest.mock import call

        from django.core.management import CommandError, call_command

        app = object()
        with patch("service.broker.build_app", return_value=app) as build, \
                patch("service.management.commands.dispatch_privacy_replies.dispatch_one",
                      side_effect=[True, True, False]) as dispatch:
            out = StringIO()
            call_command("dispatch_privacy_replies", "--limit", "5", stdout=out)
        self.assertEqual(build.call_args_list, [call("kolovibe.events", "kolovibe-events")])
        self.assertEqual(dispatch.call_args_list, [call(app)] * 3)
        self.assertIn("Dispatched 2 events privacy replies", out.getvalue())
        for limit in ("0", "1001"):
            with self.subTest(limit), self.assertRaises(CommandError):
                call_command("dispatch_privacy_replies", "--limit", limit)
