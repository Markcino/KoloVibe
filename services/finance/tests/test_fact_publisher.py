"""Issue 383: Finance's transactional outbox for payment facts and its signed publisher to Events.

The keys here are generated per test run; the chart, template and fee policy are test data (test_payments.py).
"""
import io
import json
import os
import uuid
from contextlib import nullcontext
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml
from django.core.management import CommandError, call_command
from django.db import IntegrityError
from django.test import RequestFactory, SimpleTestCase
from django.utils import timezone
from jsonschema import Draft202012Validator, FormatChecker
from service import broker, event_signing, fact_publisher, payments, posting, producer_replay
from service.models import Journal, Payment, PaymentFact

from .signing import keypair
from .test_payments import PaymentTestCase

ROOT = Path(__file__).resolve().parents[3]
EVENTS_RULES = {fact_publisher.SUCCEEDED: frozenset({"finance"}), fact_publisher.FAILED: frozenset({"finance"})}
TIMEOUTS = {"KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS": "2",
            "KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS": "3",
            "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS": "4"}


class Recorder:
    """Stands in for the Celery app: records what would be published, or fails like an unreachable broker."""

    def __init__(self, error=None):
        self.sent, self.error = [], error
        self.conf = SimpleNamespace(kolovibe_publish_timeout=3.0, kolovibe_confirm_timeout=4.0)

    def connection_for_write(self):
        return nullcontext(None)

    def send_task(self, name, **options):
        if self.error is not None:
            raise self.error
        self.sent.append((name, options))


class PublisherTestCase(PaymentTestCase):
    def setUp(self):
        super().setUp()
        self.key, public = keypair("finance-test-1")
        self.rogue, rogue_public = keypair("finance-rogue-1")
        environment = patch.dict(os.environ, {
            "KOLOVIBE_ENV": "local", "KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(self.key),
            "KOLOVIBE_EVENT_TRUST": json.dumps({"finance": {"finance-test-1": public}})})
        environment.start()
        self.addCleanup(environment.stop)
        producer_patch = patch("kombu.Producer")
        self.producer = producer_patch.start()
        self.addCleanup(producer_patch.stop)
        for name in ("KOLOVIBE_EVENT_SIGNING_KEY_FILE", "KOLOVIBE_EVENT_TRUST_FILE"):
            os.environ.pop(name, None)

    def settled(self, outcome="succeeded", **kwargs):
        return payments.settle(self.created().id, outcome, **kwargs)

    def verify(self, args, audience="events"):
        return event_signing.verify_domain(*args, audience=audience, producers=EVENTS_RULES)


