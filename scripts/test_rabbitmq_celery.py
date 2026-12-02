"""Regression tests for Celery/RabbitMQ worker configuration without a broker."""
import importlib.util
import os
from pathlib import Path
import ssl
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class FakeCelery:
    def __init__(self, name):
        self.name = name
        self.conf = types.SimpleNamespace(update=self.update)
        self.settings = {}

    def task(self, **kwargs):
        return lambda function: function

    def update(self, **kwargs):
        self.settings.update(kwargs)


def load_worker(service):
    # Load as a submodule of a private package, so the worker's relative import of its delivery policy resolves to
    # the same service's copy without importing any other `service` package.
    directory = ROOT / "services" / service / "service"
    package = "worker_under_test_" + service
    if package not in sys.modules:
        parent = importlib.util.spec_from_file_location(package, directory / "__init__.py",
                                                        submodule_search_locations=[str(directory)])
        sys.modules[package] = importlib.util.module_from_spec(parent)
    spec = importlib.util.spec_from_file_location(package + ".celery_app", directory / "celery_app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BrokerSecurityTests(unittest.TestCase):
    def test_rejects_unsafe_broker_configuration(self):
        synthetic_userinfo = "unit:" + "example@"
        unsafe = (
            "",
            f"amqp://{synthetic_userinfo}rabbitmq:5672/vhost",
            f"redis://{synthetic_userinfo}localhost:6379/0",
            "amqps://rabbitmq:5671/vhost",
            "amqps://user@rabbitmq:5671/vhost",
            f"amqps://{synthetic_userinfo}rabbitmq:5672/vhost",
            f"amqps://{synthetic_userinfo}rabbitmq:5671/vhost?heartbeat=0",
            f"amqps://{synthetic_userinfo}rabbitmq:5671/vhost#token",
            f"amqps://{synthetic_userinfo}rabbitmq:bad/vhost",
        )
        for service in ("engagement", "points"):
            for value in unsafe:
                with self.subTest(service=service, value=value):
                    with patch.dict(os.environ, {
                        "KOLOVIBE_ENV": "local",
                        "KOLOVIBE_RABBITMQ_URL": value,
                    }):
                        with self.assertRaises(RuntimeError) as caught:
                            load_worker(service)
                        self.assertNotIn("pass@", str(caught.exception))

    def test_rejects_unreviewed_runtime_environments(self):
        for environment in ("production", "staging", "", "prod"):
            with self.subTest(environment=environment):
                with patch.dict(os.environ, {
                    "KOLOVIBE_ENV": environment,
                    "KOLOVIBE_RABBITMQ_URL": "amqps://unit:" + "example@rabbitmq:5671/vhost",
                }):
                    with self.assertRaisesRegex(RuntimeError, "blocked"):
                        load_worker("engagement")

    def test_validated_configuration_and_queue_isolation(self):
        from celery import exceptions as celery_exceptions

        fake_module = types.ModuleType("celery")
        fake_module.Celery = FakeCelery
        fake_module.Task = type("Task", (), {})  # the shared delivery policy's base class (#311)
        for service in ("engagement", "points"):
            with self.subTest(service=service):
                with patch.dict(sys.modules, {"celery": fake_module, "celery.exceptions": celery_exceptions}):
                    with patch.dict(os.environ, {
                        "KOLOVIBE_ENV": "local",
                        "KOLOVIBE_RABBITMQ_URL": "amqps://unit:" + "example@rabbitmq:5671/vhost",
                    }):
                        worker = load_worker(service)
                settings = worker.app.settings
                self.assertEqual(worker.app.name, "kolovibe-" + service)
                self.assertEqual(settings["task_default_queue"], "kolovibe." + service)
                self.assertEqual(settings["broker_use_ssl"]["cert_reqs"], ssl.CERT_REQUIRED)
                self.assertEqual(settings["accept_content"], ["json"])
                self.assertIsNone(settings["result_backend"])
                self.assertTrue(settings["task_acks_late"])
                self.assertTrue(settings["task_reject_on_worker_lost"])
                self.assertEqual(settings["worker_prefetch_multiplier"], 1)


if __name__ == "__main__":
    unittest.main()
