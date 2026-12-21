"""E-09 (owner decision of 21 December 2026, "Add erasure-only workers"): Finance's deployed worker mode.

Outside local development the domain worker starts only with the `privacy_erasure` capability, and then accepts only
Identity's privacy erasure and export requests. Revenue and allocation-basis facts are refused at verification, which
is terminal (dead-lettered at once, never retried or applied). The payment-fact publisher stays local-only.
"""
import importlib.util
import json
import os
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

from django.db import connection
from django.test import SimpleTestCase

from service import broker, event_signing, events
from service.models import RevenueRecord

from .signing import SignedEvents, keypair
from .support import LedgerTestCase

SERVICES = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SERVICES))  # staging_runtime, as in the deployed image
URL = "amqps://kolovibe_finance:p@kolovibe-rabbitmq:5671/%2Fkolovibe"
TIMEOUTS = {"KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS": "2", "KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS": "3",
            "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS": "4"}
ERASURE = "kolovibe.identity.privacy.erasure_requested.v1"


def deployed(environment="production", capabilities="privacy_erasure"):
    values = {"KOLOVIBE_ENV": environment, "KOLOVIBE_STAGING_CAPABILITIES": capabilities, **TIMEOUTS}
    return patch.dict(os.environ, values)


def load_deployed_worker():
    """A fresh copy of service/domain_worker.py built as production builds it (the local copy stays untouched)."""
    path = SERVICES / "finance/service/domain_worker.py"
    with deployed(), patch.dict(os.environ, {"KOLOVIBE_RABBITMQ_URL": ""}), \
            patch("staging_runtime.broker_url", return_value=URL), \
            patch("staging_runtime.broker_ca", return_value="/run/secrets/rabbitmq_ca"):
        spec = importlib.util.spec_from_file_location("service._deployed_domain_worker", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class DeployedStartTests(SimpleTestCase):
    def test_the_worker_starts_outside_local_only_with_the_privacy_capability(self):
        for environment in ("staging", "production"):
            for caps in ("", "business", "points"):
                with self.subTest(environment, caps=caps), deployed(environment, caps), \
                        self.assertRaisesRegex(RuntimeError, "privacy_erasure"):
                    broker.build_app(queue="kolovibe.finance", privacy=True)
        with deployed("unknown"), self.assertRaises(RuntimeError):
            broker.build_app(queue="kolovibe.finance", privacy=True)
        with deployed(), patch("staging_runtime.broker_url", return_value=URL), \
                patch("staging_runtime.broker_ca", return_value="/run/secrets/rabbitmq_ca"):
            app = broker.build_app(queue="kolovibe.finance", privacy=True)
        self.assertTrue(app.conf.kolovibe_privacy_only)
        self.assertEqual(app.conf.broker_url, URL)
        self.assertEqual(app.conf.broker_use_ssl["ca_certs"], "/run/secrets/rabbitmq_ca")
        self.assertEqual(app.conf.task_default_queue, "kolovibe.finance")

    def test_the_payment_fact_publisher_stays_local_only_even_with_the_capability(self):
        for environment in ("staging", "production"):
            with self.subTest(environment), deployed(environment), self.assertRaisesRegex(RuntimeError, "blocked"):
                broker.build_app()

    def test_the_broker_uri_never_comes_from_the_environment_when_deployed(self):
        with deployed(), patch.dict(os.environ, {"KOLOVIBE_RABBITMQ_URL": URL}), self.assertRaises(RuntimeError):
            broker.build_app(queue="kolovibe.finance", privacy=True)

    def test_local_development_keeps_the_full_worker(self):
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "local", "KOLOVIBE_RABBITMQ_URL": URL, **TIMEOUTS}):
            self.assertFalse(broker.build_app(queue="kolovibe.finance", privacy=True).conf.kolovibe_privacy_only)


class DeployedWorkerTests(SignedEvents, LedgerTestCase):
    def setUp(self):
        super().setUp()
        self.keys["identity"] = keypair("identity-test")
        trust = {name: {key["key_id"]: public} for name, (key, public) in self.keys.items()}
        patcher = patch.dict(os.environ, {"KOLOVIBE_EVENT_TRUST": json.dumps(trust)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.worker = load_deployed_worker()

    def outbox(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT event_type FROM event_outbox")
            return [row[0] for row in cursor.fetchall()]

    def test_only_identity_privacy_requests_are_accepted(self):
        self.assertTrue(self.worker.PRIVACY_ONLY)
        self.assertEqual(set(self.worker.ACCEPTED), {ERASURE, "kolovibe.identity.privacy.export_requested.v1"})
        data = {"request_id": str(uuid.uuid4()), "account_id": str(uuid.uuid4()), "service": "finance"}
        self.assertTrue(self.worker.receive_event.run(*self.message(ERASURE, data, producer="identity")))
        self.assertEqual(self.outbox(), [events.ERASURE_CONFIRMED])

    def test_revenue_and_allocation_facts_are_refused_as_terminal_and_never_applied(self):
        from service.delivery_policy import transient_errors

        for message in (self.invoice("2.50"), self.snapshot_event(uuid.uuid4(), "2026-10", "ab" * 32)):
            with self.subTest(message[1]), self.assertRaises(event_signing.UnverifiedEvent) as refused:
                self.worker.receive_event.run(*message)
            # Terminal: the delivery policy dead-letters it at once instead of retrying or acknowledging it as handled.
            self.assertNotIsInstance(refused.exception, transient_errors())
        self.assertEqual(RevenueRecord.objects.count(), 0)
        self.assertEqual(self.outbox(), [])

    def test_a_privacy_request_from_another_producer_is_still_refused(self):
        data = {"request_id": str(uuid.uuid4()), "account_id": str(uuid.uuid4()), "service": "finance"}
        with self.assertRaises(event_signing.UnverifiedEvent):
            self.worker.receive_event.run(*self.message(ERASURE, data, producer="advertising"))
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
        self.assertEqual(build.call_args_list, [call(privacy=True)])
        self.assertEqual(dispatch.call_args_list, [call(app)] * 3)
        self.assertIn("Dispatched 2 finance privacy replies", out.getvalue())
        for limit in ("0", "1001"):
            with self.subTest(limit), self.assertRaises(CommandError):
                call_command("dispatch_privacy_replies", "--limit", limit)
