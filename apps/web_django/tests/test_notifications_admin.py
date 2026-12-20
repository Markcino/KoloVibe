"""Notification administration (audit WC-07; NT-R-014): metrics, and template and channel controls.

Administrators only. A template change, or turning a channel on, takes an Identity step-up proof
(`identity.notification_template` / `identity.notification_channel`, no resource, no action digest); turning a channel
off is the emergency stop and takes none. Every change is confirmed and carries an Idempotency-Key."""

from django.urls import reverse

from tests.staff_support import PROOF, SERVICE_DETAIL, StaffConsoleTestCase

METRICS = {"window_start": "2026-12-19T00:00:00+00:00", "window_end": "2026-12-19T10:00:00+00:00", "queued": 4,
           "delivered": 120, "failed": 2, "suppressed": 7, "oldest_pending_at": None}
METRICS_CALL = ("GET", "/admin/notifications/metrics")


class NotificationAdminTests(StaffConsoleTestCase):
    role = "administrator"

    def form(self, **fields):
        page, _ = self.call("get", reverse("notifications"), table={METRICS_CALL: (200, METRICS)})
        return {"intent": self.field(page, "intent"), "kind": "template", "key": "comment_reply", "enabled": "0",
                "version": "1", "reason_code": "noisy_template", **fields}

    def test_a_moderator_is_refused_before_any_gateway_call(self):
        self.sign_in("moderator")
        for method in ("get", "post"):
            response, calls = self.call(method, reverse("notifications"))
            self.assertEqual(response.status_code, 403)
            self.assertEqual(calls, [])

    def test_metrics_are_shown_and_a_malformed_answer_is_not(self):
        response, calls = self.call("get", reverse("notifications"), table={METRICS_CALL: (200, METRICS)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([c[1] for c in calls], ["/admin/notifications/metrics"])
        self.assertContains(response, "<dd>120</dd>", html=False)
        response, _ = self.call("get", reverse("notifications"), table={
            METRICS_CALL: (200, {**METRICS, "recipients": [SERVICE_DETAIL]})})
        self.assertContains(response, "Metrics are unavailable")
        self.assertNotContains(response, SERVICE_DETAIL)
        self.assertEqual(self.call("get", reverse("notifications") + "?x=1")[0].status_code, 400)

    def test_a_template_change_takes_a_step_up_proof_and_is_verified(self):
        confirm, calls = self.call("post", reverse("notifications"), self.form(), table={METRICS_CALL: (200, METRICS)})
        self.assertEqual(calls, [])
        self.assertContains(confirm, 'name="current_password"')
        path = "/admin/notifications/templates/comment_reply"
        response, calls = self.call("post", reverse("notifications"), {
            "confirmation": self.field(confirm, "confirmation"), "current_password": self.secret}, table={
            ("POST", "/me/step-up"): self.proof("identity.notification_template"),
            ("PUT", path): (200, {"key": "comment_reply", "enabled": False, "version": 2,
                                  "changed_at": "2026-12-19T10:00:00+00:00"})})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.step_up_call(calls), {"current_password": self.secret,
                                                    "purpose": "identity.notification_template"})
        write = self.write_call(calls, path)
        self.assertEqual(write["data"], {"enabled": False, "version": 1, "reason_code": "noisy_template"})
        self.assertEqual(write["step_up_token"], PROOF)
        self.assertGreaterEqual(len(write["idempotency_key"]), 16)

    def test_turning_a_channel_off_is_confirmed_without_a_password(self):
        confirm, _ = self.call("post", reverse("notifications"), self.form(kind="channel", key="push"))
        self.assertNotContains(confirm, 'name="current_password"')
        path = "/admin/notifications/channels/push"
        response, calls = self.call("post", reverse("notifications"), {
            "confirmation": self.field(confirm, "confirmation")}, table={
            ("PUT", path): (200, {"key": "push", "enabled": False, "version": 2,
                                  "changed_at": "2026-12-19T10:00:00+00:00"})})
        self.assertEqual(response.status_code, 302)
        self.assertEqual([c[1] for c in calls], [path])
        self.assertIsNone(self.write_call(calls, path)["step_up_token"])

    def test_turning_a_channel_on_needs_the_password(self):
        confirm, _ = self.call("post", reverse("notifications"), self.form(kind="channel", key="push", enabled="1"))
        self.assertContains(confirm, 'name="current_password"')
        response, calls = self.call("post", reverse("notifications"), {
            "confirmation": self.field(confirm, "confirmation")})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(calls, [])

    def test_invalid_fields_send_nothing(self):
        for change in ({"kind": "sms"}, {"key": "Bad-Key"}, {"enabled": "yes"}, {"version": "0"},
                       {"reason_code": ""}):
            with self.subTest(change=change):
                response, calls = self.call("post", reverse("notifications"), self.form(**change),
                                            table={METRICS_CALL: (200, METRICS)})
                self.assertEqual(response.status_code, 400)
                self.assertEqual([c[1] for c in calls], ["/admin/notifications/metrics"])

    def test_refusals_and_mismatched_answers_are_fixed_copy(self):
        confirm, _ = self.call("post", reverse("notifications"), self.form())
        form = {"confirmation": self.field(confirm, "confirmation"), "current_password": self.secret}
        path = "/admin/notifications/templates/comment_reply"
        step_up = ("POST", "/me/step-up"), self.proof("identity.notification_template")
        response, _ = self.call("post", reverse("notifications"), form, table={
            step_up[0]: step_up[1], ("PUT", path): (409, {"code": "mandatory_template", "detail": SERVICE_DETAIL})})
        self.assertEqual(response.status_code, 409)
        self.assertContains(response, "Security notices cannot be turned off", status_code=409)
        self.assertNotContains(response, SERVICE_DETAIL, status_code=409)
        response, _ = self.call("post", reverse("notifications"), form, table={
            step_up[0]: step_up[1], ("PUT", path): (200, {"key": "comment_reply", "enabled": False, "version": 5,
                                                          "changed_at": "2026-12-19T10:00:00+00:00"})})
        self.assertEqual(response.status_code, 503)
