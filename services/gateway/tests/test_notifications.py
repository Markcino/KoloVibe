"""FP-NT gateway routes: shapes in, Idempotency-Key and step-up forwarded, every Identity answer checked."""
import json
import secrets
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from django.test import SimpleTestCase
from django.urls import reverse

from tests.test_accounts import Response

ID = "00000000-0000-4000-8000-000000000001"
ITEM = {"id": ID, "key": "NT-CR-UPLOAD", "created_at": "2026-12-02T00:00:00+00:00", "read_at": None,
        "title": "There is an update on your video", "target": {"type": "video", "id": ID, "context": {}}}
PREFERENCES = {"categories": [{"category": "activity", "push": True, "email": False, "inbox": True}],
               "quiet_hours": {"enabled": False}, "version": 2}


class NotificationGatewayTests(SimpleTestCase):
    def setUp(self):
        self.token = secrets.token_urlsafe(24)
        self.auth = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}
        patcher = patch("service.accounts.signed_internal_request")
        self.call = patcher.start()
        self.addCleanup(patcher.stop)

    def sent(self):
        return json.loads(self.call.call_args.kwargs["payload"])

    def test_inbox_list_forwards_typed_query_and_checks_items(self):
        self.call.return_value = Response(200, json.dumps({"items": [ITEM], "next_cursor": None}).encode())
        response = self.client.get(reverse("notifications") + "?limit=5&unread_only=true&category=activity",
                                   **self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"].split(", ")[0:1], ["max-age=0"])
        self.assertEqual(self.sent(), {"access_token": self.token, "operation": "list", "limit": 5,
                                       "unread_only": True, "category": "activity"})
        for query in ("?limit=0", "?limit=101", "?unread_only=1", "?category=other", "?other=1", "?limit=1&limit=2"):
            self.assertEqual(self.client.get(reverse("notifications") + query, **self.auth).status_code, 400, query)
        # An answer that leaks a field, or a routing URL as a target, never leaves the Gateway.
        for bad in ({**ITEM, "email": "x@example.test"}, {**ITEM, "target": {"type": "url", "id": ID, "context": {}}},
                    {**ITEM, "key": "NT-UNKNOWN"}):
            self.call.return_value = Response(200, json.dumps({"items": [bad], "next_cursor": None}).encode())
            self.assertEqual(self.client.get(reverse("notifications"), **self.auth).status_code, 503)

    def test_mutations_require_an_idempotency_key_and_forward_it(self):
        self.assertEqual(self.client.post(reverse("notification-read", args=[ID]), data="{}",
                                          content_type="application/json", **self.auth).status_code, 400)
        self.call.return_value = Response(202, json.dumps({"notification_id": ID,
                                                           "read_at": "2026-12-02T00:00:00+00:00"}).encode())
        response = self.client.post(reverse("notification-read", args=[ID]), data="{}",
                                    content_type="application/json", HTTP_IDEMPOTENCY_KEY="k1", **self.auth)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.sent(), {"access_token": self.token, "operation": "read", "id": ID,
                                       "idempotency_key": "k1"})
        self.call.return_value = Response(204, b"")
        response = self.client.delete(reverse("notification", args=[ID]), HTTP_IDEMPOTENCY_KEY="k2", **self.auth)
        self.assertEqual(response.status_code, 204)

    def test_identity_error_codes_pass_through_only_when_allowlisted(self):
        self.call.side_effect = HTTPError("https://identity.invalid", 409, "", {}, BytesIO(
            b'{"detail":"Idempotency key reused for a different request","code":"idempotency_conflict"}'))
        response = self.client.put(reverse("notification-preferences"), data=json.dumps(
            {"categories": [], "version": 1}), content_type="application/json", HTTP_IDEMPOTENCY_KEY="k",
            **self.auth)
        self.assertEqual((response.status_code, response.json()["code"]), (409, "idempotency_conflict"))
        self.call.side_effect = HTTPError("https://identity.invalid", 409, "", {}, BytesIO(
            b'{"detail":"x","code":"internal_secret_code"}'))
        response = self.client.put(reverse("notification-preferences"), data=json.dumps(
            {"categories": [], "version": 1}), content_type="application/json", HTTP_IDEMPOTENCY_KEY="k",
            **self.auth)
        self.assertNotIn("code", response.json())

    def test_preferences_and_devices(self):
        self.call.return_value = Response(200, json.dumps(PREFERENCES).encode())
        self.assertEqual(self.client.get(reverse("notification-preferences"), **self.auth).json(), PREFERENCES)
        self.call.return_value = Response(202, json.dumps({"id": ID, "platform": "ios", "state": "active",
                                                           "registered_at": "2026-12-02T00:00:00Z"}).encode())
        body = {"token": "t" * 100, "platform": "ios", "app_version": "1.0.0", "locale": "en"}
        response = self.client.post(reverse("devices"), data=json.dumps(body), content_type="application/json",
                                    HTTP_IDEMPOTENCY_KEY="d1", **self.auth)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.sent()["token"], "t" * 100)
        self.assertEqual(self.client.post(reverse("devices"), data=json.dumps({**body, "platform": "web"}),
                                          content_type="application/json", HTTP_IDEMPOTENCY_KEY="d1",
                                          **self.auth).status_code, 400)

    def test_admin_control_forwards_the_step_up_proof_and_unauthenticated_calls_never_reach_identity(self):
        self.call.return_value = Response(200, json.dumps({"key": "push", "enabled": True, "version": 3,
                                                           "changed_at": "2026-12-02T00:00:00Z"}).encode())
        proof = secrets.token_urlsafe(48)
        response = self.client.put(reverse("notification-channel", args=["push"]), data=json.dumps(
            {"enabled": True, "version": 2, "reason_code": "restored"}), content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="c1", HTTP_X_STEP_UP_TOKEN=proof, **self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.sent(), {"access_token": self.token, "operation": "channel", "key": "push",
                                       "idempotency_key": "c1", "enabled": True, "version": 2,
                                       "reason_code": "restored", "step_up_token": proof})
        self.call.reset_mock()
        for name, method in (("notifications", "get"), ("notification-metrics", "get"),
                             ("notifications-unread", "get")):
            self.assertEqual(getattr(self.client, method)(reverse(name)).status_code, 401)
        self.call.assert_not_called()