class PublishTests(PublisherTestCase):
    def test_a_committed_success_is_sent_signed_to_the_events_queue_once(self):
        payment = self.settled()
        fact = PaymentFact.objects.get()
        app = Recorder()
        self.assertEqual(fact_publisher.dispatch(app), 1)
        self.assertEqual(fact_publisher.dispatch(app), 0)  # published rows are not sent again
        [(name, options)] = app.sent
        self.assertEqual(name, "kolovibe.events.domain_event.v1")
        self.assertEqual((options["exchange"], options["routing_key"], options["task_id"], options["delivery_mode"]),
                         ("kolovibe.events", "kolovibe.events", str(fact.id), 2))
        self.assertTrue(options["mandatory"])
        self.assertEqual((options["timeout"], options["confirm_timeout"]), (3.0, 4.0))
        self.assertIs(options["producer"], self.producer.return_value)
        self.assertIs(self.producer.call_args.kwargs["on_return"], fact_publisher._reject_returned_message)
        self.assertTrue(options["queue"].no_declare and options["queue"].exchange.no_declare)  # write-only grant
        args = options["args"]
        self.assertEqual(self.verify(args), "finance")
        envelope = args[2]
        self.assertEqual((envelope["event_id"], envelope["type"], envelope["producer"]),
                         (str(fact.id), payments.SUCCEEDED, "finance"))
        self.assertEqual((envelope["aggregate_id"], envelope["aggregate_version"]), (str(payment.id), 2))
        self.assertEqual((envelope["data"], envelope["payload_hash"]), (fact.data, fact.payload_hash))
        self.assertEqual(envelope["data"]["journal_id"], str(payment.journal_id))
        schema = yaml.safe_load((ROOT / "packages/contracts/events/catalogue.yaml").read_text())["schemas"]
        Draft202012Validator(schema["kolovibe_finance_payment_succeeded_v1"],
                             format_checker=FormatChecker()).validate(envelope)
        self.assertIsNotNone(PaymentFact.objects.get().published_at)

    def test_a_failure_fact_is_sent_and_matches_its_schema(self):
        self.settled("failed", reason_code="insufficient_funds")
        app = Recorder()
        fact_publisher.dispatch(app)
        args = app.sent[0][1]["args"]
        self.assertEqual(self.verify(args), "finance")
        self.assertEqual(args[2]["data"]["reason_code"], "insufficient_funds")
        schema = yaml.safe_load((ROOT / "packages/contracts/events/catalogue.yaml").read_text())["schemas"]
        Draft202012Validator(schema["kolovibe_finance_payment_failed_v1"],
                             format_checker=FormatChecker()).validate(args[2])

    def test_the_message_is_bound_to_events_and_to_finance(self):
        self.settled()
        app = Recorder()
        fact_publisher.dispatch(app)
        args = app.sent[0][1]["args"]
        with self.assertRaises(event_signing.UnverifiedEvent):
            self.verify(args, audience="identity")  # cannot be replayed to another consumer
        with self.assertRaises(event_signing.UnverifiedEvent):
            event_signing.verify_domain(*args, audience="events", producers={payments.SUCCEEDED: frozenset({"points"})})
        with self.assertRaises(event_signing.UnverifiedEvent):
            self.verify(args[:3] + [None])

    def test_a_resend_carries_the_same_event_id_and_body_so_events_dedupes_it(self):
        self.settled()
        first, second = Recorder(), Recorder()
        fact_publisher.dispatch(first)
        PaymentFact.objects.update(published_at=None)  # the confirm was lost before the commit
        fact_publisher.dispatch(second)
        a, b = first.sent[0][1]["args"], second.sent[0][1]["args"]
        self.assertEqual((a[0], a[1], a[2]), (b[0], b[1], b[2]))
        self.assertEqual(event_signing.body_digest(a[2]), event_signing.body_digest(b[2]))
        self.assertEqual(first.sent[0][1]["task_id"], second.sent[0][1]["task_id"])
        self.assertEqual(self.verify(b), "finance")

    def test_facts_go_out_oldest_first(self):
        first = self.settled()
        self.order, self.digest = uuid.uuid4(), "cd" * 32
        self.snapshot.update(id=str(self.order), order_id=str(self.order), digest=self.digest)
        second = payments.settle(self.created().id, "failed", now=timezone.now() + timedelta(seconds=1))
        app = Recorder()
        self.assertEqual(fact_publisher.dispatch(app), 2)
        self.assertEqual([options["args"][2]["aggregate_id"] for _, options in app.sent],
                         [str(first.id), str(second.id)])


