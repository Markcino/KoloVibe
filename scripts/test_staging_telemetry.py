"""#145: redacted structured logs and request correlation in the shared staging runtime."""

import io
import json
import logging
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

import django  # noqa: E402
from django.conf import settings  # noqa: E402

if not settings.configured:
    settings.configure(KOLOVIBE_SERVICE_NAME="identity", ALLOWED_HOSTS=["testserver"], USE_TZ=True)
    django.setup()

from django.http import HttpResponse  # noqa: E402
from django.test import RequestFactory  # noqa: E402

from staging_runtime import telemetry  # noqa: E402


def capture(service="identity"):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(telemetry.JsonFormatter(service))
    root = logging.getLogger()
    root.addHandler(handler)
    previous = root.level
    root.setLevel(logging.INFO)

    def lines():
        return [json.loads(line) for line in stream.getvalue().splitlines()]

    def stop():
        root.removeHandler(handler)
        root.setLevel(previous)
    return lines, stop


class RedactionTests(unittest.TestCase):
    def test_credentials_emails_and_opaque_tokens_never_reach_a_line(self):
        secret = "s" * 40
        text = (f"Authorization: Bearer abc.def-ghi password=hunter2 token: '{secret}' "
                f"mail person@example.org api_key={secret} raw {secret}")
        clean = telemetry.redact(text)
        for leaked in ("abc.def-ghi", "hunter2", secret, "person@example.org"):
            self.assertNotIn(leaked, clean)
        self.assertNotIn("Bearer abc", clean)
        self.assertIn("[email]", clean)

    def test_messages_are_capped(self):
        self.assertTrue(telemetry.redact("x " * 5000).endswith("...[truncated]"))
        self.assertLessEqual(len(telemetry.redact("x " * 5000)), telemetry.MAX_MESSAGE + 20)

    def test_route_shape_replaces_identifiers(self):
        self.assertEqual(telemetry.route_shape("/api/v1/videos/0b8f6c2e-7d1a-4c3e-9f00-1234567890ab/comments/42"),
                         "/api/v1/videos/{id}/comments/{id}")

    def test_an_exception_is_recorded_by_type_never_by_message(self):
        lines, stop = capture()
        try:
            try:
                raise ValueError("person@example.org owes 5")
            except ValueError:
                logging.getLogger("x").exception("Lookup failed")
        finally:
            stop()
        entry = lines()[-1]
        self.assertEqual((entry["exception"], entry["message"], entry["level"]), ("ValueError", "Lookup failed", "ERROR"))
        self.assertNotIn("owes", json.dumps(entry))


class CorrelationTests(unittest.TestCase):
    def run_request(self, service, header=None, status=200):
        seen = {}

        def view(request):
            seen["id"] = telemetry.REQUEST_ID.get()
            seen["outbound"] = telemetry.outbound_headers()
            logging.getLogger("service.x").warning("inside the view")
            return HttpResponse(status=status)
        headers = {"HTTP_X_REQUEST_ID": header} if header else {}
        request = RequestFactory().get("/api/v1/videos/0b8f6c2e-7d1a-4c3e-9f00-1234567890ab?q=secret", **headers)
        lines, stop = capture(service)
        try:
            response = telemetry.RequestTelemetryMiddleware(view, service=service)(request)
        finally:
            stop()
        return response, seen, lines()

    def test_the_gateway_always_mints_its_own_id(self):
        response, seen, lines = self.run_request("gateway", header="attacker-chosen-id-0001")
        self.assertNotEqual(seen["id"], "attacker-chosen-id-0001")
        self.assertEqual(response[telemetry.HEADER], seen["id"])
        self.assertEqual(seen["outbound"], {telemetry.HEADER: seen["id"]})
        self.assertEqual({line["request_id"] for line in lines}, {seen["id"]})

    def test_an_internal_service_keeps_a_well_formed_caller_id_and_replaces_a_bad_one(self):
        _, seen, _ = self.run_request("identity", header="abcdef0123456789abcd")
        self.assertEqual(seen["id"], "abcdef0123456789abcd")
        for bad in ("short", "has spaces in it here", "x" * 65, "line\nbreak-0123456789"):
            _, seen, _ = self.run_request("identity", header=bad)
            self.assertNotEqual(seen["id"], bad)
            self.assertRegex(seen["id"], r"^[0-9a-f]{32}$")

    def test_one_access_line_per_request_names_the_route_never_the_object_or_query(self):
        _, seen, lines = self.run_request("identity", status=503)
        access = [line for line in lines if line["logger"] == "kolovibe.access"]
        self.assertEqual(len(access), 1)
        entry = access[0]
        self.assertEqual((entry["event"], entry["method"], entry["route"], entry["status"]),
                         ("request", "GET", "/api/v1/videos/{id}", 503))
        self.assertIsInstance(entry["duration_ms"], int)
        self.assertNotIn("secret", json.dumps(entry))
        self.assertNotIn("0b8f6c2e", json.dumps(lines))
        self.assertIsNone(telemetry.REQUEST_ID.get(), "the id must not leak into the next request")

    def test_a_crashing_view_still_logs_a_500_line(self):
        def boom(request):
            raise RuntimeError("x")
        lines, stop = capture()
        try:
            with self.assertRaises(RuntimeError):
                telemetry.RequestTelemetryMiddleware(boom, service="identity")(RequestFactory().get("/x"))
        finally:
            stop()
        self.assertEqual([line["status"] for line in lines() if line["logger"] == "kolovibe.access"], [500])

    def test_the_logging_config_sends_everything_through_the_redacting_formatter(self):
        config = telemetry.logging_config("content")
        self.assertIs(config["formatters"]["json"]["()"], telemetry.JsonFormatter)
        self.assertEqual(config["root"]["handlers"], ["stdout"])
        self.assertEqual(config["loggers"]["django.request"]["handlers"], [])


if __name__ == "__main__":
    unittest.main()
