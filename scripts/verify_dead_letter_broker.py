"""Bounded retry and dead-lettering on a REAL RabbitMQ (#311, DEC-P2-08 as clarified by DEC-P2-21).

The production Points worker entry point (staging_runtime.roles.run_celery) consumes `kolovibe.points` with the Points
account's least-privilege grants (generate_r1_secrets.BROKER_PERMISSIONS, unchanged). The operator-owned topology adds
only the bounded queue `kolovibe.points.deadletter`, bound to the existing `kolovibe.points` exchange: no account gets a
new grant. Engagement publishes the events, as it does in staging.

What this proves (failure injection):
  1. a terminal failure is dead-lettered after exactly one delivery, and the record holds no payload or error text;
  2. a transient failure is delivered exactly 10 times (the initial delivery counts), every backoff within its bound,
     then dead-lettered as transient-exhausted;
  3. a transient failure that clears is applied with no dead-letter record;
  4. no service account can read a dead-letter queue (only the operator can);
  5. while the dead-letter binding is missing, the failed delivery is never acknowledged or lost; once the binding is
     back, its record is stored and the work queue drains;
  6. the worker survives all of it.

It does not prove the deployed broker, its definitions or its sizing; applying the topology to staging needs the
owner's approval. Needs RabbitMQ and openssl, run as an unprivileged user, port 5671 free:
    python scripts/verify_dead_letter_broker.py
"""
import json
import os
import secrets
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "ops")]

from verify_event_pipeline_broker import POINTS, Broker, eventually  # noqa: E402

DEAD_LETTER = POINTS + ".deadletter"
TASK = "kolovibe.points.event"
# Test-only bound: the staging length is an owner decision recorded in the deployment approval request.
TEST_MAX_LENGTH = 1000
RETENTION_MS = 14 * 24 * 3600 * 1000


def declare_dead_letter_topology(broker):
    """What the operator would apply: one bounded, durable queue bound to the service's own exchange."""
    from kombu import Exchange, Queue

    with broker.connection("admin") as connection:
        Queue(DEAD_LETTER, exchange=Exchange(POINTS, type="direct", durable=True), routing_key=DEAD_LETTER,
              durable=True, queue_arguments={"x-message-ttl": RETENTION_MS, "x-max-length": TEST_MAX_LENGTH,
                                             "x-overflow": "reject-publish"})(connection.default_channel).declare()


class DeadLetterBrokerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stack = []
        try:
            cls.directory = tempfile.mkdtemp(prefix="kolovibe-dlq-")
            cls.stack.append(lambda: shutil.rmtree(cls.directory, ignore_errors=True))
            cls.broker = Broker(cls.directory)
            cls.stack.append(cls.broker.stop)
            cls.broker.start()
            declare_dead_letter_topology(cls.broker)
            cls.attempts = Path(cls.directory) / "attempts.log"
            cls.attempts.write_text("")
            env = dict(os.environ, KOLOVIBE_ENV="local", SSL_CERT_FILE=str(cls.broker.ca),
                       KOLOVIBE_RABBITMQ_URL=cls.broker.url("points"), KOLOVIBE_DEAD_LETTER_MODE="publish",
                       KV_ATTEMPT_LOG=str(cls.attempts), KV_BACKOFF_SCALE="0.01",
                       DJANGO_SECRET_KEY=secrets.token_urlsafe(48), DJANGO_SETTINGS_MODULE="service.settings")
            cls.log = open(Path(cls.directory) / "worker.log", "wb")
            cls.worker = subprocess.Popen([sys.executable, str(HERE / "dead_letter_steps.py")], env=env,
                                          stdout=cls.log, stderr=subprocess.STDOUT)
            cls.stack.append(cls.stop_worker)
            eventually(lambda: cls.broker.consumers(POINTS) >= 1 or cls.worker.poll() is not None, 60,
                       "The worker never registered a consumer")
            if cls.worker.poll() is not None:
                raise RuntimeError("Worker exited: " + cls.worker_log()[-1500:])
        except BaseException:
            cls.tearDownClass()
            raise

    @classmethod
    def worker_log(cls):
        return (Path(cls.directory) / "worker.log").read_text(errors="replace")

    @classmethod
    def stop_worker(cls):
        if cls.worker.poll() is None:
            cls.worker.terminate()
            try:
                cls.worker.wait(timeout=30)
            except subprocess.TimeoutExpired:
                cls.worker.kill()
        cls.log.close()

    @classmethod
    def tearDownClass(cls):
        while cls.stack:
            try:
                cls.stack.pop()()
            except Exception as error:  # keep tearing down; report the type only
                print("teardown:", type(error).__name__, file=sys.stderr)

    def tearDown(self):
        self.assertIsNone(self.worker.poll(), "the worker died: " + self.worker_log()[-1500:])

    # --- helpers --------------------------------------------------------------------------------------

    def send(self, event_type, payload=None):
        """Publish one event the way Engagement's dispatcher does: Celery JSON, its own write grant, no declares."""
        from celery import Celery
        from kombu import Exchange, Queue
        import ssl

        event_id = str(uuid.uuid4())
        producer = Celery("kv-dlq-producer", broker=self.broker.url("engagement"))
        producer.conf.update(broker_use_ssl={"cert_reqs": ssl.CERT_REQUIRED, "ca_certs": str(self.broker.ca)},
                             broker_transport_options={"confirm_publish": True}, task_serializer="json")
        queue = Queue(POINTS, Exchange(POINTS, type="direct", no_declare=True), routing_key=POINTS, no_declare=True)
        producer.send_task(TASK, args=[event_id, event_type, payload or {"email": "person@example.test"}],
                           task_id=event_id, queue=queue, delivery_mode=2, exchange=POINTS, routing_key=POINTS)
        producer.close()
        return event_id

    def calls(self, event_id):
        return sum(1 for line in self.attempts.read_text().splitlines() if line == f"attempt {event_id}")

    def dead_letters(self):
        """Drain the dead-letter queue as the operator; returns the decoded records."""
        records = []
        with self.broker.connection("admin") as connection:
            channel = connection.default_channel
            while True:
                message = channel.basic_get(DEAD_LETTER, no_ack=True)
                if message is None:
                    return records
                records.append(json.loads(message.body))

    def drained(self):
        return eventually(lambda: self.broker.queue_state(POINTS) == (0, 0), 60, "the Points queue did not drain")

    def one_record_for(self, event_id, seconds=60):
        found = {}

        def check():
            for record in self.dead_letters():
                found[record["event_id"]] = record
            return found.get(event_id)

        return eventually(check, seconds, "no dead-letter record for " + event_id)

    # --- tests ----------------------------------------------------------------------------------------

    def test_1_terminal_failure_is_dead_lettered_after_one_delivery_without_payload(self):
        event_id = self.send("test.terminal")
        record = self.one_record_for(event_id)
        self.drained()
        self.assertEqual(self.calls(event_id), 1)
        self.assertEqual((record["attempts"], record["failure_class"], record["error_type"], record["route"],
                          record["service"], record["event_type"]),
                         (1, "terminal", "ValueError", TASK, "points", "test.terminal"))
        text = json.dumps(record)
        self.assertNotIn("person@example.test", text)
        self.assertNotIn("cannot be processed", text)
        self.assertNotIn("person@example.test", self.worker_log())

    def test_2_transient_failure_is_delivered_exactly_ten_times_then_dead_lettered(self):
        event_id = self.send("test.transient")
        record = self.one_record_for(event_id, seconds=120)
        self.drained()
        self.assertEqual(self.calls(event_id), 10)
        self.assertEqual((record["attempts"], record["failure_class"], record["error_type"]),
                         (10, "transient-exhausted", "OperationalError"))
        self.assertNotIn("10.0.0.5", json.dumps(record) + self.worker_log())

    def test_3_a_transient_failure_that_clears_is_applied_without_a_record(self):
        event_id = self.send("test.flaky")
        eventually(lambda: self.calls(event_id) >= 3, 60, "the flaky event was not retried to success")
        self.drained()
        time.sleep(1)
        self.assertEqual(self.calls(event_id), 3)
        self.assertNotIn(event_id, [r["event_id"] for r in self.dead_letters()])

    def test_4_no_service_account_can_read_a_dead_letter_queue(self):
        for service in ("points", "engagement", "content"):
            try:
                with self.broker.connection(service) as connection:
                    connection.default_channel.basic_get(DEAD_LETTER)
                outcome = "allowed"
            except Exception as error:
                outcome = type(error).__name__
            self.assertEqual(outcome, "AccessRefused", f"{service} read the dead-letter queue")

    def test_5_a_missing_dead_letter_binding_never_loses_the_delivery(self):
        with self.broker.connection("admin") as connection:
            connection.default_channel.queue_unbind(DEAD_LETTER, POINTS, DEAD_LETTER)
        try:
            event_id = self.send("test.terminal")
            eventually(lambda: self.calls(event_id) >= 1, 30, "not delivered")
            time.sleep(1)
            ready, unacked = self.broker.queue_state(POINTS)
            self.assertEqual(ready + unacked, 1, "the delivery was acknowledged although its record was not stored")
            self.assertIn("kolovibe_dead_letter_unavailable", self.worker_log())
        finally:
            with self.broker.connection("admin") as connection:
                connection.default_channel.queue_bind(DEAD_LETTER, POINTS, DEAD_LETTER)
        record = self.one_record_for(event_id)
        self.drained()
        self.assertEqual(record["failure_class"], "terminal")

    def test_6_a_good_event_still_flows(self):
        event_id = self.send("test.ok")
        eventually(lambda: self.calls(event_id) == 1, 30, "a valid event was not applied")
        self.drained()


if __name__ == "__main__":
    unittest.main(verbosity=2)
