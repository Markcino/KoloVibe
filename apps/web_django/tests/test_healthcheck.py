"""SEC-09: the console probe takes its Host from the settings profile and sends X-Forwarded-Proto: https."""
import secrets
import ssl
from types import SimpleNamespace
from unittest import TestCase, mock

from web import healthcheck


class Response:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class ConsoleHealthcheckTests(TestCase):
    def run_probe(self, settings, status=200):
        calls = []

        def opener(request, context, timeout):
            calls.append((request, context, timeout))
            return Response(status)

        with mock.patch.object(ssl, "create_default_context", side_effect=lambda cafile: SimpleNamespace(
                cafile=cafile, check_hostname=True)):
            result = healthcheck.probe(settings, opener=opener)
        return result, calls[0]

    def test_production_sends_the_approved_host_and_https_and_trusts_the_internal_ca(self):
        host = "console-" + secrets.token_hex(4) + ".example.test"
        ca = "/run/secrets/" + secrets.token_hex(4)
        result, (request, context, timeout) = self.run_probe(SimpleNamespace(
            ENVIRONMENT="production", ALLOWED_HOSTS=[host, "other.example.test"], GATEWAY_CA=ca))
        self.assertEqual(result, 0)
        self.assertEqual(request.full_url, "https://127.0.0.1:8001/health/live")
        self.assertEqual(request.get_header("Host"), host)
        self.assertEqual(request.get_header("X-forwarded-proto"), "https")
        self.assertEqual(context.cafile, ca)
        self.assertFalse(context.check_hostname)
        self.assertEqual(timeout, 3)

    def test_staging_keeps_its_certificate_anchor_and_hostname_check(self):
        result, (request, context, _) = self.run_probe(SimpleNamespace(
            ENVIRONMENT="staging", ALLOWED_HOSTS=["staging.example.test"], GATEWAY_CA="/unused"))
        self.assertEqual(result, 0)
        self.assertEqual(request.get_header("Host"), "staging.example.test")
        self.assertEqual(context.cafile, "/run/secrets/web_tls_cert")
        self.assertTrue(context.check_hostname)

    def test_a_non_200_answer_or_a_settings_failure_is_unhealthy(self):
        result, _ = self.run_probe(SimpleNamespace(ENVIRONMENT="staging", ALLOWED_HOSTS=["s.example.test"]), 503)
        self.assertEqual(result, 1)
        with mock.patch.object(healthcheck, "probe", side_effect=RuntimeError("Missing web configuration")):
            self.assertEqual(healthcheck.main(), 1)
