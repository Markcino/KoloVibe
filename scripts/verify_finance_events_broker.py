"""Finance payment facts -> REAL RabbitMQ over TLS -> the real Events worker -> Events' inbox (issue 383).

On a private, disposable RabbitMQ (the harness of scripts/verify_event_pipeline_broker.py: TLS on 5671 only, a
throwaway CA) with the two PROPOSED least-privilege accounts from generate_r1_secrets.PROPOSED_FINANCE_EVENTS_*, the
real Finance publisher sends committed facts and the production worker entry point (staging_runtime.roles.run_celery)
runs Events' domain worker with a test-only solo pool. Each service uses its own disposable SQLite database
(scripts/finance_events_steps.py). This does not verify the production prefork pool or worker-process lifecycle.

What this proves:
  1. a committed Finance fact crosses the real broker, is verified and recorded once in Events' inbox;
  2. the same facts published again (a lost confirm) change nothing: the inbox dedupes them and the queue drains;
  3. an unsigned message, one signed with a key Events does not trust, and one from a trusted producer that is not
     allowed for the type are dead-lettered at once with ids only, and never reach the inbox;
  4. Finance can WRITE to the Events exchange and do nothing else; Events cannot reach another exchange or read its
     own dead-letter queue.
  5. an unroutable mandatory publish remains in the Finance outbox and succeeds after its binding is restored.

It does not prove the deployed broker, its definitions or its sizing; applying the grants needs the owner's approved
broker plan. Needs RabbitMQ and openssl, an unprivileged user and a free port 5671 (set KOLOVIBE_RABBITMQ_SBIN as for
verify_event_pipeline_broker.py):  python scripts/verify_finance_events_broker.py
"""
import base64
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(HERE / "ops")]

import generate_r1_secrets as gen  # noqa: E402
from verify_event_pipeline_broker import TLS_PORT, VHOST, Broker, eventually  # noqa: E402

STEPS = HERE / "finance_events_steps.py"
EVENTS, IDENTITY = "kolovibe.events", "kolovibe.identity"
DEAD_LETTER = EVENTS + ".deadletter"
TASK = "kolovibe.events.domain_event.v1"
FAILED = "kolovibe.finance.payment.failed.v1"
ACCOUNTS = gen.PROPOSED_FINANCE_EVENTS_BROKER_ACCOUNTS
GRANTS = gen.PROPOSED_FINANCE_EVENTS_BROKER_PERMISSIONS
TEST_MAX_LENGTH = 1000  # test-only bound: the staging length is an owner decision

_spec = importlib.util.spec_from_file_location("kv_signing_under_test", ROOT / "services/events/service/event_signing.py")
signing = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(signing)


def keypair(key_id):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private = Ed25519PrivateKey.generate()
    seed = private.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                 serialization.NoEncryption())
    public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {"key_id": key_id, "private_key": base64.b64encode(seed).decode()}, base64.b64encode(public).decode()


def child_environments(directory, broker, finance_key, trust):
    base = {
        "PATH": os.defpath,
        "HOME": str(directory),
        "TMPDIR": str(directory),
        "KOLOVIBE_ENV": "local",
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(48),
        "KOLOVIBE_BROKER_CONNECT_TIMEOUT_SECONDS": "10",
        "KOLOVIBE_BROKER_PUBLISH_TIMEOUT_SECONDS": "10",
        "KOLOVIBE_BROKER_CONFIRM_TIMEOUT_SECONDS": "10",
        "SSL_CERT_FILE": str(broker.ca),
        "PYTHONPATH": str(ROOT / "services"),
    }
    return {
        "finance": dict(base, KOLOVIBE_STEPS_DATABASE=str(Path(directory) / "finance.sqlite3"),
                        KOLOVIBE_RABBITMQ_URL=broker.url("finance"),
                        KOLOVIBE_EVENT_SIGNING_KEY=json.dumps(finance_key)),
        "events": dict(base, KOLOVIBE_STEPS_DATABASE=str(Path(directory) / "events.sqlite3"),
                       KOLOVIBE_RABBITMQ_URL=broker.url("events"),
                       KOLOVIBE_EVENT_TRUST=json.dumps(trust), KOLOVIBE_DEAD_LETTER_MODE="publish"),
    }


