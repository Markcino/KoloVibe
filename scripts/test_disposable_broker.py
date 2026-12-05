import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.verify_event_pipeline_broker import Broker, TLS_PORT
from scripts import verify_finance_events_broker as finance_broker
from scripts import finance_events_steps
from scripts.verify_finance_events_broker import STEPS, child_environments


class DisposableBrokerTests(unittest.TestCase):
    def test_tls_listener_is_restricted_to_loopback(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for name in ("srv.key", "ca.key", ".erlang.cookie"):
                (base / name).touch()
            broker = Broker.__new__(Broker)
            broker.base = base
            broker.ca = base / "ca.pem"
            broker.sbin = base
            broker.env = {}
            with (
                patch("scripts.verify_event_pipeline_broker.shutil.which", return_value="/usr/bin/openssl"),
                patch("scripts.verify_event_pipeline_broker.subprocess.run"),
                patch("scripts.verify_event_pipeline_broker.subprocess.Popen"),
                patch.object(broker, "ctl"),
                patch.object(broker, "provision"),
            ):
                broker.start()
            config = (base / "rabbitmq.conf").read_text()
            self.assertEqual(
                [line for line in config.splitlines() if line.startswith("listeners.")],
                ["listeners.tcp = none", f"listeners.ssl.1 = 127.0.0.1:{TLS_PORT}"],
            )
            self.assertIn("distribution.listener.interface = 127.0.0.1\n", config)

    def test_forced_stop_waits_for_broker_exit(self):
        broker = Broker.__new__(Broker)
        with patch("scripts.verify_event_pipeline_broker.subprocess.Popen") as process:
            broker.process = process
            process.poll.return_value = None
            process.wait.side_effect = [subprocess.TimeoutExpired("broker", 60), None]
            with patch.object(broker, "ctl"):
                broker.stop()
            process.kill.assert_called_once()
            self.assertEqual(process.wait.call_count, 2)

    def test_finance_events_children_exclude_ambient_configuration(self):
        broker = Mock(ca=Path("/disposable/ca.pem"))
        broker.url.side_effect = lambda service: f"amqps://{service}@localhost:5671/test"
        with patch.dict(os.environ, {
            "AWS_SECRET_ACCESS_KEY": "ambient",
            "DJANGO_SETTINGS_MODULE": "ambient",
            "CELERY_BROKER_URL": "ambient",
            "HTTP_PROXY": "ambient",
            "PYTHONPATH": "ambient",
            "KOLOVIBE_EVENT_TRUST": "ambient",
        }):
            environments = child_environments("/disposable", broker, {"test": "key"}, {"test": {}})
        for service, environment in environments.items():
            with self.subTest(service=service):
                for name in ("AWS_SECRET_ACCESS_KEY", "DJANGO_SETTINGS_MODULE", "CELERY_BROKER_URL", "HTTP_PROXY"):
                    self.assertNotIn(name, environment)
                self.assertNotEqual(environment["PYTHONPATH"], "ambient")
                self.assertEqual(environment["HOME"], "/disposable")
                self.assertEqual(environment["TMPDIR"], "/disposable")
        self.assertNotIn("KOLOVIBE_EVENT_SIGNING_KEY", environments["events"])
        self.assertNotIn("KOLOVIBE_EVENT_TRUST", environments["finance"])

    def test_isolated_child_environments_can_migrate_disposable_databases(self):
        with tempfile.TemporaryDirectory() as directory:
            broker = Mock(ca=Path(directory) / "ca.pem")
            broker.url.side_effect = lambda service: f"amqps://{service}@localhost:5671/test"
            environments = child_environments(directory, broker, {"test": "key"}, {"test": {}})
            for service, environment in environments.items():
                with self.subTest(service=service):
                    result = subprocess.run(
                        [sys.executable, str(STEPS), service, "migrate", "{}"],
                        env=environment, capture_output=True, text=True, timeout=60,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue((Path(directory) / f"{service}.sqlite3").is_file())

    def test_worker_forced_stop_waits_for_exit(self):
        fixture = finance_broker.FinanceEventsBrokerTests
        worker, log = Mock(), Mock()
        worker.poll.return_value = None
        worker.wait.side_effect = [subprocess.TimeoutExpired("worker", 30), None]
        with patch.object(fixture, "worker", worker, create=True), patch.object(fixture, "log", log, create=True):
            fixture.stop_worker()
        worker.kill.assert_called_once()
        self.assertEqual(worker.wait.call_count, 2)
        log.close.assert_called_once()

    def test_worker_uses_solo_pool_for_the_disposable_fixture(self):
        service = types.ModuleType("service")
        domain_worker = types.ModuleType("service.domain_worker")
        domain_worker.app = Mock()
        with (
            patch.dict(sys.modules, {"service": service, "service.domain_worker": domain_worker}),
            patch("staging_runtime.roles.run_celery") as run_celery,
        ):
            finance_events_steps.events_worker({})
        self.assertEqual(domain_worker.app.conf.worker_pool, "solo")
        run_celery.assert_called_once_with("service.domain_worker:app", "kolovibe.events")

    def test_cleanup_preserves_directory_if_a_child_is_still_running(self):
        fixture = finance_broker.FinanceEventsBrokerTests
        with tempfile.TemporaryDirectory() as directory:
            worker = Mock()
            worker.poll.return_value = None
            with (
                patch.object(fixture, "directory", directory, create=True),
                patch.object(fixture, "worker", worker, create=True),
                patch.object(fixture, "broker", None, create=True),
            ):
                with self.assertRaisesRegex(RuntimeError, "preserving"):
                    fixture.cleanup_directory()
                self.assertTrue(Path(directory).is_dir())

    def test_teardown_continues_and_reports_cleanup_failure(self):
        fixture = finance_broker.FinanceEventsBrokerTests
        finalizer = Mock()
        failure = Mock(side_effect=RuntimeError("stop failed"))
        with patch.object(fixture, "stack", [finalizer, failure], create=True):
            with self.assertRaisesRegex(RuntimeError, "cleanup failed"):
                fixture.tearDownClass()
        failure.assert_called_once()
        finalizer.assert_called_once()

    def test_setup_and_cleanup_failures_are_both_reported(self):
        fixture = finance_broker.FinanceEventsBrokerTests
        setup_error = RuntimeError("setup failed")
        cleanup_error = RuntimeError("cleanup failed")
        with (
            patch.object(finance_broker.tempfile, "mkdtemp", side_effect=setup_error),
            patch.object(fixture, "tearDownClass", side_effect=cleanup_error),
        ):
            with self.assertRaises(BaseExceptionGroup) as raised:
                fixture.setUpClass()
        self.assertEqual(raised.exception.exceptions, (setup_error, cleanup_error))


if __name__ == "__main__":
    unittest.main()
