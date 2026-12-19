"""FP-GA "Report this ad" (GA-R-011; audit BE-14): a Google network ad report in the existing Moderation pipeline."""
import json
from uuid import uuid4

from django.test import RequestFactory, TestCase, override_settings

from service.models import AuditEvent, Report
from service.workflow import moderation_workflow


def target(**overrides):
    return {"type": "google_ad", "response_id": "sdk-response-1", "placement_id": "feed_banner",
            "platform": "android", "format": "banner", **overrides}


@override_settings(ENVIRONMENT="local", MODERATION_AD_REPORTS_PER_DAY=3)
class AdReportTests(TestCase):
    def call(self, actor, data, role="viewer"):
        request = RequestFactory().post("/internal/moderation/ad_report", {
            "actor_id": str(actor), "role": role, "data": data}, content_type="application/json")
        request.service_caller = "gateway"
        response = moderation_workflow(request, "ad_report")
        return response.status_code, json.loads(response.content)

    def report(self, actor, key=None, **fields):
        data = {"target": target(), "reason": "harmful", "key": key or uuid4().hex, **fields}
        return self.call(actor, data)

    def test_a_report_keeps_only_the_ad_evidence_and_answers_with_no_response_id(self):
        actor, key = uuid4(), uuid4().hex
        status, body = self.report(actor, key=key, details=" misleading ")
        self.assertEqual(status, 202)
        self.assertEqual(set(body), {"id", "target", "status", "created_at"})
        self.assertEqual(body["target"], {"type": "google_ad", "id": body["id"]})
        self.assertNotIn("sdk-response-1", json.dumps(body))
        row = Report.objects.get(pk=body["id"])
        self.assertEqual((row.target_type, row.video_id, row.comment_id, row.ad_response_id, row.ad_placement_id,
                          row.ad_platform, row.ad_format, row.reporter_id, row.details, row.status),
                         ("google_ad", None, None, "sdk-response-1", "feed_banner", "android", "banner", actor,
                          "misleading", "open"))
        self.assertTrue(AuditEvent.objects.filter(kind="moderation.report_created", subject_id=row.id).exists())
        # The same key repeats the answer; the same key with another body is a conflict.
        self.assertEqual(self.report(actor, key=key, details="misleading"), (202, body))
        self.assertEqual(self.report(actor, key=key, reason="spam")[1]["code"], "idempotency_conflict")
        self.assertEqual(Report.objects.count(), 1)

    def test_one_open_report_per_response_id_and_a_null_response_id_is_genuine_missing_evidence(self):
        actor = uuid4()
        self.assertEqual(self.report(actor)[0], 202)
        self.assertEqual(self.report(actor), (409, {"detail": "Ad report refused", "code": "already_reported"}))
        self.assertEqual(self.report(uuid4())[0], 202)  # another reporter may report the same ad
        missing = {"target": target(response_id=None), "reason": "other", "key": uuid4().hex}
        self.assertEqual(self.call(actor, missing)[0], 202)
        self.assertEqual(self.call(actor, {**missing, "key": uuid4().hex})[0], 202)

    def test_the_rolling_daily_cap_is_an_owner_value_and_fails_closed_when_unset(self):
        actor = uuid4()
        for index in range(3):
            self.assertEqual(self.report(actor, target=target(response_id=f"r{index}"))[0], 202)
        self.assertEqual(self.report(actor, target=target(response_id="r9")),
                         (429, {"detail": "Too many ad reports", "code": "rate_limited"}))
        with override_settings(MODERATION_AD_REPORTS_PER_DAY=None):
            self.assertEqual(self.report(uuid4())[1]["code"], "policy_unavailable")
        with override_settings(MODERATION_AD_REPORTS_PER_DAY=True):
            self.assertEqual(self.report(uuid4())[0], 503)

    def test_malformed_targets_and_unknown_fields_are_refused(self):
        actor = uuid4()
        for bad in (target(type="video"), target(platform="web"), target(format="video"),
                    target(placement_id="Feed Banner"), target(response_id=""), target(response_id="x" * 257),
                    {**target(), "creative_url": "https://example.invalid"}, "google_ad"):
            with self.subTest(bad=bad):
                self.assertEqual(self.report(actor, target=bad)[0], 400)
        self.assertEqual(self.report(actor, reason="scam")[0], 400)
        self.assertEqual(self.call(actor, {"target": target(), "reason": "spam", "key": "x" * 20,
                                           "reporter_id": str(uuid4())})[0], 400)
        self.assertEqual(Report.objects.count(), 0)

    def test_staff_may_report_but_an_unknown_role_may_not(self):
        self.assertEqual(self.call(uuid4(), {"target": target(), "reason": "spam", "key": uuid4().hex},
                                   role="moderator")[0], 202)
        self.assertEqual(self.call(uuid4(), {"target": target(), "reason": "spam", "key": uuid4().hex},
                                   role="service")[0], 403)

    @override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset({"moderation"}))
    def test_staging_keeps_ad_reports_closed_without_their_capability(self):
        self.assertEqual(self.report(uuid4())[0], 404)

    def test_video_and_comment_queues_never_list_an_ad_report(self):
        self.report(uuid4())
        self.assertFalse(Report.objects.filter(target_type__in=("video", "comment")).exists())
        reviewer = uuid4()
        request = RequestFactory().post("/internal/moderation/reports", {
            "actor_id": str(reviewer), "role": "administrator", "mfa_verified": True, "data": {"cursor": None, "status": "open"}},
            content_type="application/json")
        request.service_caller = "gateway"
        self.assertEqual(json.loads(moderation_workflow(request, "reports").content)["items"], [])
