"""Shared fixtures for the Events, Advertising and notification administration tests (audit WC-04 to WC-07)."""

import hashlib
import json
import re
import secrets
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

PROOF = secrets.token_urlsafe(48)
SERVICE_DETAIL = "internal service detail that must never be shown"


def digest(operation_id, command):
    """The Events and Advertising action digest, written out independently (services/events/service/step_up.py)."""
    canonical = json.dumps({"operation": operation_id, "command": command}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


class StaffConsoleTestCase(TestCase):
    role = "moderator"

    def setUp(self):
        self.account = {"id": str(uuid.uuid4()), "email": "staff@example.test", "display_name": "Console staff",
                        "roles": [self.role]}
        self.secret = secrets.token_urlsafe(18)  # a random stand-in for the person's password
        self.sign_in(self.role)

    def sign_in(self, role):
        self.client = self.client_class()
        self.account["roles"] = [role]
        with patch("web.views._api", return_value=(202, {"mfa_required": True,
                                                         "challenge_token": secrets.token_urlsafe(48), "expires_in": 300})):
            self.client.post(reverse("login"), {"email": self.account["email"], "password": secrets.token_urlsafe(30)})
        with patch("web.views._api", return_value=(200, {"user": self.account, "access_token": secrets.token_urlsafe(36),
                                                         "refresh_token": str(uuid.uuid4()) + "." + secrets.token_urlsafe(48)})):
            self.assertEqual(self.client.post(reverse("login-mfa"), {"code": "012345"}).status_code, 302)

    def call(self, method, url, data=None, table=None):
        """Answer by (method, path); every non-`/me` call is recorded with its arguments."""
        calls = []
        table = table or {}

        def fake(path, **kwargs):
            if path == "/me":
                return 200, dict(self.account)
            calls.append((kwargs.get("method", "GET"), path, kwargs))
            answer = table.get((kwargs.get("method", "GET"), path), (503, {}))
            return answer(kwargs) if callable(answer) else answer
        with patch("web.views._api", side_effect=fake):
            return getattr(self.client, method)(url, data or {}), calls

    @staticmethod
    def field(response, name):
        match = re.search(rf'name="{name}" value="([^"]+)"', response.content.decode())
        return match.group(1) if match else None

    @staticmethod
    def fields(response, name):
        return re.findall(rf'name="{name}" value="([^"]+)"', response.content.decode())

    def proof(self, purpose):
        return lambda kwargs: (200, {"step_up_token": PROOF, "purpose": purpose,
                                     "expires_at": "2026-12-19T10:05:00+00:00"})

    def step_up_call(self, calls):
        found = [c for c in calls if c[1] == "/me/step-up"]
        self.assertEqual(len(found), 1)
        return found[0][2]["data"]

    def write_call(self, calls, path):
        found = [c for c in calls if c[1] == path and c[0] != "GET"]
        self.assertEqual(len(found), 1)
        return found[0][2]