class ProducerReplayTests(PublisherTestCase):
    def replay_request(self, command, *, caller="gateway", changes=None):
        body = {
            "replay_id": str(uuid.uuid4()),
            "actor_id": str(uuid.uuid4()),
            "role": "administrator",
            "mfa_verified": True,
            "step_up": {},
            "command": command,
        }
        digest = producer_replay.action_digest(command)
        body["action_digest"] = digest
        body["step_up"] = {
            "account_id": body["actor_id"], "purpose": "finance.event_replay",
            "resource_id": command["event_id"], "action_digest": digest,
        }
        body.update(changes or {})
        request = RequestFactory().post(
            "/internal/event-replay", json.dumps(body), content_type="application/json",
        )
        request.service_caller = caller
        return request

    def command_for(self, fact):
        envelope = fact_publisher.envelope(fact)
        command = {
            "record_version": 2, "producer": "finance", "consumer": "events",
            "route": fact_publisher.TASK, "event_id": str(fact.id), "event_type": fact.type,
            "event_version": 1, "envelope_digest": event_signing.body_digest(envelope),
            "reason_code": "incident_recovery", "change_ticket": "INC-311",
        }
        command["dead_letter_record"] = {
            "record_version": 2, "service": "events", "route": command["route"],
            "event_id": command["event_id"], "event_type": command["event_type"],
            "producer": "finance", "event_version": 1,
            "envelope_digest": command["envelope_digest"], "attempts": 10,
            "failure_class": "transient-exhausted", "error_type": "TransientError",
            "dead_lettered_at": "2026-12-05T00:00:00+00:00",
        }
        return command

    def test_exact_fact_is_revalidated_and_sent_through_the_normal_confirmed_publisher(self):
        from django.test import override_settings

        self.settled()
        fact = PaymentFact.objects.get()
        command = self.command_for(fact)
        app = Recorder()
        with override_settings(ENVIRONMENT="local"), patch.dict(
            os.environ, {"KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED": "1"},
        ), patch("service.producer_replay._broker_app", return_value=app):
            response = producer_replay.replay(self.replay_request(command))
        self.assertEqual(response.status_code, 202)
        answer = json.loads(response.content)
        self.assertEqual(answer["event_id"], str(fact.id))
        self.assertEqual(answer["envelope_digest"], command["envelope_digest"])
        self.assertEqual(len(app.sent), 1)
        _, options = app.sent[0]
        self.assertEqual(options["task_id"], str(fact.id))
        self.assertEqual(event_signing.body_digest(options["args"][2]), command["envelope_digest"])
        self.assertIsNotNone(PaymentFact.objects.get(pk=fact.pk).published_at)

    def test_repeated_replay_keeps_task_and_digest_stable_for_events_inbox_deduplication(self):
        from django.test import override_settings

        self.settled()
        fact = PaymentFact.objects.get()
        command = self.command_for(fact)
        app = Recorder()
        with override_settings(ENVIRONMENT="local"), patch.dict(
            os.environ, {"KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED": "1"},
        ), patch("service.producer_replay._broker_app", return_value=app):
            first = producer_replay.replay(self.replay_request(command))
            second = producer_replay.replay(self.replay_request(command))
        self.assertEqual((first.status_code, second.status_code), (202, 202))
        self.assertEqual(len(app.sent), 2)
        first_options, second_options = [options for _, options in app.sent]
        self.assertEqual(first_options["task_id"], second_options["task_id"])
        self.assertEqual(first_options["args"][:3], second_options["args"][:3])

    def test_changed_digest_or_stale_payment_version_refuses_without_publication(self):
        from django.test import override_settings

        self.settled()
        fact = PaymentFact.objects.get()
        command = self.command_for(fact)
        command["envelope_digest"] = "0" * 64
        command["dead_letter_record"]["envelope_digest"] = "0" * 64
        app = Recorder()
        with override_settings(ENVIRONMENT="local"), patch.dict(
            os.environ, {"KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED": "1"},
        ), patch("service.producer_replay._broker_app", return_value=app):
            response = producer_replay.replay(self.replay_request(command))
            self.assertEqual(response.status_code, 409)
            self.assertEqual(app.sent, [])
            command = self.command_for(fact)
            Payment.objects.filter(pk=fact.payment_id).update(version=fact.aggregate_version + 1)
            response = producer_replay.replay(self.replay_request(command))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(app.sent, [])

    def test_missing_authoritative_fact_evidence_refuses_without_publication(self):
        from django.test import override_settings

        self.settled()
        fact = PaymentFact.objects.get()
        command = self.command_for(fact)
        PaymentFact.objects.filter(pk=fact.pk).delete()
        app = Recorder()
        with override_settings(ENVIRONMENT="local"), patch.dict(
            os.environ, {"KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED": "1"},
        ), patch("service.producer_replay._broker_app", return_value=app):
            response = producer_replay.replay(self.replay_request(command))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(app.sent, [])

    def test_incomplete_cross_service_and_raw_payload_locators_are_rejected(self):
        from django.test import override_settings

        self.settled()
        fact = PaymentFact.objects.get()
        command = self.command_for(fact)
        cases = {
            "missing_envelope_digest": lambda locator: locator.pop("envelope_digest"),
            "missing_dead_letter_evidence": lambda locator: locator.pop("dead_letter_record"),
            "cross_producer": lambda locator: locator.update(producer="engagement"),
            "cross_consumer": lambda locator: locator.update(consumer="identity"),
            "raw_payload": lambda locator: locator.update(payload={"payment": "must not be accepted"}),
        }
        with override_settings(ENVIRONMENT="local"), patch.dict(
            os.environ, {"KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED": "1"},
        ):
            for name, mutate in cases.items():
                with self.subTest(case=name):
                    locator = dict(command)
                    mutate(locator)
                    app = Recorder()
                    with patch("service.producer_replay._broker_app", return_value=app):
                        response = producer_replay.replay(self.replay_request(locator))
                    self.assertEqual(response.status_code, 400)
                    self.assertEqual(app.sent, [])

    def test_legacy_record_invalid_reason_non_gateway_and_disabled_capability_fail_closed(self):
        from django.test import override_settings

        self.settled()
        fact = PaymentFact.objects.get()
        command = self.command_for(fact)
        with override_settings(ENVIRONMENT="local"), patch.dict(
            os.environ, {"KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED": "1"},
        ):
            legacy = dict(command, record_version=1)
            self.assertEqual(producer_replay.replay(self.replay_request(legacy)).status_code, 400)
            bad_reason = dict(command, reason_code="reason with spaces")
            self.assertEqual(producer_replay.replay(self.replay_request(bad_reason)).status_code, 400)
            self.assertEqual(producer_replay.replay(self.replay_request(command, caller="identity")).status_code, 403)
        with override_settings(ENVIRONMENT="local"), patch.dict(
            os.environ, {"KOLOVIBE_LOCAL_EVENT_REPLAY_ENABLED": ""},
        ):
            self.assertEqual(producer_replay.replay(self.replay_request(command)).status_code, 403)


