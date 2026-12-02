"""FP-CM comment moderation in Moderation (CM-R-012 to CM-R-014), with Engagement replaced by a small fake that keeps
the comment's platform state the way Engagement does."""
import json
from unittest.mock import patch
from uuid import UUID, uuid4

from django.test import RequestFactory, TestCase, override_settings

from service import comment_moderation as cm
from service.models import AuditDelivery, AuditEvent, CommentAppeal, CommentDecision, ModeratorAssignment, Report
from service.workflow import moderation_workflow


class FakeEngagement:
    def __init__(self, video_id, author):
        self.video_id, self.author = video_id, author
        self.hidden, self.removed_by, self.version, self.applied = False, None, 1, set()
        self.calls = []

    def __call__(self, comment_id, operation, data):
        self.calls.append((operation, data))
        if operation == "reportable":
            if UUID(data["reporter_account_id"]) == self.author:
                raise cm.Refused(409, "cannot_report_own")
            if self.removed_by:
                raise cm.Refused(404, "not_found")
            return {"comment_id": str(comment_id), "video_id": self.video_id, "version": self.version}
        if operation == "read":
            return {"id": str(comment_id), "text": "rude words", "state": "published"}
        if operation == "author":
            return {"author_account_id": str(self.author)}
        if operation == "appealable":
            if UUID(data["account_id"]) != self.author or self.removed_by != data["decision_id"]:
                raise cm.Refused(404, "not_found")
            return {"comment_id": str(comment_id), "video_id": self.video_id, "decision_id": data["decision_id"]}
        assert operation == "apply"
        if data["decision_id"] in self.applied:
            return {"applied": True, "version": self.version}
        if data.get("version") not in (None, self.version):
            raise cm.Refused(409, "version_conflict")
        action = data["action"]
        if action == "hide":
            self.hidden = True
        elif action == "unhide":
            self.hidden = self.hidden and self.removed_by is not None
        elif action == "remove":
            self.hidden, self.removed_by = True, data["decision_id"]
        elif action == "restore":
            if self.removed_by != data["restores"]:
                raise cm.Refused(409, "decision_not_current")
            self.hidden, self.removed_by = False, None
        self.version += 1
        self.applied.add(data["decision_id"])
        return {"applied": True, "version": self.version}


class CommentModerationTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.comment, self.video = str(uuid4()), str(uuid4())
        self.author, self.reviewer, self.second = uuid4(), uuid4(), uuid4()
        self.fake = FakeEngagement(self.video, self.author)
        patcher = patch("service.comment_moderation.engagement", side_effect=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def call(self, operation, actor, role, data, *, mfa=None, verified=True):
        request = self.factory.post("/internal/moderation/" + operation, {
            "actor_id": str(actor), "role": role, "data": data,
            "mfa_verified": role in {"moderator", "administrator"} if mfa is None else mfa,
            "email_verified": verified}, content_type="application/json")
        request.service_caller = "gateway"
        response = moderation_workflow(request, operation)
        return response.status_code, json.loads(response.content)

    def report(self, reporter=None, key=None, **fields):
        data = {"comment_id": self.comment, "reason": "harassment", "key": key or uuid4().hex, **fields}
        return self.call("comment_report", reporter or uuid4(), "viewer", data)

    def test_a_report_is_one_per_reporter_needs_a_verified_email_and_never_targets_your_own_comment(self):
        reporter = uuid4()
        status, receipt = self.report(reporter, key="report-key-000001", details="Targets me")
        self.assertEqual((status, receipt["target"], receipt["status"]),
                         (202, {"type": "comment", "id": self.comment}, "open"))
        self.assertEqual(self.report(reporter, key="report-key-000001", details="Targets me"), (202, receipt))
        self.assertEqual(self.report(reporter, key="report-key-000001")[1]["code"], "idempotency_conflict")
        self.assertEqual(self.report(reporter)[1]["code"], "already_reported")
        self.assertEqual(self.call("comment_report", uuid4(), "viewer", {
            "comment_id": self.comment, "reason": "spam", "key": uuid4().hex}, verified=False)[1]["code"],
            "verified_email_required")
        self.assertEqual(self.report(self.author)[1]["code"], "cannot_report_own")
        self.assertEqual(self.report(reason="unknown")[0], 400)
        event = AuditEvent.objects.get(kind="moderation.report_created")
        self.assertEqual((event.actor_id, str(event.subject_id)), (reporter, receipt["id"]))

    def test_comment_reports_stay_out_of_the_legacy_video_flows(self):
        reporter = uuid4()
        status, receipt = self.report(reporter)
        self.assertEqual(status, 202)
        self.assertEqual(json.loads(moderation_workflow(self._legacy("own_reports", reporter, {"cursor": None}),
                                                        "own_reports").content)["items"], [])
        admin = uuid4()
        self.assertEqual(json.loads(moderation_workflow(self._legacy("reports", admin, {"cursor": None},
                                                                     "administrator"), "reports").content)["items"], [])
        refused = moderation_workflow(self._legacy("report_decision", admin, {
            "target_id": receipt["id"], "action": "remove", "reason": "Not a video report.",
            "key": "legacy-decision-0001"}, "administrator"), "report_decision")
        self.assertEqual(refused.status_code, 404)

    def _legacy(self, operation, actor, data, role="viewer"):
        request = self.factory.post("/internal/moderation/" + operation, {
            "actor_id": str(actor), "role": role, "data": data, "mfa_verified": role != "viewer"},
            content_type="application/json")
        request.service_caller = "gateway"
        return request

    @override_settings(COMMENTS_AUTO_HIDE_REPORTS=3)
    def test_three_distinct_reporters_hide_the_comment_pending_review_and_a_dismissal_shows_it_again(self):
        first = uuid4()
        self.report(first)
        self.report(uuid4())
        self.assertFalse(self.fake.hidden)
        self.report(first)  # the same reporter again is refused and never counts twice
        self.assertFalse(self.fake.hidden)
        status, receipt = self.report(uuid4())
        self.assertTrue(self.fake.hidden)
        hide = CommentDecision.objects.get(action="auto_hide")
        self.assertEqual((hide.status, hide.reason_code), ("applied", "report_threshold"))
        self.assertEqual(Report.objects.filter(status="open").count(), 3)  # hidden, never decided automatically
        admin = uuid4()
        status, answer = self.call("comment_decision", admin, "administrator", {
            "target_id": receipt["id"], "action": "dismiss", "reason_code": "no_violation",
            "policy_version": "community_v1", "version": self.fake.version, "key": "dismiss-key-000001"})
        self.assertEqual((status, answer["status"]), (200, "applied"))
        self.assertFalse(self.fake.hidden)
        self.assertEqual(set(Report.objects.values_list("status", flat=True)), {"dismissed"})

    def test_reviewers_need_mfa_and_an_assignment_and_see_the_context(self):
        status, receipt = self.report()
        data = {"target_id": receipt["id"]}
        self.assertEqual(self.call("comment_context", self.reviewer, "moderator", data, mfa=False)[0], 403)
        self.assertEqual(self.call("comment_context", self.reviewer, "moderator", data)[0], 403)
        self.assertEqual(self.call("comment_context", uuid4(), "viewer", data)[0], 403)
        ModeratorAssignment.objects.create(moderator_id=self.reviewer, queue_scope="reports", target_id=receipt["id"])
        detail = {"id": self.video, "title": "Morning run", "description": "", "state": "published",
                  "duration_seconds": 30, "rights_status": "attested", "preview_available": False}
        with patch("service.workflow._content", return_value=detail) as content:
            status, context = self.call("comment_context", self.reviewer, "moderator", data)
        content.assert_called_once_with("detail", {"video_id": self.video})
        self.assertEqual(status, 200)
        self.assertEqual(set(context), {"report_id", "comment", "video", "author_account_id", "retained_text",
                                        "retention_authorized", "evidence_reference"})
        self.assertEqual((context["comment"]["text"], context["video"], context["author_account_id"]),
                         ("rude words", {"id": self.video, "title": "Morning run", "state": "published"},
                          str(self.author)))
        self.assertEqual((context["retained_text"], context["retention_authorized"], context["evidence_reference"]),
                         (None, False, None))
        with patch("service.workflow._content", return_value=None):
            status, context = self.call("comment_context", self.reviewer, "moderator", data)
        self.assertEqual((status, context["video"]), (200, {"id": self.video, "title": "", "state": "unavailable"}))
        from service.workflow import ContentUnavailable
        with patch("service.workflow._content", side_effect=ContentUnavailable):
            self.assertEqual(self.call("comment_context", self.reviewer, "moderator", data)[0], 503)
        status, page = self.call("comment_reports", self.reviewer, "moderator", {"cursor": None})
        self.assertEqual([item["id"] for item in page["items"]], [receipt["id"]])

    def test_removal_is_appealable_once_by_the_author_and_decided_by_another_reviewer(self):
        status, receipt = self.report()
        admin = uuid4()
        removal = {"target_id": receipt["id"], "action": "remove", "reason_code": "harassment",
                   "policy_version": "community_v1", "version": 1, "key": "remove-key-0000001"}
        self.assertEqual(self.call("comment_decision", admin, "administrator", {**removal, "version": 9})[1]["code"],
                         "comment_changed")
        removal["key"] = "remove-key-0000002"
        status, decision = self.call("comment_decision", admin, "administrator", removal)
        self.assertEqual((status, decision["status"]), (200, "applied"))
        self.assertEqual(self.call("comment_decision", admin, "administrator", removal)[1]["id"], decision["id"])
        self.assertEqual(Report.objects.get().status, "resolved")
        appeal = {"comment_id": self.comment, "decision_id": decision["id"], "reason": "It was a quote, not abuse."}
        self.assertEqual(self.call("comment_appeal", uuid4(), "viewer", appeal)[0], 404)  # not the author
        status, filed = self.call("comment_appeal", self.author, "viewer", appeal)
        self.assertEqual((status, filed["status"]), (201, "open"))
        status, queue = self.call("comment_appeals", self.second, "administrator", {"cursor": None})
        self.assertEqual((status, [item["id"] for item in queue["items"]], queue["items"][0]["video_id"]),
                         (200, [filed["id"]], self.video))
        self.assertEqual(self.call("comment_appeal", self.author, "viewer", {**appeal, "reason": "Another reason."})
                         [1]["code"], "already_appealed")
        outcome = {"target_id": filed["id"], "action": "restore", "reason": "Context shows a quotation.",
                   "key": "appeal-key-0000001"}
        self.assertEqual(self.call("comment_appeal_decision", admin, "administrator", outcome)[1]["code"],
                         "independent_reviewer_required")
        # The existing appeal decision operation serves comment appeals too, with the existing receipt shape.
        status, answer = self.call("appeal_decision", self.second, "administrator", outcome)
        self.assertEqual((status, answer["status"], answer["video_id"], answer["action"]),
                         (200, "applied", self.video, "restore"))
        self.assertEqual((self.fake.removed_by, self.fake.hidden, CommentAppeal.objects.get().status),
                         (None, False, "restored"))
        self.assertEqual(AuditEvent.objects.count(), AuditDelivery.objects.count())

    @override_settings(ENVIRONMENT="staging", STAGING_CAPABILITIES=frozenset({"moderation"}))
    def test_staging_without_the_comments_capability_refuses(self):
        self.assertEqual(self.report()[0], 404)


class CommentModerationPrivacyTests(TestCase):
    def test_erasure_keeps_cited_comment_report_details_and_folds_comment_records_into_known_categories(self):
        from service import privacy
        person, reviewer = uuid4(), uuid4()
        cited = Report.objects.create(id=uuid4(), video_id=uuid4(), comment_id=uuid4(), target_type="comment",
                                      reporter_id=person, reason="spam", details="Cited by the decision")
        plain = Report.objects.create(id=uuid4(), video_id=uuid4(), comment_id=uuid4(), target_type="comment",
                                      reporter_id=person, reason="spam", details="Never cited")
        removal = CommentDecision.objects.create(id=uuid4(), comment_id=cited.comment_id, video_id=cited.video_id,
                                                 report=cited, reviewer_id=reviewer, action="remove",
                                                 reason_code="spam", policy_version="v1", status="applied")
        CommentAppeal.objects.create(removal=removal, appellant_id=person, reason="It was not spam at all.")
        counts, retained = {}, []
        privacy._reports(person, counts, retained)
        cited.refresh_from_db(), plain.refresh_from_db()
        self.assertEqual((cited.details, plain.details), ("Cited by the decision", ""))
        self.assertNotEqual((cited.reporter_id, plain.reporter_id), (person, person))
        self.assertEqual(retained, ["cited_report_details"])
        self.assertEqual(privacy._retained(str(person), None), ["appeals"])
        self.assertEqual(privacy._retained(str(reviewer), None), ["staff_decisions"])