class FinanceEventsBroker(Broker):
    """The shared harness, provisioned with the Finance and Events accounts instead of the R1 three."""

    def __init__(self, base):
        super().__init__(base)
        self.passwords = {name: "p" + secrets.token_urlsafe(24) for name in ("admin", *ACCOUNTS)}

    def provision(self):
        from kombu import Exchange, Queue

        self.ctl("add_vhost", VHOST)
        self.ctl("add_user", "kv_admin", self.passwords["admin"])
        self.ctl("set_permissions", "-p", VHOST, "kv_admin", ".*", ".*", ".*")
        for service, user in ACCOUNTS.items():
            self.ctl("add_user", user, self.passwords[service])
            self.ctl("set_permissions", "-p", VHOST, user, *GRANTS[service])
        with self.connection("admin") as connection:
            channel = connection.default_channel
            for name in (EVENTS, IDENTITY):  # Identity's exists only so a refused publish is AccessRefused, not NotFound
                Queue(name, exchange=Exchange(name, type="direct", durable=True), routing_key=name,
                      durable=True)(channel).declare()
            # The operator-owned dead-letter topology (render_dead_letter_topology.py) for the Events queue.
            Queue(DEAD_LETTER, exchange=Exchange(EVENTS, type="direct", durable=True), routing_key=DEAD_LETTER,
                  durable=True, queue_arguments={"x-message-ttl": 14 * 86400 * 1000, "x-max-length": TEST_MAX_LENGTH,
                                                 "x-overflow": "reject-publish"})(channel).declare()

    def user(self, service):
        return "kv_admin" if service == "admin" else ACCOUNTS[service]

    def url(self, service):
        return (f"amqps://{self.user(service)}:{self.passwords[service]}@localhost:{TLS_PORT}/"
                + quote(VHOST, safe=""))


class FinanceEventsBrokerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = []
        try:
            cls.directory = tempfile.mkdtemp(prefix="kolovibe-fin-ev-")
            cls.stack.append(cls.cleanup_directory)
            cls.broker = FinanceEventsBroker(cls.directory)
            cls.stack.append(cls.broker.stop)
            cls.broker.start()
            cls.finance_key, finance_public = keypair("finance-test-1")
            cls.points_key, points_public = keypair("points-test-1")
            cls.rogue_key, _ = keypair("finance-test-1")  # same key id, a key Events does not trust
            trust = {"finance": {"finance-test-1": finance_public}, "points": {"points-test-1": points_public}}
            cls.env = child_environments(cls.directory, cls.broker, cls.finance_key, trust)
            for service in ("finance", "events"):
                cls.run_step(service, "migrate")
            cls.log = open(Path(cls.directory) / "events-worker.log", "wb")
            cls.worker = subprocess.Popen([sys.executable, str(STEPS), "events", "worker", "{}"], env=cls.env["events"],
                                          stdout=cls.log, stderr=subprocess.STDOUT)
            cls.stack.append(cls.stop_worker)
            eventually(lambda: cls.broker.consumers(EVENTS) >= 1 or cls.worker.poll() is not None, 60,
                       "The Events worker never registered a consumer")
            if cls.worker.poll() is not None:
                raise RuntimeError("Events worker exited: " + Path(cls.directory, "events-worker.log").read_text()[-800:])
        except BaseException as setup_error:
            try:
                cls.tearDownClass()
            except BaseException as cleanup_error:
                raise BaseExceptionGroup("Harness setup and cleanup failed", [setup_error, cleanup_error]) from None
            raise

    @classmethod
    def stop_worker(cls):
        try:
            if cls.worker.poll() is None:
                cls.worker.terminate()
                try:
                    cls.worker.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    cls.worker.kill()
                    cls.worker.wait(timeout=30)
        finally:
            cls.log.close()

    @classmethod
    def cleanup_directory(cls):
        worker = getattr(cls, "worker", None)
        broker = getattr(cls, "broker", None)
        if ((worker is not None and worker.poll() is None) or
                (broker is not None and broker.process is not None and broker.process.poll() is None)):
            raise RuntimeError(f"Disposable processes still running; preserving {cls.directory}")
        shutil.rmtree(cls.directory)

    @classmethod
    def tearDownClass(cls):
        failures = []
        while cls.stack:
            try:
                cls.stack.pop()()
            except Exception as error:
                failures.append(error)
        if failures:
            raise RuntimeError(f"Disposable harness cleanup failed ({len(failures)} errors)") from failures[0]

    @classmethod
    def run_step(cls, service, name, **arguments):
        result = subprocess.run([sys.executable, str(STEPS), service, name, json.dumps(arguments)],
                                env=cls.env[service], capture_output=True, text=True, timeout=180)
        if result.returncode != 0:
            raise AssertionError(f"{service} {name} failed: {result.stderr[-1500:]}")
        line = next(line for line in result.stdout.splitlines() if line.startswith("RESULT "))
        return json.loads(line[len("RESULT "):])

    def state(self):
        return self.run_step("events", "state")

    def drained(self):
        return eventually(lambda: self.broker.queue_state(EVENTS) == (0, 0), 45, "Events queue did not drain")

    def dead_letters(self):
        return self.broker.queue_state(DEAD_LETTER)[0]

    def publish_raw(self, args):
        """Publish one task message to the Events queue as an attacker with write access would (admin account)."""
        from celery import Celery
        from kombu import Exchange, Queue

        app = Celery("kv-probe", broker=self.broker.url("admin"))
        app.conf.update(broker_use_ssl={"ca_certs": str(self.broker.ca), "cert_reqs": ssl.CERT_REQUIRED},
                        task_serializer="json", broker_transport_options={"confirm_publish": True})
        queue = Queue(EVENTS, exchange=Exchange(EVENTS, type="direct", durable=True, no_declare=True),
                      routing_key=EVENTS, no_declare=True)
        app.send_task(TASK, args=args, queue=queue, exchange=EVENTS, routing_key=EVENTS, task_id=str(uuid.uuid4()))
        app.close()

    def attempt(self, service, action):
        try:
            with self.broker.connection(service) as connection:
                action(connection)
            return "allowed"
        except Exception as error:
            return type(error).__name__

    def test_1_a_committed_fact_crosses_the_real_broker_and_is_recorded_once(self):
        fact = self.run_step("finance", "failed_fact")
        sent = self.run_step("finance", "dispatch")
        self.assertEqual((sent["errors"], sent["sent"], sent["unpublished"]), ([], 1, 0))
        recorded = eventually(lambda: [f for f in self.state()["facts"] if f[0] == fact["fact_id"]], 45,
                              "the worker never recorded the fact")
        self.assertEqual(recorded, [[fact["fact_id"], FAILED, "unknown_order"]])  # Events has no such order here
        self.drained()

    def test_2_republishing_the_same_facts_changes_nothing(self):
        self.run_step("finance", "failed_fact")
        self.run_step("finance", "dispatch")
        self.drained()
        before = self.state()
        self.assertGreater(self.run_step("finance", "reset")["reset"], 0)
        again = self.run_step("finance", "dispatch")
        self.assertEqual(again["errors"], [])
        self.drained()
        self.assertEqual(self.state(), before)
        self.assertEqual(self.dead_letters(), 0)  # a duplicate is acknowledged, never quarantined

    def test_3_unsigned_untrusted_and_disallowed_messages_are_dead_lettered_and_never_recorded(self):
        before = self.state()
        payment = str(uuid.uuid4())
        envelope = signing.domain_envelope(uuid.uuid4(), FAILED, producer="finance", aggregate_id=payment,
                                           aggregate_version=2, data={"order_id": str(uuid.uuid4()),
                                                                      "payment_id": payment,
                                                                      "reason_code": "sandbox_declined"})
        points_envelope = {**envelope, "producer": "points"}
        messages = [[envelope["event_id"], FAILED, envelope, None]]  # unsigned
        for key, body in ((self.rogue_key, envelope), (self.points_key, points_envelope)):  # untrusted; not allowed
            with patch.dict(os.environ, {"KOLOVIBE_ENV": "local", "KOLOVIBE_EVENT_SIGNING_KEY": json.dumps(key)}):
                messages.append(signing.domain_wire_args(body, audience="events"))
        start = self.dead_letters()
        for args in messages:
            self.publish_raw(args)
        eventually(lambda: self.dead_letters() == start + len(messages), 45, "refusals were not dead-lettered")
        self.drained()
        self.assertEqual(self.state(), before)
        with self.broker.connection("admin") as connection:
            texts = []
            for _ in messages:
                message = connection.default_channel.basic_get(DEAD_LETTER, no_ack=False)
                texts.append(message.body.decode() if isinstance(message.body, bytes) else str(message.body))
                connection.default_channel.basic_reject(message.delivery_tag, requeue=True)
        for text in texts:
            record = json.loads(text)
            self.assertEqual((record["failure_class"], record["error_type"], record["attempts"]),
                             ("terminal", "UnverifiedEvent", 1))
            self.assertNotIn("sandbox_declined", text)  # ids and digest only, never the body
            self.assertNotIn(payment, text)

    def test_4_finance_can_only_write_to_the_events_exchange(self):
        from kombu import Exchange

        def publish(exchange, key):
            return lambda connection: connection.Producer().publish(
                {"probe": 1}, exchange=Exchange(exchange, no_declare=True) if exchange else "", routing_key=key,
                declare=[], retry=False)

        refused = {
            "consume the Events queue": self.attempt("finance", lambda c: c.default_channel.basic_get(EVENTS)),
            "declare a queue": self.attempt("finance", lambda c: c.default_channel.queue_declare("rogue.queue")),
            "publish to Identity": self.attempt("finance", publish(IDENTITY, IDENTITY)),
            "publish via the default exchange": self.attempt("finance", publish("", EVENTS)),
            "read the dead letters": self.attempt("finance", lambda c: c.default_channel.basic_get(DEAD_LETTER)),
        }
        for what, outcome in refused.items():
            self.assertEqual(outcome, "AccessRefused", f"Finance was able to {what}: {outcome}")

    def test_5_events_reaches_only_its_own_queue_and_exchange(self):
        from kombu import Exchange

        publish = lambda exchange: lambda c: c.Producer().publish(  # noqa: E731
            {"probe": 1}, exchange=Exchange(exchange, no_declare=True), routing_key=exchange, declare=[], retry=False)
        self.assertEqual(self.attempt("events", publish(IDENTITY)), "AccessRefused")
        self.assertEqual(self.attempt("events", lambda c: c.default_channel.basic_get(IDENTITY)), "AccessRefused")
        self.assertEqual(self.attempt("events", lambda c: c.default_channel.basic_get(DEAD_LETTER)), "AccessRefused")
        self.assertIsNone(self.worker.poll(), "the worker died")

    def test_6_unroutable_fact_stays_in_outbox_until_binding_is_restored(self):
        fact = self.run_step("finance", "failed_fact")
        with self.broker.connection("admin") as connection:
            channel = connection.default_channel
            channel.queue_unbind(queue=EVENTS, exchange=EVENTS, routing_key=EVENTS)
            try:
                result = self.run_step("finance", "dispatch")
                self.assertEqual((result["sent"], result["errors"], result["unpublished"]),
                                 (0, ["UnpublishableFact"], 1))
            finally:
                channel.queue_bind(queue=EVENTS, exchange=EVENTS, routing_key=EVENTS)
        result = self.run_step("finance", "dispatch")
        self.assertEqual((result["sent"], result["errors"], result["unpublished"]), (1, [], 0))
        eventually(lambda: [f for f in self.state()["facts"] if f[0] == fact["fact_id"]], 45,
                   "the restored binding did not deliver the fact")
        self.drained()


if __name__ == "__main__":
    unittest.main(verbosity=2)
