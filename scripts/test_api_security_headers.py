"""Every staging API response carries the security header baseline, including the ones the restricted-staging gate
refuses before Django's own security and clickjacking middleware run (they used to carry none)."""
from pathlib import Path
import sys
import json
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services"))

from django.conf import settings  # noqa: E402

if not settings.configured:
    settings.configure(SECURE_HSTS_SECONDS=3600, ALLOWED_HOSTS=["api.test"], KOLOVIBE_SERVICE_NAME="gateway",
                       STAGING_ACCOUNTS=False, DEFAULT_CHARSET="utf-8")
import django  # noqa: E402

django.setup()

from django.http import HttpResponse, JsonResponse  # noqa: E402
from django.test import RequestFactory  # noqa: E402

from staging_runtime import middleware  # noqa: E402


class ApiSecurityHeadersTests(unittest.TestCase):
    def call(self, inner, secure=True, path="/health/live"):
        request = RequestFactory().get(path, secure=secure, HTTP_HOST="api.test")
        return middleware.ApiSecurityHeadersMiddleware(inner)(request)

    def test_a_refused_route_gets_the_full_baseline(self):
        gate = middleware.RestrictedStagingMiddleware(lambda request: JsonResponse({}))
        response = self.call(gate, path="/internal/not-a-route")
        self.assertEqual(response.status_code, 403)
        # People read `detail` in the app: plain words, never how the route is gated.
        body = json.loads(response.content)
        self.assertEqual(body, {"detail": "This feature isn't available yet.", "code": "feature_unavailable"})
        self.assertNotIn("staging", response.content.decode().lower())
        for name, value in middleware.API_SECURITY_HEADERS.items():
            self.assertEqual(response[name], value, name)
        self.assertEqual(response["Strict-Transport-Security"], "max-age=3600")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_a_plain_http_refusal_gets_headers_but_no_hsts(self):
        gate = middleware.RestrictedStagingMiddleware(lambda request: JsonResponse({}))
        response = self.call(gate, secure=False)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Strict-Transport-Security", response)

    def test_values_set_inside_are_kept(self):
        def inner(request):
            response = HttpResponse("ok")
            response["Cache-Control"] = "public, max-age=60"
            response["Strict-Transport-Security"] = "max-age=7200"
            response["Referrer-Policy"] = "no-referrer"
            return response

        response = self.call(inner)
        self.assertEqual((response["Cache-Control"], response["Strict-Transport-Security"],
                          response["Referrer-Policy"]), ("public, max-age=60", "max-age=7200", "no-referrer"))
        self.assertEqual(response["Content-Security-Policy"], middleware.API_SECURITY_HEADERS["Content-Security-Policy"])

    def test_it_is_the_outermost_staging_middleware(self):
        source = (ROOT / "services" / "staging_runtime" / "__init__.py").read_text()
        block = source[source.index('settings["MIDDLEWARE"] = ['):]
        first = block.index("ApiSecurityHeadersMiddleware")
        self.assertLess(first, block.index("RestrictedStagingMiddleware"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
