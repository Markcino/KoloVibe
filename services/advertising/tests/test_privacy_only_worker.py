"""E-09 (owner decision of 21 December 2026, "Add erasure-only workers"): Advertising's deployed worker mode.

Outside local development the worker starts only with the `privacy_erasure` capability. It accepts only Identity's
privacy erasure and export requests; anything else (an invoice fact, for example) is refused at verification, which
is terminal (dead-lettered at once, never retried or applied).
"""
import importlib.util
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.test import SimpleTestCase, TestCase

from service import broker, event_signing, events

from .test_privacy import keypair

SERVICES = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SERVICES))  # staging_runtime, as in the deployed image
URL = "amqps://kolovibe_advertising:p@kolovibe-rabbitmq:5671/%2Fkolovibe"
TIMEOUTS = {"KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS": "2", "KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS": "3",
            "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS": "4"}
ERASURE = "kolovibe.identity.privacy.erasure_requested.v1"
INVOICE = "kolovibe.advertising.invoice.issued.v1"


def deployed(environment="production", capabilities="privacy_erasure"):
    return patch.dict(os.environ, {"KOLOVIBE_ENV": environment, "KOLOVIBE_STAGING_CAPABILITIES": capabilities,
                                   "KOLOVIBE_RABBITMQ_URL": "", **TIMEOUTS})


def secret_files():
    return (patch("staging_runtime.broker_url", return_value=URL),
            patch("staging_runtime.broker_ca", return_value="/run/secrets/rabbitmq_ca"))


def load_deployed_worker():
    """A fresh copy of service/domain_worker.py built as production builds it (the local copy stays untouched)."""
    url, ca = secret_files()
    with deployed(), url, ca:
        spec = importlib.util.spec_from_file_location("service._deployed_domain_worker",
                                                      SERVICES / "advertising/service/domain_worker.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


class DeployedStartTests(SimpleTestCase):
    def test_the_worker_starts_outside_local_only_with_the_privacy_capability(self):
        for environment in ("staging", "production"):
            for caps in ("", "business"):
                with self.subTest(environment, caps=caps), deployed(environment, caps), \
                        self.assertRaisesRegex(RuntimeError, "privacy_erasure"):
                    broker.build_app("kolovibe.advertising", "kolovibe-advertising")
        with deployed("unknown"), self.assertRaises(RuntimeError):
            broker.build_app("kolovibe.advertising", "kolovibe-advertising")
        url, ca = secret_files()
        with deployed(), url, ca:
            app = broker.build_app("kolovibe.advertising", "kolovibe-advertising")
        self.assertTrue(app.conf.kolovibe_privacy_only)
        self.assertEqual((app.conf.broker_url, app.conf.broker_use_ssl["ca_certs"]), (URL, "/run/secrets/rabbitmq_ca"))

    def test_the_broker_uri_never_comes_from_the_environment_when_deployed(self):
        with deployed(), patch.dict(os.environ, {"KOLOVIBE_RABBITMQ_URL": URL}), self.assertRaises(RuntimeError):
            broker.build_app("kolovibe.advertising", "kolovibe-advertising")


class DeployedWorkerTests(TestCase):
    def setUp(self):
        self.signing, trust = keypair()
        patcher = patch.dict(os.environ, {"KOLOVIBE_ENV": "local", "KOLOVIBE_EVENT_TRUST": json.dumps(trust),
                                          "KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(self.signing)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.worker = load_deployed_worker()

    def message(self, kind, data, producer="identity"):
        envelope = event_signing.domain_envelope(uuid4(), kind, producer=producer, aggregate_id=uuid4(),
                                                 aggregate_version=1, data=data)
        return event_signing.domain_wire_args(envelope, audience="advertising")

    def outbox(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT event_type FROM event_outbox")
            return [row[0] for row in cursor.fetchall()]

    def test_only_identity_privacy_requests_are_accepted(self):
        data = {"request_id": str(uuid4()), "account_id": str(uuid4()), "service": "advertising"}
        self.assertTrue(self.worker.receive_event.run(*self.message(ERASURE, data)))
        self.assertEqual(self.outbox(), [events.ERASURE_CONFIRMED])

    def test_any_other_event_is_refused_as_terminal(self):
        from service.delivery_policy import transient_errors

        for args in (self.message(INVOICE, {"invoice_id": str(uuid4())}, producer="advertising"),
                     self.message(ERASURE, {"request_id": str(uuid4()), "account_id": str(uuid4()),
                                            "service": "advertising"}, producer="advertising")):
            with self.subTest(args[1]), self.assertRaises(event_signing.UnverifiedEvent) as refused:
                self.worker.receive_event.run(*args)
            self.assertNotIsInstance(refused.exception, transient_errors())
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
        self.assertEqual(build.call_args_list, [call("kolovibe.advertising", "kolovibe-advertising")])
        self.assertEqual(dispatch.call_args_list, [call(app)] * 3)
        self.assertIn("Dispatched 2 advertising privacy replies", out.getvalue())
        for limit in ("0", "1001"):
            with self.subTest(limit), self.assertRaises(CommandError):
                call_command("dispatch_privacy_replies", "--limit", limit)
