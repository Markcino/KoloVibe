import json
import secrets
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from web import event_replay_views


class EventReplayConsoleTests(TestCase):
    def setUp(self):
        self.account = {
            "id": str(uuid.uuid4()), "email": "admin@example.test",
            "display_name": "Console administrator", "roles": ["administrator"],
        }
        self.access = secrets.token_urlsafe(36)
        self.refresh = str(uuid.uuid4()) + "." + secrets.token_urlsafe(48)
        self.step_up = secrets.token_urlsafe(48)
        self.current_password = secrets.token_urlsafe(24)
        with patch("web.views._api", return_value=(202, {
            "mfa_required": True, "challenge_token": secrets.token_urlsafe(48), "expires_in": 300,
        })):
            self.client.post(reverse("login"), {"email": self.account["email"], "password": "password"})
        with patch("web.views._api", return_value=(200, {
            "user": self.account, "access_token": self.access, "refresh_token": self.refresh,
        })):
            self.assertEqual(self.client.post(reverse("login-mfa"), {"code": "012345"}).status_code, 302)

    def form(self, **changes):
        event_id = str(uuid.uuid4())
        record = {
            "record_version": 2, "service": "identity", "route": "kolovibe.identity.domain_event.v1",
            "event_id": event_id, "event_type": "kolovibe.engagement.comment.created.v1",
            "producer": "engagement", "event_version": 1, "envelope_digest": "a" * 64,
            "attempts": 10, "failure_class": "transient-exhausted", "error_type": "TransientError",
            "dead_lettered_at": "2026-12-05T00:00:00+00:00",
        }
        return {
            "dead_letter_record": json.dumps(record), "reason_code": "incident_recovery",
            "change_ticket": "INC-311", "current_password": self.current_password, **changes,
        }

    def test_exact_form_issues_replay_bound_step_up_and_forwards_it(self):
        replay_id = str(uuid.uuid4())
        form = self.form()
        record = json.loads(form["dead_letter_record"])
        command = {
            "record_version": 2, "producer": "engagement", "consumer": "identity",
            "route": "kolovibe.identity.domain_event.v1", "event_id": record["event_id"],
            "event_type": record["event_type"], "event_version": 1,
            "envelope_digest": record["envelope_digest"], "dead_letter_record": record,
            "reason_code": form["reason_code"], "change_ticket": form["change_ticket"],
        }
        answer = {
            "status": "queued", "replay_id": replay_id, "producer": "engagement", "consumer": "identity",
            "route": "kolovibe.identity.domain_event.v1",
            "event_id": record["event_id"], "event_type": "kolovibe.engagement.comment.created.v1",
            "event_version": 1, "envelope_digest": "a" * 64,
        }
        calls = []

        def fake(path, **kwargs):
            calls.append((path, kwargs))
            if path == "/me":
                return 200, self.account
            if path == "/me/step-up":
                return 200, {"step_up_token": self.step_up}
            if path == "/admin/event-replay":
                return 202, answer
            return 503, {}

        with patch("web.views._api", side_effect=fake):
            response = self.client.post(reverse("event-replay"), form)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Replay queued")
        step_up = next(kwargs for path, kwargs in calls if path == "/me/step-up")
        request = next(kwargs for path, kwargs in calls if path == "/admin/event-replay")
        self.assertEqual(step_up["data"]["purpose"], "engagement.event_replay")
        self.assertEqual(step_up["data"]["resource_id"], record["event_id"])
        self.assertEqual(step_up["data"]["action_digest"], event_replay_views._action_digest(command))
        self.assertEqual(request["data"], command)
        self.assertNotIn("current_password", request["data"])
        self.assertEqual(request["step_up_token"], self.step_up)

    def test_legacy_or_invalid_form_never_requests_step_up_or_replay(self):
        mutations = (
            lambda record: record.update(record_version=1),
            lambda record: record.update(event_version=2),
            lambda record: record.update(event_type="privacy.export_delivered"),
        )
        cases = []
        for mutate in mutations:
            record = json.loads(self.form()["dead_letter_record"])
            mutate(record)
            cases.append({"dead_letter_record": json.dumps(record)})
        cases.append({"reason_code": "contains spaces"})
        cases.append({"dead_letter_record": ""})
        for changes in cases:
            with self.subTest(changes=changes):
                calls = []

                def fake(path, **kwargs):
                    calls.append(path)
                    return (200, self.account) if path == "/me" else (503, {})

                with patch("web.views._api", side_effect=fake):
                    response = self.client.post(reverse("event-replay"), self.form(**changes))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(calls, ["/me"])

    def test_malformed_step_up_or_replay_response_fails_closed_without_rendering_service_data(self):
        for malformed_replay in (False, True):
            def fake(path, **kwargs):
                if path == "/me":
                    return 200, self.account
                if path == "/me/step-up":
                    return (200, {"step_up_token": self.step_up}) if malformed_replay else (200, [])
                return 202, "private internal response"

            with self.subTest(malformed_replay=malformed_replay), \
                    patch("web.views._api", side_effect=fake):
                response = self.client.post(reverse("event-replay"), self.form())
            self.assertEqual(response.status_code, 503)
            self.assertNotContains(response, "private internal response", status_code=503)