class AtomicityTests(PublisherTestCase):
    def test_the_fact_and_the_outcome_commit_together_or_not_at_all(self):
        payment = self.created()
        with patch("service.payments.PaymentFact.objects.create", side_effect=IntegrityError("fact refused")):
            with self.assertRaises(IntegrityError):
                payments.settle(payment.id, "succeeded")
        payment.refresh_from_db()
        self.assertEqual((payment.state, payment.version, payment.journal_id), ("created", 1, None))
        self.assertEqual((Journal.objects.count(), PaymentFact.objects.count()), (0, 0))
        with patch.object(posting, "post_template", side_effect=IntegrityError("posting refused")):
            with self.assertRaises(IntegrityError):
                payments.settle(payment.id, "succeeded")
        self.assertEqual((Payment.objects.get().state, PaymentFact.objects.count()), ("created", 0))
        payments.settle(payment.id, "succeeded")
        self.assertEqual((Journal.objects.count(), PaymentFact.objects.count()), (1, 1))

    def test_a_broker_failure_leaves_the_fact_unpublished_for_the_next_run(self):
        self.settled()
        with self.assertRaises(ConnectionError):
            fact_publisher.dispatch(Recorder(error=ConnectionError("broker down")))
        self.assertIsNone(PaymentFact.objects.get().published_at)
        app = Recorder()
        self.assertEqual(fact_publisher.dispatch(app), 1)
        self.assertIsNotNone(PaymentFact.objects.get().published_at)

    def test_returned_unroutable_fact_remains_unpublished(self):
        self.settled()
        producer = self.producer

        class Returned(Recorder):
            def send_task(self, name, **options):
                producer.call_args.kwargs["on_return"](
                    RuntimeError("unroutable"), options["exchange"], options["routing_key"], None)

        with self.assertRaises(fact_publisher.UnpublishableFact):
            fact_publisher.dispatch(Returned())
        self.assertIsNone(PaymentFact.objects.get().published_at)

    def test_without_a_signing_key_nothing_is_sent_or_marked(self):
        self.settled()
        app = Recorder()
        with patch.dict(os.environ, {"KOLOVIBE_EVENT_SIGNING_KEY": ""}):
            with self.assertRaises(RuntimeError):
                fact_publisher.dispatch(app)
        self.assertEqual((app.sent, PaymentFact.objects.get().published_at), ([], None))

    def test_a_fact_that_disagrees_with_itself_is_never_sent(self):
        payment = self.settled()
        fact = PaymentFact.objects.get()
        cases = [{"data": {**fact.data, "money": {"amount": "1.00", "currency": "USD"}}},
                 {"data": {**fact.data, "payment_id": str(uuid.uuid4())}},
                 {"type": "kolovibe.finance.refund.settled.v1"}]
        for change in cases:
            PaymentFact.objects.filter(pk=fact.pk).update(**change)
            app = Recorder()
            with self.subTest(change=change):
                if "type" in change:
                    self.assertEqual(fact_publisher.dispatch(app), 0)  # not a route this publisher serves
                else:
                    with self.assertRaises(fact_publisher.UnpublishableFact):
                        fact_publisher.dispatch(app)
                self.assertEqual(app.sent, [])
                self.assertIsNone(PaymentFact.objects.get().published_at)
            PaymentFact.objects.filter(pk=fact.pk).update(type=fact.type, data=fact.data)
        self.assertEqual(payment.state, "succeeded")

    def test_the_command_dispatches_a_bounded_batch(self):
        self.settled()
        app = Recorder()
        with patch("service.broker.build_app", return_value=app):
            out = io.StringIO()
            call_command("dispatch_payment_facts", "--limit", "5", stdout=out)
        self.assertEqual((out.getvalue().strip(), len(app.sent)), ("Dispatched 1 payment and refund facts", 1))
        for bad in ("0", "1001"):
            with self.assertRaises(CommandError):
                call_command("dispatch_payment_facts", "--limit", bad)
        PaymentFact.objects.update(published_at=None, data={})
        with patch("service.broker.build_app", return_value=Recorder()), self.assertRaises(CommandError):
            call_command("dispatch_payment_facts")


class BrokerConfigurationTests(SimpleTestCase):
    def test_only_an_authenticated_tls_url_and_only_locally(self):
        for url in ("amqp://u:p@host:5672/kv", "amqps://host:5671/kv", "amqps://u:p@host:5672/kv",
                    "amqps://u:p@host/kv?x=1", ""):
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                broker.validate_broker_url(url)
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "staging", "KOLOVIBE_RABBITMQ_URL": "amqps://u:p@h:5671/kv"}):
            with self.assertRaises(RuntimeError):
                broker.build_app()
        with patch.dict(os.environ, {"KOLOVIBE_ENV": "local", "KOLOVIBE_RABBITMQ_URL": "amqps://u:p@h:5671/kv",
                                     **TIMEOUTS}):
            app = broker.build_app()
        self.assertTrue(app.conf.broker_transport_options["confirm_publish"])
        self.assertEqual(app.conf.accept_content, ["json"])
        self.assertEqual((app.conf.broker_connection_timeout, app.conf.kolovibe_publish_timeout,
                          app.conf.kolovibe_confirm_timeout), (2.0, 3.0, 4.0))

    def test_missing_or_invalid_timeout_fails_closed(self):
        base = {"KOLOVIBE_ENV": "local", "KOLOVIBE_RABBITMQ_URL": "amqps://u:p@h:5671/kv", **TIMEOUTS}
        for name in TIMEOUTS:
            for value in ("", "0", "-1", "0.5", "nan", "inf", "not-a-number"):
                with self.subTest(name=name, value=value), patch.dict(os.environ, {**base, name: value}, clear=True):
                    with self.assertRaisesRegex(RuntimeError, name):
                        broker.build_app()
            with self.subTest(name=name, value="missing"), patch.dict(
                    os.environ, {key: value for key, value in base.items() if key != name}, clear=True):
                with self.assertRaisesRegex(RuntimeError, name):
                    broker.build_app()
